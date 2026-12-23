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


def _cited(briefing: Briefing, inputs: BriefingInputs) -> dict[str, dict[str, str]]:
    """What the briefing cites, kept as it was so that a citation still reads well later."""
    keys = {_key(source) for item in briefing.items for source in item.sources}
    keys |= {f"task:{block.task_id}" for block in briefing.blocks}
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


def _view(row: BriefingRow, degraded: bool) -> BriefingView:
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
            await session.commit()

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

    async def for_date(self, day: date) -> BriefingView | None:
        return await self._first(_query().where(BriefingRow.briefing_date == day))

    async def latest(self) -> BriefingView | None:
        """The newest published briefing."""
        published = _query().where(BriefingRow.status == "published")
        return await self._first(published.order_by(BriefingRow.briefing_date.desc()).limit(1))

    async def _first(self, query: Select[BriefingRow, bool]) -> BriefingView | None:
        async with self._sessionmaker() as session:
            found = (await session.execute(query)).first()
            return None if found is None else _view(found[0], found[1])


def _query() -> Select[BriefingRow, bool]:
    return select(BriefingRow, Run.degraded).join(Run, Run.id == BriefingRow.run_id)
