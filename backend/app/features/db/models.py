"""SQLAlchemy models for tasks, runs and briefings (spec 003)."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy import text as sql_text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = (
        CheckConstraint("priority BETWEEN 1 AND 3", name="ck_tasks_priority"),
        CheckConstraint("status IN ('open', 'done')", name="ck_tasks_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(200))
    notes: Mapped[str | None] = mapped_column(String(2000))
    due_date: Mapped[date | None] = mapped_column(Date)
    priority: Mapped[int] = mapped_column(Integer, default=2, server_default=sql_text("2"))
    status: Mapped[str] = mapped_column(String(10), default="open", server_default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Preference(Base):
    """A standing wish that every plan reads."""

    __tablename__ = "preferences"
    __table_args__ = (UniqueConstraint("text", name="uq_preferences_text"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    text: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Run(Base):
    __tablename__ = "runs"
    __table_args__ = (
        CheckConstraint("status IN ('in_progress', 'succeeded', 'failed')", name="ck_runs_status"),
        CheckConstraint("verdict IN ('allow', 'escalate', 'block')", name="ck_runs_verdict"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    models: Mapped[str | None] = mapped_column(String)
    prompt_version: Mapped[str | None] = mapped_column(String)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default=sql_text("0"))
    output_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default=sql_text("0"))
    cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(10, 6), default=Decimal(0), server_default=sql_text("0")
    )
    verdict: Mapped[str | None] = mapped_column(String(10))
    error_code: Mapped[str | None] = mapped_column(String)
    llm_calls: Mapped[int] = mapped_column(Integer, default=0, server_default=sql_text("0"))
    degraded: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sql_text("false"))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RunStep(Base):
    __tablename__ = "run_steps"
    __table_args__ = (
        CheckConstraint(
            "status IN ('ok', 'error', 'timeout', 'unknown')", name="ck_run_steps_status"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("runs.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String(10))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    detail: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=sql_text("'{}'::jsonb")
    )


class Briefing(Base):
    __tablename__ = "briefings"
    __table_args__ = (
        UniqueConstraint("run_id", name="uq_briefings_run_id"),
        UniqueConstraint("briefing_date", name="uq_briefings_briefing_date"),
        CheckConstraint(
            "status IN ('published', 'needs_review', 'discarded')", name="ck_briefings_status"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("runs.id"))
    briefing_date: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    status: Mapped[str] = mapped_column(
        String(20), default="published", server_default=sql_text("'published'")
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # What the cited tasks and events were called, and when, keyed "task:<id>" or "event:<id>".
    cited: Mapped[dict[str, dict[str, str]]] = mapped_column(
        JSONB, default=dict, server_default=sql_text("'{}'::jsonb")
    )
    # Why it was held: "<category>:<entry>" codes from the reviewers, never their words.
    concerns: Mapped[list[str]] = mapped_column(
        JSONB, default=list, server_default=sql_text("'[]'::jsonb")
    )

    items: Mapped[list["BriefingItem"]] = relationship(
        back_populates="briefing",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="BriefingItem.position",
        lazy="selectin",
    )
    blocks: Mapped[list["FocusBlock"]] = relationship(
        back_populates="briefing",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="FocusBlock.starts_at",
        lazy="selectin",
    )


class BriefingItem(Base):
    __tablename__ = "briefing_items"
    __table_args__ = (
        CheckConstraint("label IN ('observed', 'suggested')", name="ck_briefing_items_label"),
        CheckConstraint("priority BETWEEN 1 AND 3", name="ck_briefing_items_priority"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    briefing_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("briefings.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(String(500))
    label: Mapped[str] = mapped_column(String(10))
    priority: Mapped[int] = mapped_column(Integer)
    sources: Mapped[list[str]] = mapped_column(
        JSONB, default=list, server_default=sql_text("'[]'::jsonb")
    )
    useful: Mapped[bool | None] = mapped_column(Boolean)  # the owner's answer, if any

    briefing: Mapped[Briefing] = relationship(back_populates="items")


class FocusBlock(Base):
    """A suggested stretch of time for one task."""

    __tablename__ = "focus_blocks"
    __table_args__ = (CheckConstraint("ends_at > starts_at", name="ck_focus_blocks_order"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    briefing_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("briefings.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer, default=0, server_default=sql_text("0"))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    task_id: Mapped[str] = mapped_column(String(256))
    text: Mapped[str] = mapped_column(String(200))

    briefing: Mapped[Briefing] = relationship(back_populates="blocks")


class Proposal(Base):
    """A suggested action, and what became of it."""

    __tablename__ = "proposals"
    __table_args__ = (
        UniqueConstraint("run_id", "position", name="uq_proposals_run_position"),
        CheckConstraint(
            "kind IN ('create_task', 'change_task', 'finish_task', 'remember')",
            name="ck_proposals_kind",
        ),
        CheckConstraint(
            "status IN ('proposed', 'applied', 'rejected', 'undone')", name="ck_proposals_status"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("runs.id", ondelete="CASCADE")
    )
    position: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(20))
    task_id: Mapped[str | None] = mapped_column(String(256))
    text: Mapped[str | None] = mapped_column(String(200))
    due_date: Mapped[date | None] = mapped_column(Date)
    priority: Mapped[int | None] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(200))
    sources: Mapped[list[str]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(
        String(10), default="proposed", server_default=sql_text("'proposed'")
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # What it acted on, and the whole task before and after: all that undo needs.
    target_id: Mapped[str | None] = mapped_column(String(36))
    before: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    after: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))


def include_app_object(
    obj: Any, name: str | None, type_: str, reflected: bool, compare_to: Any
) -> bool:
    """Alembic `include_object` hook: compare only tables in `Base.metadata`.

    LangGraph's checkpoint tables live in the same database but are not ours.
    """
    if type_ == "table":
        return name in Base.metadata.tables
    table = getattr(obj, "table", None)
    return table is None or table.name in Base.metadata.tables
