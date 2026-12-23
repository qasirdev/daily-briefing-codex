"""Acceptance checks 9 and 10 of spec 003. Tests marked `db` need TEST_DATABASE_URL."""

import os
import subprocess
import sys
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
import sqlalchemy as sa
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import select
from sqlalchemy.engine import Connection, make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.app.features.db.models import (
    Base,
    Briefing,
    BriefingItem,
    FocusBlock,
    Run,
    RunStep,
    Task,
    include_app_object,
)
from backend.app.features.db.session import libpq_url, make_engine, with_connect_timeout

Sessions = async_sessionmaker[AsyncSession]
URL = "postgresql+psycopg://u:p@h:1/d"
DAY = date(2026, 12, 14)
NINE = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)


async def _briefing(session: AsyncSession, **values: Any) -> Briefing:
    run = Run(run_date=DAY, status="in_progress")
    session.add(run)
    await session.flush()
    briefing = Briefing(run_id=run.id, briefing_date=DAY, **values)
    session.add(briefing)
    await session.flush()
    return briefing


def _item(**values: Any) -> BriefingItem:
    fields = {"position": 0, "text": "Do it", "label": "observed", "priority": 1}
    return BriefingItem(**{**fields, "sources": ["task:a"], **values})


def _block(minutes: int) -> FocusBlock:
    ends = NINE + timedelta(minutes=minutes)
    return FocusBlock(starts_at=NINE, ends_at=ends, task_id="a", text="Write")


@pytest.mark.db
async def test_defaults(db_sessionmaker: Sessions) -> None:
    async with db_sessionmaker() as session:
        session.add(Task(title="Write report"))
        briefing = await _briefing(session)
        await session.commit()
        task = (await session.execute(select(Task))).scalar_one()
        assert (task.priority, task.status) == (2, "open")
        assert task.created_at.tzinfo is not None
        run = await session.get_one(Run, briefing.run_id)
        assert (run.llm_calls, run.degraded, run.cost_usd) == (0, False, Decimal(0))


@pytest.mark.db
async def test_one_briefing_per_date(db_sessionmaker: Sessions) -> None:
    async with db_sessionmaker() as session:
        await _briefing(session)
        with pytest.raises(IntegrityError, match="uq_briefings_briefing_date"):
            await _briefing(session)


@pytest.mark.db
@pytest.mark.parametrize(
    ("row", "constraint"),
    [
        (lambda b: Task(title="Bad", priority=4), "ck_tasks_priority"),
        (lambda b: Task(title="Bad", status="later"), "ck_tasks_status"),
        (lambda b: Run(run_date=DAY, status="paused"), "ck_runs_status"),
        (lambda b: Run(run_date=DAY, status="failed", verdict="maybe"), "ck_runs_verdict"),
        (lambda b: RunStep(run_id=b.run_id, name="x", status="bogus"), "ck_run_steps_status"),
        (lambda b: _item(briefing_id=b.id, label="guess"), "ck_briefing_items_label"),
        (lambda b: _item(briefing_id=b.id, priority=0), "ck_briefing_items_priority"),
    ],
)
async def test_bad_values_are_refused(db_sessionmaker: Sessions, row: Any, constraint: str) -> None:
    async with db_sessionmaker() as session:
        session.add(row(await _briefing(session)))
        with pytest.raises(IntegrityError, match=constraint):
            await session.commit()


@pytest.mark.db
async def test_unknown_briefing_status_is_refused(db_sessionmaker: Sessions) -> None:
    async with db_sessionmaker() as session:
        with pytest.raises(IntegrityError, match="ck_briefings_status"):
            await _briefing(session, status="draft")


@pytest.mark.db
@pytest.mark.parametrize("minutes", [0, -30])
async def test_a_focus_block_must_end_after_it_starts(
    db_sessionmaker: Sessions, minutes: int
) -> None:
    async with db_sessionmaker() as session:
        briefing = await _briefing(session)
        block = _block(minutes)
        block.briefing_id = briefing.id
        session.add(block)
        with pytest.raises(IntegrityError, match="ck_focus_blocks_order"):
            await session.commit()


@pytest.mark.db
async def test_items_and_blocks_go_with_their_briefing(db_sessionmaker: Sessions) -> None:
    async with db_sessionmaker() as session:
        briefing = await _briefing(session, items=[_item()], blocks=[_block(30)])
        await session.commit()
        await session.execute(sa.delete(Briefing).where(Briefing.id == briefing.id))
        await session.commit()
    async with db_sessionmaker() as session:
        assert (await session.execute(select(BriefingItem))).scalars().all() == []
        assert (await session.execute(select(FocusBlock))).scalars().all() == []


@pytest.mark.db
async def test_models_match_migrations(db_sessionmaker: Sessions) -> None:
    def diff(sync_conn: Connection) -> list[Any]:
        # LangGraph checkpoint tables share the database; only the app's tables are compared.
        context = MigrationContext.configure(sync_conn, opts={"include_object": include_app_object})
        result: list[Any] = compare_metadata(context, Base.metadata)
        return result

    async with db_sessionmaker() as session:
        conn = await session.connection()
        assert await conn.run_sync(diff) == []


def _alembic(*args: str) -> None:
    subprocess.run(  # noqa: S603 - fixed argv, no shell
        [sys.executable, "-m", "alembic", *args], check=True, env=os.environ.copy(), timeout=60
    )


@pytest.mark.db
async def test_downgrade_removes_every_table(db_sessionmaker: Sessions) -> None:
    try:
        _alembic("downgrade", "base")
        async with db_sessionmaker() as session:
            for table in Base.metadata.tables:
                found = await session.scalar(sa.text("SELECT to_regclass(:t)"), {"t": table})
                assert found is None, table
    finally:
        _alembic("upgrade", "head")


@pytest.mark.db
async def test_statement_errors_hide_bound_values(db_sessionmaker: Sessions) -> None:
    async with db_sessionmaker() as session:
        with pytest.raises(sa.exc.DBAPIError) as caught:
            await session.execute(
                sa.text("SELECT * FROM no_such_table WHERE title = :title"), {"title": "PRIVATE"}
            )
    assert "PRIVATE" not in str(caught.value)


def test_include_app_object_skips_foreign_tables() -> None:
    foreign = sa.Table("checkpoints", sa.MetaData(), sa.Column("thread_id", sa.Text))
    assert include_app_object(foreign, "checkpoints", "table", True, None) is False
    assert include_app_object(foreign.c.thread_id, "thread_id", "column", True, None) is False
    tasks = Base.metadata.tables["tasks"]
    assert include_app_object(tasks, "tasks", "table", False, None) is True
    assert include_app_object(tasks.c.title, "title", "column", False, None) is True


def test_urls() -> None:
    assert libpq_url(URL) == "postgresql://u:p@h:1/d"
    assert make_engine(URL).url.query["connect_timeout"] == "5"
    kept = make_url(with_connect_timeout(f"{URL}?connect_timeout=2"))
    assert kept.query == {"connect_timeout": "2"}
    assert make_engine(URL).sync_engine.hide_parameters is True
