"""What the planner is shown and what it must return (spec 005)."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend.app.features.db.text import Storable

MAX_ITEMS = 12
MAX_BLOCKS = 8
MAX_PROPOSALS = 4


class _Reply(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Source(_Reply):
    kind: Literal["task", "event"]
    id: Annotated[str, Field(min_length=1, max_length=256)]


class BriefingItem(_Reply):
    text: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500), Storable
    ]
    label: Literal["observed", "suggested"]
    sources: Annotated[list[Source], Field(min_length=1)]
    priority: Annotated[int, Field(ge=1, le=3)]


_Clock = Annotated[str, Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]


class FocusBlock(_Reply):
    """A suggested stretch of the day for one task, in local time."""

    start: _Clock
    end: _Clock
    task_id: Annotated[str, Field(min_length=1, max_length=256)]
    text: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200), Storable
    ]


class Proposal(_Reply):
    """A suggested action. Which fields a kind needs is checked in `validate.py`."""

    kind: Literal["create_task", "change_task", "finish_task", "remember"]
    task_id: Annotated[str, Field(min_length=1, max_length=256)] | None
    text: Annotated[str, Field(min_length=1, max_length=200)] | None  # a title, or what to remember
    due_date: date | None
    priority: Annotated[int, Field(ge=1, le=3)] | None
    reason: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200), Storable
    ]
    sources: Annotated[list[Source], Field(min_length=1)]


class Briefing(_Reply):
    date: date
    items: Annotated[list[BriefingItem], Field(max_length=MAX_ITEMS)]
    blocks: Annotated[list[FocusBlock], Field(max_length=MAX_BLOCKS)]
    proposals: Annotated[list[Proposal], Field(max_length=MAX_PROPOSALS)] = []


class TaskInput(BaseModel):
    id: str
    title: str
    notes: str
    due_date: date | None
    priority: int


class EventInput(BaseModel):
    id: str
    title: str
    start: datetime
    end: datetime
    all_day: bool
    location: str
    description: str


class BriefingInputs(BaseModel):
    date: date
    tz: str
    tasks: list[TaskInput]
    events: list[EventInput]
    preferences: list[str] = []
    # Screening flags, keyed "task:<id>", "event:<id>" or "preference:<n>".
    flags: dict[str, list[str]]


BRIEFING_JSON_SCHEMA = Briefing.model_json_schema()
