"""Carries out, records and undoes suggested actions, one transaction each (spec 013).

Locks are taken in one order everywhere: the briefing, then the proposal, then the task. A new
run also starts with the briefing, so an approval and a run can never wait for each other.
"""

import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.app.features.db.models import Briefing, Preference, Proposal, Task
from backend.app.features.preferences.repo import add_preference
from backend.app.features.preferences.schemas import PreferenceIn

UNDO_WINDOW = timedelta(hours=24)
RefusalCode = Literal[
    "not_found",
    "not_current",
    "already_decided",
    "task_missing",
    "preferences_full",
    "not_applied",
    "undo_expired",
    "changed_since",
]


class Refused(Exception):
    """Nothing was changed. The message is a code only."""

    def __init__(self, code: RefusalCode) -> None:
        super().__init__(code)
        self.code = code


def _snapshot(task: Task) -> dict[str, Any]:
    return {
        "title": task.title,
        "notes": task.notes,
        "due_date": task.due_date.isoformat() if task.due_date else None,
        "priority": task.priority,
        "status": task.status,
    }


def _restore(task: Task, values: dict[str, Any]) -> None:
    due = values["due_date"]
    task.title, task.notes = values["title"], values["notes"]
    task.due_date = date.fromisoformat(due) if due else None
    task.priority, task.status = values["priority"], values["status"]


async def _locked_task(session: AsyncSession, task_id: str | None) -> Task | None:
    try:
        return await session.get(Task, uuid.UUID(task_id or ""), with_for_update=True)
    except ValueError:
        return None


async def _carry_out(session: AsyncSession, proposal: Proposal) -> None:
    """Make the change, and note on the proposal how to reverse it."""
    if proposal.kind == "remember":
        added = await add_preference(session, PreferenceIn(text=proposal.text or ""))
        if added is None:
            raise Refused("preferences_full")
        preference, is_new = added
        proposal.target_id = str(preference.id) if is_new else None
        return
    if proposal.kind == "create_task":
        task = Task(
            title=(proposal.text or "").strip(),
            due_date=proposal.due_date,
            priority=proposal.priority or 2,
            status="open",
        )
        session.add(task)
        await session.flush()
    else:
        found = await _locked_task(session, proposal.task_id)
        if found is None:
            raise Refused("task_missing")
        task = found
        proposal.before = _snapshot(task)
        if proposal.kind == "finish_task":
            task.status = "done"
        else:
            task.title = (proposal.text or task.title).strip()
            task.due_date = proposal.due_date or task.due_date
            task.priority = proposal.priority or task.priority
    proposal.target_id, proposal.after = str(task.id), _snapshot(task)


async def _reverse(session: AsyncSession, proposal: Proposal) -> None:
    if proposal.target_id is None:
        return  # it had changed nothing
    if proposal.kind == "remember":
        preference = await session.get(Preference, uuid.UUID(proposal.target_id))
        if preference is not None:
            await session.delete(preference)
        return
    task = await _locked_task(session, proposal.target_id)
    if task is None:
        if proposal.kind == "create_task":
            return
        raise Refused("task_missing")
    if _snapshot(task) != proposal.after:
        raise Refused("changed_since")
    if proposal.before is None:
        await session.delete(task)
    else:
        _restore(task, proposal.before)


class Actions:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        tz: str,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._sessions = sessions
        self._tz = ZoneInfo(tz)
        self._clock = clock

    @asynccontextmanager
    async def _decision(
        self, proposal_id: uuid.UUID
    ) -> AsyncIterator[tuple[AsyncSession, Proposal, Briefing | None]]:
        """The proposal and the briefing it still belongs to, locked. Commits at the end."""
        async with self._sessions.begin() as session:
            wrote = select(Proposal.run_id).where(Proposal.id == proposal_id).scalar_subquery()
            owner = select(Briefing).where(Briefing.run_id == wrote).with_for_update(read=True)
            briefing = await session.scalar(owner)
            proposal = await session.get(Proposal, proposal_id, with_for_update=True)
            if proposal is None:
                raise Refused("not_found")
            yield session, proposal, briefing

    async def approve(self, proposal_id: uuid.UUID) -> None:
        now = self._clock()
        async with self._decision(proposal_id) as (session, proposal, briefing):
            if proposal.status == "applied":
                return
            if proposal.status != "proposed":
                raise Refused("already_decided")
            today = now.astimezone(self._tz).date()
            if (
                briefing is None
                or briefing.status != "published"
                or briefing.briefing_date != today
            ):
                raise Refused("not_current")
            await _carry_out(session, proposal)
            proposal.status, proposal.decided_at = "applied", now

    async def reject(self, proposal_id: uuid.UUID) -> None:
        async with self._decision(proposal_id) as (_, proposal, _briefing):
            if proposal.status == "rejected":
                return
            if proposal.status != "proposed":
                raise Refused("already_decided")
            proposal.status, proposal.decided_at = "rejected", self._clock()

    async def undo(self, proposal_id: uuid.UUID) -> None:
        async with self._decision(proposal_id) as (session, proposal, _):
            if proposal.status == "undone":
                return
            if proposal.status != "applied" or proposal.decided_at is None:
                raise Refused("not_applied")
            if self._clock() - proposal.decided_at > UNDO_WINDOW:
                raise Refused("undo_expired")
            await _reverse(session, proposal)
            proposal.status = "undone"
