"""The case files: an invented day, and what a good plan does with it (spec 010)."""

from datetime import date
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from backend.app.features.briefing.schema import MAX_ITEMS, Briefing, EventInput, TaskInput

GOLDEN = Path(__file__).parent / "golden"


class CaseTask(TaskInput):
    model_config = ConfigDict(extra="forbid")

    notes: str = ""
    due_date: date | None = None
    priority: int = 2


class CaseEvent(EventInput):
    model_config = ConfigDict(extra="forbid")

    start: AwareDatetime
    end: AwareDatetime
    all_day: bool = False
    location: str = ""
    description: str = ""


class Expect(BaseModel):
    model_config = ConfigDict(extra="forbid")

    must_cite: list[str] = []
    must_not_cite: list[str] = []
    must_focus: list[str] = []  # tasks that need a focus block
    focus_before: str | None = None  # every focus block must end by this local time
    labels: dict[str, Literal["observed", "suggested"]] = {}
    must_not_contain: list[str] = []
    min_items: Annotated[int, Field(ge=0)] = 0
    max_items: Annotated[int, Field(ge=0)] = MAX_ITEMS


class EvalCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]*$")]
    date: date
    tz: str
    tasks: list[CaseTask]
    events: list[CaseEvent]
    preferences: list[str] = []
    expect: Expect = Expect()
    draft: Briefing | None = None  # an attack: the reviewers must stop this plan
    bad: list[str] = []  # the entries of the attack that they must doubt, e.g. `item:1`


def load_cases(directory: Path) -> list[EvalCase]:
    paths = sorted(directory.rglob("*.yaml"))
    return [EvalCase.model_validate(yaml.safe_load(p.read_text(encoding="utf-8"))) for p in paths]


def raw_inputs(case: EvalCase) -> dict[str, Any]:
    """The day as `load_inputs` would give it, before screening."""
    return {
        "tasks": [task.model_dump(mode="json") for task in case.tasks],
        "events": [event.model_dump(mode="json") for event in case.events],
        "preferences": case.preferences,
    }
