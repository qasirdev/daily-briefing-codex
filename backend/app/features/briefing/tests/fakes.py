"""Shared fakes and invented data for the briefing tests."""

import json
import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from opentelemetry.trace import Tracer

from backend.app.features.briefing.graph import GraphDeps
from backend.app.features.briefing.schema import Briefing, BriefingInputs, EventInput, TaskInput
from backend.app.features.calendar.fixture import FixtureCalendarSource
from backend.app.features.calendar.source import CalendarEvent, CalendarSource
from backend.app.features.llm.client import LlmClient, LlmUsage
from backend.app.features.review.testing import FakeReviewer
from backend.app.features.runs.limits import TERMINAL_ERROR_CODES, ReserveResult, RunLimits
from backend.app.features.runs.repo import RunState

DAY = date(2026, 12, 14)  # winter, so London is on UTC
TZ = "Europe/London"
TASK = TaskInput(id="t1", title="Write report", notes="", due_date=None, priority=2)
STANDUP = CalendarEvent(
    id="e1",
    title="Standup",
    start=datetime(2026, 12, 14, 9, 30, tzinfo=UTC),
    end=datetime(2026, 12, 14, 10, 0, tzinfo=UTC),
    all_day=False,
    location=None,
    description=None,
)
MEETING: dict[str, Any] = {
    "text": "Standup at 09:30",
    "label": "observed",
    "sources": [{"kind": "event", "id": "e1"}],
    "priority": 1,
}
REPORT: dict[str, Any] = {
    "text": "Finish the report",
    "label": "suggested",
    "sources": [{"kind": "task", "id": "t1"}],
    "priority": 2,
}
FOCUS: dict[str, Any] = {"start": "10:00", "end": "11:30", "task_id": "t1", "text": "Draft it"}

FOLLOW_UP: dict[str, Any] = {
    "kind": "create_task",
    "task_id": None,
    "text": "Share the report",
    "due_date": "2026-12-15",
    "priority": 2,
    "reason": "The report needs readers",
    "sources": [{"kind": "task", "id": "t1"}],
}
CHANGE: dict[str, Any] = {**FOLLOW_UP, "kind": "change_task", "task_id": "t1", "text": None}
FINISH: dict[str, Any] = {**CHANGE, "kind": "finish_task", "due_date": None, "priority": None}
REMEMBER: dict[str, Any] = {**FINISH, "kind": "remember", "task_id": None, "text": "Write early"}


def reply(**changes: Any) -> str:
    whole = {"date": DAY.isoformat(), "items": [MEETING, REPORT], "blocks": [FOCUS]}
    return json.dumps({**whole, **changes})


GOOD = reply()
TASKS_ONLY = reply(items=[REPORT])
INVENTED = reply(items=[{**REPORT, "sources": [{"kind": "task", "id": "t9"}]}])


def briefing(**changes: Any) -> Briefing:
    return Briefing.model_validate_json(reply(**changes))


def inputs(**changes: Any) -> BriefingInputs:
    event = EventInput(
        id="e1",
        title="Standup",
        start=STANDUP.start,
        end=STANDUP.end,
        all_day=False,
        location="",
        description="",
    )
    whole = {"date": DAY, "tz": TZ, "tasks": [TASK], "events": [event], "flags": {}}
    return BriefingInputs.model_validate({**whole, **changes})


class Tasks:
    """Counts its calls, so a test can prove a step was not repeated."""

    def __init__(self, *tasks: TaskInput) -> None:
        self.calls = 0
        self._tasks = list(tasks or (TASK,))

    async def __call__(self) -> list[TaskInput]:
        self.calls += 1
        return self._tasks


class BrokenCalendar:
    def __init__(self, error: Exception) -> None:
        self._error = error

    async def events_for_day(self, day: date, tz: ZoneInfo) -> list[CalendarEvent]:
        raise self._error


class MemoryStore:
    def __init__(self) -> None:
        self.saved: dict[uuid.UUID, tuple[Briefing, str]] = {}

    async def save(
        self,
        run_id: uuid.UUID,
        briefing: Briefing,
        inputs: BriefingInputs,
        status: Any = "published",
        concerns: Sequence[str] = (),
    ) -> None:
        self.concerns = list(concerns)
        self.saved.setdefault(run_id, (briefing, status))


class MemoryRuns:
    """`RunStore` in memory. Like it, rejects unknown runs."""

    def __init__(self) -> None:
        self.days: dict[uuid.UUID, date] = {}
        self.states: dict[uuid.UUID, RunState] = {}
        self.verdicts: dict[uuid.UUID, str | None] = {}
        self.steps: list[tuple[str, str, dict[str, Any]]] = []
        self.calls = 0
        self.cost = Decimal(0)
        self.degraded: bool | None = None

    async def create_run(self, run_date: date, prompt_version: str) -> uuid.UUID:
        run_id = uuid.uuid4()
        self.days[run_id] = run_date
        self.states[run_id] = RunState("in_progress", None)
        return run_id

    async def record_step(
        self,
        run_id: uuid.UUID,
        name: str,
        status: Any,
        started_at: datetime,
        finished_at: datetime,
        detail: dict[str, Any],
    ) -> None:
        assert run_id in self.days
        self.steps.append((name, status, detail))

    async def reserve_llm_call(
        self, run_id: uuid.UUID, max_calls: int, max_cost: Decimal
    ) -> ReserveResult:
        if self.calls >= max_calls:
            return "budget_calls"
        if self.cost >= max_cost:
            return "budget_cost"
        self.calls += 1
        return "ok"

    async def add_usage(self, run_id: uuid.UUID, usage: LlmUsage, model: str) -> Decimal:
        self.cost += usage.cost_usd
        return self.cost

    async def run_state(self, run_id: uuid.UUID) -> RunState | None:
        return self.states.get(run_id)

    async def finish_run(
        self, run_id: uuid.UUID, status: Any, verdict: Any, error_code: str | None
    ) -> None:
        self.states[run_id] = RunState(status, error_code)
        self.verdicts[run_id] = verdict

    async def run_ids_before(self, cutoff: date) -> list[uuid.UUID]:
        return [run_id for run_id, day in self.days.items() if day < cutoff]

    async def mark_degraded(self, run_id: uuid.UUID, degraded: bool = True) -> None:
        self.degraded = degraded

    async def reopen_run(self, run_id: uuid.UUID) -> bool:
        assert self.states[run_id].error_code not in TERMINAL_ERROR_CODES
        self.states[run_id] = RunState("in_progress", None)
        return True

    def step_names(self) -> list[str]:
        """In order; the two reviewers work side by side, so their order is not kept."""
        names = [name for name, _, _ in self.steps]
        for n in range(len(names) - 1):
            if names[n : n + 2] == ["critique", "verify"]:
                names[n : n + 2] = ["verify", "critique"]
        return names

    def named(self, name: str) -> list[tuple[str, dict[str, Any]]]:
        return [(status, detail) for step, status, detail in self.steps if step == name]


def make_deps(
    planner: LlmClient,
    *,
    reviewers: Sequence[LlmClient] | None = None,
    tasks: Tasks | None = None,
    preferences: Sequence[str] = (),
    calendar: CalendarSource | None = None,
    store: MemoryStore | None = None,
    runs: MemoryRuns | None = None,
    limits: RunLimits | None = None,
    tracer: Tracer | None = None,
) -> GraphDeps:
    verifier, critic, adversary = reviewers or [FakeReviewer() for _ in range(3)]

    async def load_preferences() -> list[str]:
        return list(preferences)

    return GraphDeps(
        load_tasks=tasks or Tasks(),
        load_preferences=load_preferences,
        calendar=calendar or FixtureCalendarSource([STANDUP]),
        agents={
            "planner": planner,
            "verifier": verifier,
            "critic": critic,
            "adversary": adversary,
        },
        store=store or MemoryStore(),
        runs=runs or MemoryRuns(),
        limits=limits or RunLimits(),
        tracer=tracer,
    )
