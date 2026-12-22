"""Approve, reject and undo in Postgres (spec 013, checks 1 to 7)."""

import asyncio
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.app.features.approvals.actions import Actions, Refused
from backend.app.features.briefing.store import SqlBriefingStore
from backend.app.features.briefing.tests.fakes import (
    CHANGE,
    DAY,
    FINISH,
    FOLLOW_UP,
    REMEMBER,
    TZ,
    briefing,
    inputs,
)
from backend.app.features.db.models import Preference, Proposal, Task
from backend.app.features.preferences.repo import MAX_PREFERENCES, add_preference
from backend.app.features.preferences.schemas import PreferenceIn
from backend.app.features.runs.repo import RunStore

pytestmark = pytest.mark.db
Sessions = async_sessionmaker[AsyncSession]
NOON = datetime(2026, 12, 14, 12, tzinfo=UTC)


class World:
    """Today's briefing with one suggestion about one real task."""

    def __init__(self, sessions: Sessions) -> None:
        self.sessions = sessions
        self.now = NOON
        self.actions = Actions(sessions, TZ, clock=lambda: self.now)

    async def suggest(self, suggestion: dict[str, Any], status: Any = "published") -> uuid.UUID:
        async with self.sessions() as session:
            task = Task(title="Write report", due_date=date(2026, 12, 14), priority=3)
            session.add(task)
            await session.commit()
            self.task_id = task.id
        about = str(self.task_id) if suggestion["task_id"] else None
        self.run_id = await RunStore(self.sessions).create_run(DAY, "v")
        plan = briefing(proposals=[{**suggestion, "task_id": about}])
        await SqlBriefingStore(self.sessions).save(self.run_id, plan, inputs(), status)
        async with self.sessions() as session:
            found = await session.scalar(select(Proposal.id).where(Proposal.run_id == self.run_id))
        assert found is not None
        return found

    async def tasks(self) -> list[tuple[Any, ...]]:
        async with self.sessions() as session:
            fields = select(Task.title, Task.due_date, Task.priority, Task.status)
            return [tuple(row) for row in await session.execute(fields.order_by(Task.created_at))]

    async def wishes(self) -> list[str]:
        async with self.sessions() as session:
            return list((await session.scalars(select(Preference.text))).all())

    async def status(self, proposal_id: uuid.UUID) -> str:
        async with self.sessions() as session:
            row = await session.get_one(Proposal, proposal_id)
            return row.status


@pytest.fixture
def world(db_sessionmaker: Sessions) -> World:
    return World(db_sessionmaker)


REPORT_ROW = ("Write report", date(2026, 12, 14), 3, "open")


@pytest.mark.parametrize(
    ("suggestion", "expected"),
    [
        (FOLLOW_UP, [REPORT_ROW, ("Share the report", date(2026, 12, 15), 2, "open")]),
        (
            {**FOLLOW_UP, "due_date": None, "priority": None},
            [REPORT_ROW, ("Share the report", None, 2, "open")],
        ),
        (CHANGE, [("Write report", date(2026, 12, 15), 2, "open")]),
        (
            {**CHANGE, "text": "Write the report", "due_date": None, "priority": None},
            [("Write the report", date(2026, 12, 14), 3, "open")],
        ),
        (FINISH, [("Write report", date(2026, 12, 14), 3, "done")]),
    ],
)
async def test_task_actions_are_applied_once_and_undone(
    world: World, suggestion: dict[str, Any], expected: list[Any]
) -> None:
    proposal = await world.suggest(suggestion)
    assert await world.tasks() == [REPORT_ROW]
    for _ in range(2):
        await world.actions.approve(proposal)
        assert await world.tasks() == expected
    assert await world.status(proposal) == "applied"
    for _ in range(2):
        await world.actions.undo(proposal)
        assert await world.tasks() == [REPORT_ROW]
    assert await world.status(proposal) == "undone"
    with pytest.raises(Refused, match="already_decided"):
        await world.actions.approve(proposal)


async def test_a_preference_is_remembered_and_forgotten(world: World) -> None:
    proposal = await world.suggest(REMEMBER)
    await world.actions.approve(proposal)
    assert await world.wishes() == ["Write early"]
    await world.actions.undo(proposal)
    assert await world.wishes() == []


async def test_undo_keeps_a_preference_that_was_there_before(world: World) -> None:
    async with world.sessions() as session:
        await add_preference(session, PreferenceIn(text="Write early"))
        await session.commit()
    proposal = await world.suggest(REMEMBER)
    await world.actions.approve(proposal)
    await world.actions.undo(proposal)
    assert await world.wishes() == ["Write early"]


async def test_rejecting_changes_nothing_and_is_final(world: World) -> None:
    proposal = await world.suggest(FOLLOW_UP)
    for _ in range(2):
        await world.actions.reject(proposal)
    assert (await world.tasks(), await world.status(proposal)) == ([REPORT_ROW], "rejected")
    with pytest.raises(Refused, match="already_decided"):
        await world.actions.approve(proposal)
    with pytest.raises(Refused, match="not_applied"):
        await world.actions.undo(proposal)


async def test_an_applied_suggestion_cannot_be_rejected(world: World) -> None:
    proposal = await world.suggest(FOLLOW_UP)
    await world.actions.approve(proposal)
    with pytest.raises(Refused, match="already_decided"):
        await world.actions.reject(proposal)


async def test_approvals_at_the_same_time_apply_once(world: World) -> None:
    proposal = await world.suggest(FOLLOW_UP)
    await asyncio.gather(*(world.actions.approve(proposal) for _ in range(8)))
    assert len(await world.tasks()) == 2


@pytest.mark.parametrize("status", ["needs_review", "discarded"])
async def test_only_a_published_briefing_can_act(world: World, status: str) -> None:
    proposal = await world.suggest(FOLLOW_UP, status)
    with pytest.raises(Refused, match="not_current"):
        await world.actions.approve(proposal)
    assert (await world.tasks(), await world.status(proposal)) == ([REPORT_ROW], "proposed")


async def test_yesterdays_briefing_cannot_act(world: World) -> None:
    proposal = await world.suggest(FOLLOW_UP)
    world.now = datetime(2026, 12, 15, 0, 0, tzinfo=UTC)
    with pytest.raises(Refused, match="not_current"):
        await world.actions.approve(proposal)


async def test_a_replaced_briefing_cannot_act(world: World) -> None:
    """The later run removes the suggestion; whichever comes first, it is never half done."""
    proposal = await world.suggest(FOLLOW_UP)
    later = await RunStore(world.sessions).create_run(DAY, "v")
    save = SqlBriefingStore(world.sessions).save(later, briefing(), inputs())
    approved, _ = await asyncio.gather(
        world.actions.approve(proposal), save, return_exceptions=True
    )
    async with world.sessions() as session:
        kept = await session.scalar(select(func.count()).select_from(Proposal))
    applied = approved is None
    assert applied or isinstance(approved, Refused)
    assert (len(await world.tasks()), kept) == ((2, 1) if applied else (1, 0))


async def test_missing_task_and_full_list_leave_the_suggestion_open(world: World) -> None:
    proposal = await world.suggest(FINISH)
    async with world.sessions() as session:
        await session.delete(await session.get_one(Task, world.task_id))
        for n in range(MAX_PREFERENCES):
            await add_preference(session, PreferenceIn(text=f"Wish {n}"))
        await session.commit()
    with pytest.raises(Refused, match="task_missing"):
        await world.actions.approve(proposal)
    assert await world.status(proposal) == "proposed"
    wish = await world.suggest(REMEMBER)
    with pytest.raises(Refused, match="preferences_full"):
        await world.actions.approve(wish)
    assert await world.status(wish) == "proposed"


async def test_a_task_id_that_is_not_ours_is_a_missing_task(world: World) -> None:
    proposal = await world.suggest(FINISH)
    async with world.sessions() as session:
        (await session.get_one(Proposal, proposal)).task_id = "not-an-id"
        await session.commit()
    with pytest.raises(Refused, match="task_missing"):
        await world.actions.approve(proposal)


async def test_undo_has_a_day(world: World) -> None:
    proposal = await world.suggest(FOLLOW_UP)
    await world.actions.approve(proposal)
    world.now = NOON + timedelta(hours=24, seconds=1)
    with pytest.raises(Refused, match="undo_expired"):
        await world.actions.undo(proposal)
    world.now = NOON + timedelta(hours=24)
    await world.actions.undo(proposal)


@pytest.mark.parametrize("suggestion", [FOLLOW_UP, CHANGE, FINISH])
async def test_undo_never_overwrites_a_later_change(
    world: World, suggestion: dict[str, Any]
) -> None:
    proposal = await world.suggest(suggestion)
    await world.actions.approve(proposal)
    async with world.sessions() as session:
        for task in await session.scalars(select(Task)):
            task.notes = "Added by hand"
        await session.commit()
    before = await world.tasks()
    with pytest.raises(Refused, match="changed_since"):
        await world.actions.undo(proposal)
    assert (await world.tasks(), await world.status(proposal)) == (before, "applied")


async def test_undo_of_a_task_that_is_already_gone(world: World) -> None:
    proposal = await world.suggest(FOLLOW_UP)
    await world.actions.approve(proposal)
    async with world.sessions() as session:
        for task in await session.scalars(select(Task)):
            await session.delete(task)
        await session.commit()
    await world.actions.undo(proposal)  # what it made is gone, which is what undo is for
    assert await world.status(proposal) == "undone"


async def test_unknown_suggestion(world: World) -> None:
    for act in (world.actions.approve, world.actions.reject, world.actions.undo):
        with pytest.raises(Refused, match="not_found"):
            await act(uuid.uuid4())
