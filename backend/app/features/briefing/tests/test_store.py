"""Saved briefings in Postgres (spec 005, check 1)."""

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.app.features.briefing.store import ConcernView, SourceView, SqlBriefingStore
from backend.app.features.briefing.tests.fakes import (
    CHANGE,
    DAY,
    FOCUS,
    FOLLOW_UP,
    REMEMBER,
    REPORT,
    STANDUP,
    briefing,
    inputs,
)
from backend.app.features.db.models import Proposal, Task
from backend.app.features.runs.repo import RunStore

pytestmark = pytest.mark.db
Sessions = async_sessionmaker[AsyncSession]


async def _new_run(sessions: Sessions) -> uuid.UUID:
    return await RunStore(sessions).create_run(DAY, "v")


async def test_briefing_is_read_back_as_saved(db_sessionmaker: Sessions) -> None:
    store, run_id = SqlBriefingStore(db_sessionmaker), await _new_run(db_sessionmaker)
    late = {**FOCUS, "start": "15:00", "end": "16:00"}
    await store.save(run_id, briefing(blocks=[late, FOCUS]), inputs())
    view = await store.for_date(DAY)
    assert view is not None
    assert (view.run_id, view.status, view.degraded) == (run_id, "published", False)
    assert [(i.text, i.label, i.sources) for i in view.items] == [
        (
            "Standup at 09:30",
            "observed",
            [SourceView("event", "e1", "Standup", STANDUP.start, STANDUP.end)],
        ),
        ("Finish the report", "suggested", [SourceView("task", "t1", "Write report")]),
    ]
    assert view.blocks[0].task.title == "Write report"
    # Reviewers number blocks as the planner wrote them, so a concern needs that number.
    assert [b.position for b in view.blocks] == [1, 0]
    assert [b.starts_at for b in view.blocks] == [  # in order of time
        datetime(2026, 12, 14, 10, 0, tzinfo=UTC),
        datetime(2026, 12, 14, 15, 0, tzinfo=UTC),
    ]


async def test_same_run_saves_once_and_a_later_run_replaces(db_sessionmaker: Sessions) -> None:
    store, first = SqlBriefingStore(db_sessionmaker), await _new_run(db_sessionmaker)
    await store.save(first, briefing(), inputs())
    await store.save(first, briefing(items=[], blocks=[]), inputs())
    view = await store.for_date(DAY)
    assert view is not None and len(view.items) == 2

    second = await _new_run(db_sessionmaker)
    await store.save(second, briefing(items=[REPORT], blocks=[]), inputs(), "needs_review")
    view = await store.for_date(DAY)
    assert view is not None
    assert (view.run_id, view.status) == (second, "needs_review")
    assert (len(view.items), view.blocks) == (1, [])


async def test_latest_is_the_newest_published(db_sessionmaker: Sessions) -> None:
    store = SqlBriefingStore(db_sessionmaker)
    assert await store.latest() is None
    for days, status in ((0, "published"), (1, "published"), (2, "needs_review")):
        day = (DAY + timedelta(days=days)).isoformat()
        run_id = await _new_run(db_sessionmaker)
        await store.save(run_id, briefing(date=day), inputs(), status)  # type: ignore[arg-type]
    view = await store.latest()
    assert view is not None and view.briefing_date == DAY + timedelta(days=1)


async def test_concerns_are_kept_with_a_held_briefing(db_sessionmaker: Sessions) -> None:
    """Spec 009, check 1."""
    store, run_id = SqlBriefingStore(db_sessionmaker), await _new_run(db_sessionmaker)
    concerns = ["unsupported_claim:item:1", "reviewer_failed:critic"]
    await store.save(run_id, briefing(), inputs(), "needs_review", concerns)
    view = await store.for_date(DAY)
    assert view is not None
    assert view.concerns == [
        ConcernView("unsupported_claim", "item:1"),
        ConcernView("reviewer_failed", "critic"),
    ]
    await store.save(await _new_run(db_sessionmaker), briefing(), inputs())
    view = await store.for_date(DAY)
    assert view is not None and view.concerns == []


async def test_a_held_briefing_is_decided_once(db_sessionmaker: Sessions) -> None:
    """Spec 009, checks 2 to 4."""
    store, run_id = SqlBriefingStore(db_sessionmaker), await _new_run(db_sessionmaker)
    await store.save(run_id, briefing(), inputs(), "needs_review")
    assert await store.review(run_id, "published") == "done"
    assert await store.review(run_id, "published") == "done"
    assert await store.review(run_id, "discarded") == "already_decided"
    view = await store.for_date(DAY)
    assert view is not None and view.status == "published"


async def test_only_a_held_briefing_of_that_run_can_be_decided(db_sessionmaker: Sessions) -> None:
    store, first = SqlBriefingStore(db_sessionmaker), await _new_run(db_sessionmaker)
    assert await store.review(first, "published") == "not_held"
    await store.save(first, briefing(), inputs(), "needs_review")
    second = await _new_run(db_sessionmaker)
    await store.save(second, briefing(), inputs(), "needs_review")
    assert await store.review(first, "published") == "not_held"  # its text is gone
    view = await store.for_date(DAY)
    assert view is not None and (view.run_id, view.status) == (second, "needs_review")
    third = await _new_run(db_sessionmaker)
    await store.save(third, briefing(), inputs())
    assert await store.review(third, "discarded") == "not_held"  # published without a hold


async def test_proposals_are_saved_and_change_nothing_else(db_sessionmaker: Sessions) -> None:
    """Spec 012, check 1."""
    store, run_id = SqlBriefingStore(db_sessionmaker), await _new_run(db_sessionmaker)
    await store.save(run_id, briefing(proposals=[FOLLOW_UP, CHANGE]), inputs())
    view = await store.for_date(DAY)
    assert view is not None
    first, second = view.proposals
    assert (first.kind, first.text, first.task) == ("create_task", "Share the report", None)
    assert (first.due_date, first.priority, first.status) == (date(2026, 12, 15), 2, "proposed")
    assert first.reason == "The report needs readers"
    assert second.task == first.sources[0] == SourceView("task", "t1", "Write report")
    async with db_sessionmaker() as session:
        assert (await session.scalars(select(Task))).all() == []


async def test_a_later_run_removes_only_undecided_proposals(db_sessionmaker: Sessions) -> None:
    """Spec 012, check 6."""
    store, first = SqlBriefingStore(db_sessionmaker), await _new_run(db_sessionmaker)
    await store.save(first, briefing(proposals=[FOLLOW_UP, CHANGE]), inputs())
    async with db_sessionmaker() as session:
        await session.execute(
            update(Proposal).where(Proposal.kind == "change_task").values(status="applied")
        )
        await session.commit()
    second = await _new_run(db_sessionmaker)
    await store.save(second, briefing(proposals=[REMEMBER]), inputs())
    async with db_sessionmaker() as session:
        kept = (await session.execute(select(Proposal.run_id, Proposal.kind))).all()
    assert {tuple(row) for row in kept} == {(first, "change_task"), (second, "remember")}
    view = await store.for_date(DAY)
    assert view is not None and [p.kind for p in view.proposals] == ["remember"]
