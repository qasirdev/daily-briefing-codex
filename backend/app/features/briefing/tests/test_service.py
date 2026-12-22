"""A whole run, its limits, and recovery (spec 005, checks 1 and 3 to 8)."""

import asyncio
import logging
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from backend.app.features.briefing.graph import RunRecorder
from backend.app.features.briefing.service import resume_run, start_run
from backend.app.features.briefing.tests.fakes import (
    DAY,
    GOOD,
    INVENTED,
    TASK,
    TASKS_ONLY,
    TZ,
    BrokenCalendar,
    MemoryRuns,
    MemoryStore,
    Tasks,
    make_deps,
    reply,
)
from backend.app.features.calendar.source import (
    CalendarAuthError,
    CalendarError,
    CalendarScopeError,
)
from backend.app.features.llm.client import LlmError, LlmReply, LlmUsage
from backend.app.features.llm.fake import FakeLlm
from backend.app.features.runs.limits import RunLimits
from backend.app.features.runs.repo import RunState, RunStore

_REAL_STORE_FITS: type[RunRecorder] = RunStore  # checked by mypy
REVIEWS = ["verify", "critique"]  # side by side; test_review_run.py stops them
STEPS = ["load_inputs", "screen", "plan", "validate", *REVIEWS, "decide", "persist"]


class Killed(BaseException):
    """Stands in for the process dying: nothing in the app catches it."""


async def test_good_reply_is_saved() -> None:
    runs, store = MemoryRuns(), MemoryStore()
    result = await start_run(
        make_deps(FakeLlm([GOOD]), runs=runs, store=store), InMemorySaver(), DAY, TZ
    )
    assert (result.status, result.items, result.blocks) == ("succeeded", 2, 1)
    assert list(store.saved) == [result.run_id]
    assert runs.step_names() == STEPS
    assert {status for _, status, _ in runs.steps} == {"ok"}
    assert runs.states[result.run_id] == RunState("succeeded", None)
    ((_, detail),) = runs.named("plan")
    assert detail["model"] == "fake/model" and detail["cost_usd"] == 0.001
    assert (runs.calls, runs.cost, runs.degraded) == (3, Decimal("0.001"), False)


async def test_bad_reply_is_repaired() -> None:
    runs, planner = MemoryRuns(), FakeLlm([INVENTED, GOOD])
    result = await start_run(make_deps(planner, runs=runs), InMemorySaver(), DAY, TZ)
    assert result.status == "succeeded"
    assert "unknown_source:0" in planner.calls[1][1]
    assert [d["problems"] for _, d in runs.named("validate")] == ["unknown_source:0", ""]


async def test_run_fails_after_two_repairs() -> None:
    store, planner = MemoryStore(), FakeLlm([INVENTED] * 4)
    result = await start_run(make_deps(planner, store=store), InMemorySaver(), DAY, TZ)
    assert (result.status, result.error_code) == ("failed", "validation_failed")
    assert result.problems == ["unknown_source:0"]
    assert len(planner.calls) == 3
    assert store.saved == {}


async def test_temporary_calendar_failure_gives_a_tasks_only_briefing() -> None:
    runs, planner = MemoryRuns(), FakeLlm([TASKS_ONLY])
    down = BrokenCalendar(CalendarError("HTTP 503"))
    result = await start_run(make_deps(planner, runs=runs, calendar=down), InMemorySaver(), DAY, TZ)
    assert (result.status, result.degraded, runs.degraded) == ("succeeded", ["calendar"], True)
    assert "could not be read" in planner.calls[0][1]


@pytest.mark.parametrize(
    ("error", "code"),
    [(CalendarAuthError(400), "calendar_auth"), (CalendarScopeError("x"), "CalendarScopeError")],
)
async def test_permanent_calendar_failure_fails_the_run(error: Exception, code: str) -> None:
    planner = FakeLlm([])
    result = await start_run(
        make_deps(planner, calendar=BrokenCalendar(error)), InMemorySaver(), DAY, TZ
    )
    assert (result.status, result.error_code) == ("failed", code)
    assert planner.calls == []


@pytest.mark.parametrize("position", [n for n, s in enumerate(STEPS) if s not in REVIEWS])
async def test_run_killed_in_any_step_resumes_there(position: int) -> None:
    """The step's record is its last act, so dying there loses the step but nothing before it."""
    step = STEPS[position]

    class DyingRuns(MemoryRuns):
        alive = False

        async def record_step(self, run_id: uuid.UUID, name: str, *rest: Any) -> None:
            if name == step and not self.alive:
                raise Killed
            await super().record_step(run_id, name, *rest)

    runs, store, saver, tasks = DyingRuns(), MemoryStore(), InMemorySaver(), Tasks()
    planner = FakeLlm([GOOD, GOOD])
    deps = make_deps(planner, runs=runs, store=store, tasks=tasks)
    with pytest.raises(Killed):
        await start_run(deps, saver, DAY, TZ)
    (run_id,) = runs.states
    assert runs.states[run_id].status == "in_progress"

    runs.alive = True
    result = await resume_run(deps, saver, run_id)
    assert (result.run_id, result.status) == (run_id, "succeeded")
    assert list(store.saved) == [run_id]
    # Each other step ran once; the one that died is noted, then runs again.
    expected = [*STEPS[:position], step, *STEPS[position:]]
    assert runs.step_names() == expected
    assert runs.steps[position][1:] == ("unknown", {"reason": "interrupted"})
    assert tasks.calls == (2 if step == "load_inputs" else 1)
    assert len(planner.calls) == (2 if step == "plan" else 1)


async def test_run_killed_before_recording_its_end_is_completed() -> None:
    class DyingRuns(MemoryRuns):
        alive = False

        async def finish_run(self, *args: Any) -> None:
            if not self.alive:
                raise Killed
            await super().finish_run(*args)

    runs, saver, planner = DyingRuns(), InMemorySaver(), FakeLlm([GOOD])
    deps = make_deps(planner, runs=runs)
    with pytest.raises(Killed):
        await start_run(deps, saver, DAY, TZ)
    (run_id,) = runs.states
    runs.alive = True
    result = await resume_run(deps, saver, run_id)
    assert (result.status, result.items) == ("succeeded", 2)
    assert runs.states[run_id].status == "succeeded"
    assert len(planner.calls) == 1


async def test_run_killed_before_its_first_checkpoint_is_closed() -> None:
    runs = MemoryRuns()
    run_id = await runs.create_run(DAY, "v")
    result = await resume_run(make_deps(FakeLlm([]), runs=runs), InMemorySaver(), run_id)
    assert result.error_code == "nothing_to_resume"
    assert runs.states[run_id] == RunState("failed", "nothing_to_resume")


async def test_failed_model_call_can_be_resumed() -> None:
    runs, saver, tasks = MemoryRuns(), InMemorySaver(), Tasks()
    planner = FakeLlm([LlmError("RateLimitError (HTTP 429)"), GOOD])
    deps = make_deps(planner, runs=runs, tasks=tasks)
    first = await start_run(deps, saver, DAY, TZ)
    assert (first.status, first.error_code) == ("failed", "LlmError")
    assert (await resume_run(deps, saver, first.run_id)).status == "succeeded"
    assert [status for status, _ in runs.named("plan")] == ["error", "ok"]
    assert tasks.calls == 1


async def test_unknown_or_finished_run_is_not_resumed() -> None:
    runs, saver = MemoryRuns(), InMemorySaver()
    deps = make_deps(FakeLlm([GOOD]), runs=runs)
    done = await start_run(deps, saver, DAY, TZ)
    assert (await resume_run(deps, saver, done.run_id)).error_code == "already_succeeded"
    assert runs.states[done.run_id].status == "succeeded"
    assert (await resume_run(deps, saver, uuid.uuid4())).error_code == "unknown_run"


@pytest.mark.parametrize(
    ("limits", "code"),
    [
        (RunLimits(max_llm_calls=2), "budget_calls"),
        (RunLimits(max_cost_usd=Decimal("0.0015")), "budget_cost"),
    ],
)
async def test_spent_budget_ends_the_run_for_good(limits: RunLimits, code: str) -> None:
    runs, saver = MemoryRuns(), InMemorySaver()
    planner = FakeLlm([INVENTED, INVENTED, GOOD])
    deps = make_deps(planner, runs=runs, limits=limits)
    first = await start_run(deps, saver, DAY, TZ)
    assert (first.status, first.error_code) == ("failed", code)
    assert (await resume_run(deps, saver, first.run_id)).error_code == code
    assert len(planner.calls) == 2


class SlowLlm:
    """The first call never answers."""

    def __init__(self) -> None:
        self.calls = 0

    async def complete(
        self, *, system: str, user: str, json_schema: dict[str, Any] | None = None
    ) -> LlmReply:
        self.calls += 1
        if self.calls == 1:
            await asyncio.Event().wait()
        return LlmReply(GOOD, "fake/model", LlmUsage(0, 0, Decimal(0)))


async def test_timeout_stops_the_run_and_can_be_resumed() -> None:
    runs, saver = MemoryRuns(), InMemorySaver()
    deps = make_deps(SlowLlm(), runs=runs, limits=RunLimits(timeout_s=0.5))
    first = await start_run(deps, saver, DAY, TZ)
    assert (first.status, first.error_code) == ("failed", "run_timeout")
    assert (await resume_run(deps, saver, first.run_id)).status == "succeeded"
    assert [status for status, _ in runs.named("plan")] == ["timeout", "ok"]
    assert runs.calls == 4  # the call that timed out still counts


async def test_cancelled_run_is_recorded_and_the_cancel_passed_on() -> None:
    runs, planner = MemoryRuns(), SlowLlm()
    run = asyncio.create_task(start_run(make_deps(planner, runs=runs), InMemorySaver(), DAY, TZ))
    async with asyncio.timeout(5):
        while not planner.calls:
            await asyncio.sleep(0.01)
    run.cancel()
    with pytest.raises(asyncio.CancelledError):
        await run
    assert list(runs.states.values()) == [RunState("failed", "interrupted")]


async def test_a_run_for_a_far_date_keeps_newer_checkpoints() -> None:
    runs, saver = MemoryRuns(), InMemorySaver()
    first = await start_run(make_deps(FakeLlm([GOOD]), runs=runs), saver, DAY, TZ)
    runs.days[first.run_id] = datetime.now(UTC).date()
    await start_run(make_deps(FakeLlm([GOOD] * 3), runs=runs), saver, date(9000, 1, 1), TZ)
    assert await saver.aget_tuple({"configurable": {"thread_id": str(first.run_id)}}) is not None


async def test_checkpoints_older_than_two_weeks_are_deleted() -> None:
    runs, saver = MemoryRuns(), InMemorySaver()
    deps = make_deps(FakeLlm([GOOD] * 3), runs=runs)
    ages = (40, 15, 14)
    ids = [(await start_run(deps, saver, DAY, TZ)).run_id for _ in ages]
    for run_id, age in zip(ids, ages, strict=True):
        runs.days[run_id] = DAY - timedelta(days=age)
    await start_run(make_deps(FakeLlm([GOOD]), runs=runs), saver, DAY, TZ)
    kept = [
        await saver.aget_tuple({"configurable": {"thread_id": str(run_id)}}) is not None
        for run_id in ids
    ]
    assert kept == [False, False, True]


@pytest.mark.parametrize("ending", [GOOD, RuntimeError("PRIVATE-REPLY")])
async def test_no_text_in_logs_spans_or_records(
    ending: str | Exception, caplog: pytest.LogCaptureFixture
) -> None:
    exporter, provider = InMemorySpanExporter(), TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    runs = MemoryRuns()
    task = TASK.model_copy(update={"title": "PRIVATE-TITLE", "notes": "PRIVATE-NOTES"})
    deps = make_deps(
        FakeLlm([reply(items="PRIVATE-REPLY"), ending]),
        runs=runs,
        tasks=Tasks(task),
        tracer=provider.get_tracer("test"),
    )
    with caplog.at_level(logging.DEBUG):
        result = await start_run(deps, InMemorySaver(), DAY, TZ)
    spans = exporter.get_finished_spans()
    assert {"briefing.run", "briefing.plan"} <= {s.name for s in spans}
    seen = [s.to_json() for s in spans] + [repr(runs.steps), repr(result), caplog.text]
    assert "PRIVATE" not in "\n".join(seen)
