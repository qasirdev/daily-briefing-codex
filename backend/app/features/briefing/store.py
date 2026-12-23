"""Saved briefings: one per date, replaced only by a later run. Never logs their text."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal, Protocol
from zoneinfo import ZoneInfo

from sqlalchemy import Select, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.app.features.briefing.schema import Briefing, BriefingInputs, Source
from backend.app.features.briefing.validate import block_span
from backend.app.features.db.models import Briefing as BriefingRow
from backend.app.features.db.models import BriefingItem as ItemRow
from backend.app.features.db.models import FocusBlock as BlockRow
from backend.app.features.db.models import Proposal as ProposalRow
from backend.app.features.db.models import Run

BriefingStatus = Literal["published", "needs_review", "discarded"]
ReviewResult = Literal["done", "already_decided", "not_held"]


class BriefingStore(Protocol):
    async def save(
        self,
        run_id: uuid.UUID,
        briefing: Briefing,
        inputs: BriefingInputs,
        status: BriefingStatus = "published",
        concerns: Sequence[str] = (),
    ) -> None: ...


@dataclass(frozen=True)
class SourceView:
    kind: str
    id: str
    title: str
    starts_at: datetime | None = None  # only for events with a time
    ends_at: datetime | None = None


@dataclass(frozen=True)
class ItemView:
    position: int
    text: str
    label: str
    priority: int
    sources: list[SourceView]
    useful: bool | None


@dataclass(frozen=True)
class BlockView:
    position: int  # in the reviewed plan; the list itself is in order of time
    starts_at: datetime
    ends_at: datetime
    task: SourceView
    text: str


@dataclass(frozen=True)
class ConcernView:
    """A reviewer's category, and the entry it is about: `item:0`, `block:0` or `briefing`."""

    category: str
    entry: str


@dataclass(frozen=True)
class ProposalView:
    id: uuid.UUID
    kind: str
    task: SourceView | None  # the task to change or finish
    text: str | None
    due_date: date | None
    priority: int | None
    reason: str
    sources: list[SourceView]
    status: str
    decided_at: datetime | None


@dataclass(frozen=True)
class BriefingView:
    id: uuid.UUID
    run_id: uuid.UUID
    briefing_date: date
    created_at: datetime
    status: str
    degraded: bool  # some input could not be read
    concerns: list[ConcernView]
    items: list[ItemView]
    blocks: list[BlockView]
    proposals: list[ProposalView]


def _cited(briefing: Briefing, inputs: BriefingInputs) -> dict[str, dict[str, str]]:
    """What the briefing cites, kept as it was so that a citation still reads well later."""
    keys = {_key(source) for item in briefing.items for source in item.sources}
    keys |= {f"task:{block.task_id}" for block in briefing.blocks}
    for proposal in briefing.proposals:
        keys |= {f"task:{proposal.task_id}", *(_key(source) for source in proposal.sources)}
    known = {f"task:{t.id}": {"title": t.title} for t in inputs.tasks}
    for event in inputs.events:
        times = {"starts_at": event.start.isoformat(), "ends_at": event.end.isoformat()}
        known[f"event:{event.id}"] = {"title": event.title, **({} if event.all_day else times)}
    return {key: entry for key, entry in known.items() if key in keys}


def _key(source: Source) -> str:
    return f"{source.kind}:{source.id}"


def _source(key: str, cited: dict[str, dict[str, str]]) -> SourceView:
    kind, _, source_id = key.partition(":")
    entry = cited.get(key, {})
    starts, ends = (entry.get(name) for name in ("starts_at", "ends_at"))
    return SourceView(
        kind,
        source_id,
        entry.get("title", ""),
        datetime.fromisoformat(starts) if starts else None,
        datetime.fromisoformat(ends) if ends else None,
    )


def _proposal(row: ProposalRow, cited: dict[str, dict[str, str]]) -> ProposalView:
    return ProposalView(
        id=row.id,
        kind=row.kind,
        task=_source(f"task:{row.task_id}", cited) if row.task_id else None,
        text=row.text,
        due_date=row.due_date,
        priority=row.priority,
        reason=row.reason,
        sources=[_source(key, cited) for key in row.sources],
        status=row.status,
        decided_at=row.decided_at,
    )


def _view(row: BriefingRow, degraded: bool, proposals: Sequence[ProposalRow]) -> BriefingView:
    return BriefingView(
        id=row.id,
        run_id=row.run_id,
        briefing_date=row.briefing_date,
        created_at=row.created_at,
        status=row.status,
        degraded=degraded,
        concerns=[ConcernView(*code.split(":", 1)) for code in row.concerns],
        items=[
            ItemView(
                i.position,
                i.text,
                i.label,
                i.priority,
                [_source(key, row.cited) for key in i.sources],
                i.useful,
            )
            for i in row.items
        ],
        blocks=[
            BlockView(
                b.position,
                b.starts_at,
                b.ends_at,
                _source(f"task:{b.task_id}", row.cited),
                b.text,
            )
            for b in row.blocks
        ],
        proposals=[_proposal(proposal, row.cited) for proposal in proposals],
    )


def _block_rows(briefing: Briefing, briefing_id: uuid.UUID, tz: str) -> list[BlockRow]:
    rows = []
    for position, block in enumerate(briefing.blocks):
        span = block_span(block, briefing.date, ZoneInfo(tz))
        if span is None:
            raise ValueError("focus block was not validated")
        rows.append(
            BlockRow(
                briefing_id=briefing_id,
                position=position,
                starts_at=span[0],
                ends_at=span[1],
                task_id=block.task_id,
                text=block.text,
            )
        )
    return rows


class SqlBriefingStore:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self._sessionmaker = sessionmaker

    async def save(
        self,
        run_id: uuid.UUID,
        briefing: Briefing,
        inputs: BriefingInputs,
        status: BriefingStatus = "published",
        concerns: Sequence[str] = (),
    ) -> None:
        """Another run takes the date over; saving the same run again changes nothing."""
        row = insert(BriefingRow).values(
            id=uuid.uuid4(),
            run_id=run_id,
            briefing_date=briefing.date,
            status=status,
            cited=_cited(briefing, inputs),
            concerns=list(concerns),
        )
        upsert = row.on_conflict_do_update(
            constraint="uq_briefings_briefing_date",
            set_={
                "run_id": row.excluded.run_id,
                "created_at": func.now(),
                "status": row.excluded.status,
                "reviewed_at": None,
                "cited": row.excluded.cited,
                "concerns": row.excluded.concerns,
            },
            where=BriefingRow.run_id != row.excluded.run_id,
        ).returning(BriefingRow.id)
        async with self._sessionmaker() as session:
            briefing_id = await session.scalar(upsert)
            if briefing_id is None:
                return
            for table in (ItemRow, BlockRow):
                await session.execute(delete(table).where(table.briefing_id == briefing_id))
            session.add_all(
                ItemRow(
                    briefing_id=briefing_id,
                    position=position,
                    text=item.text,
                    label=item.label,
                    priority=item.priority,
                    sources=[_key(source) for source in item.sources],
                )
                for position, item in enumerate(briefing.items)
            )
            session.add_all(_block_rows(briefing, briefing_id, inputs.tz))
            await self._replace_proposals(session, run_id, briefing)
            await session.commit()

    @staticmethod
    async def _replace_proposals(
        session: AsyncSession, run_id: uuid.UUID, briefing: Briefing
    ) -> None:
        """The day has new ones; those already decided stay as a record of what was done."""
        day_runs = select(Run.id).where(Run.run_date == briefing.date)
        undecided = ProposalRow.run_id.in_(day_runs) & (ProposalRow.status == "proposed")
        await session.execute(delete(ProposalRow).where(undecided))
        session.add_all(
            ProposalRow(
                run_id=run_id,
                position=position,
                sources=[_key(source) for source in proposal.sources],
                **proposal.model_dump(exclude={"sources"}),
            )
            for position, proposal in enumerate(briefing.proposals)
        )

    async def review(
        self, run_id: uuid.UUID, status: Literal["published", "discarded"]
    ) -> ReviewResult:
        """The owner's decision about the held text that this run wrote, made once."""
        wrote = BriefingRow.run_id == run_id
        held = wrote & (BriefingRow.status == "needs_review")
        change = update(BriefingRow).where(held).values(status=status, reviewed_at=func.now())
        async with self._sessionmaker() as session:
            done = await session.scalar(change.returning(BriefingRow.id))
            await session.commit()
            if done is not None:
                return "done"
            decided = select(BriefingRow.status).where(wrote, BriefingRow.reviewed_at.is_not(None))
            earlier = await session.scalar(decided)
        if earlier is None:
            return "not_held"
        return "done" if earlier == status else "already_decided"

    async def rate(self, run_id: uuid.UUID, position: int, useful: bool | None) -> bool:
        """The owner's answer about one published item. False when there is no such item."""
        mine = (BriefingRow.run_id == run_id) & (BriefingRow.status == "published")
        item = ItemRow.briefing_id.in_(select(BriefingRow.id).where(mine))
        change = update(ItemRow).where(item, ItemRow.position == position).values(useful=useful)
        async with self._sessionmaker() as session:
            rated = await session.scalar(change.returning(ItemRow.id))
            await session.commit()
        return rated is not None

    async def usefulness(self, since: date) -> dict[str, tuple[int, int, int]]:
        """Useful, not useful and unanswered items since a day, by label."""
        counts = [func.count().filter(ItemRow.useful.is_(answer)) for answer in (True, False, None)]
        query = (
            select(ItemRow.label, *counts)
            .join(BriefingRow, BriefingRow.id == ItemRow.briefing_id)
            .where(BriefingRow.status == "published", BriefingRow.briefing_date >= since)
            .group_by(ItemRow.label)
            .order_by(ItemRow.label)
        )
        async with self._sessionmaker() as session:
            rows = (await session.execute(query)).all()
        return {label: (yes, no, unanswered) for label, yes, no, unanswered in map(tuple, rows)}

    async def for_date(self, day: date) -> BriefingView | None:
        return await self._first(_query().where(BriefingRow.briefing_date == day))

    async def for_run(self, run_id: uuid.UUID) -> BriefingView | None:
        """None when the run wrote none, or a later run replaced it."""
        return await self._first(_query().where(BriefingRow.run_id == run_id))

    async def latest(self) -> BriefingView | None:
        """The newest published briefing."""
        published = _query().where(BriefingRow.status == "published")
        return await self._first(published.order_by(BriefingRow.briefing_date.desc()).limit(1))

    async def _first(self, query: Select[BriefingRow, bool]) -> BriefingView | None:
        async with self._sessionmaker() as session:
            found = (await session.execute(query)).first()
            if found is None:
                return None
            wanted = select(ProposalRow).where(ProposalRow.run_id == found[0].run_id)
            proposals = await session.scalars(wanted.order_by(ProposalRow.position))
            return _view(found[0], found[1], proposals.all())


def _query() -> Select[BriefingRow, bool]:
    return select(BriefingRow, Run.degraded).join(Run, Run.id == BriefingRow.run_id)
