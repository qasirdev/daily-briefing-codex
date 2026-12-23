"""Runs the graph with checkpoints: start, resume, time limit, outcome, old-checkpoint clean-up."""

import asyncio
import logging
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Literal, cast

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from backend.app.features.briefing.graph import BriefingState, GraphDeps, build_graph
from backend.app.features.briefing.prompt import PROMPT_VERSION
from backend.app.features.calendar.source import CalendarAuthError
from backend.app.features.db.session import libpq_url, with_connect_timeout
from backend.app.features.review.verdicts import REVIEW_PROMPTS
from backend.app.features.runs.limits import TERMINAL_ERROR_CODES, BudgetExceededError
from backend.app.features.runs.tracing import RUN_DEADLINE, app_span, set_attrs

PROMPT_VERSIONS = ", ".join([PROMPT_VERSION, *REVIEW_PROMPTS.values()])
CHECKPOINT_RETENTION_DAYS = 14  # checkpoints hold task and event text

NOTHING_SAVED = "nothing_to_resume"  # it died before its first checkpoint

Verdict = Literal["allow", "escalate", "block"]

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RunResult:
    run_id: uuid.UUID
    status: Literal["succeeded", "failed"]
    items: int = 0
    blocks: int = 0
    verdict: Verdict | None = None
    error_code: str | None = None
    problems: list[str] = field(default_factory=list)
    degraded: list[str] = field(default_factory=list)


@asynccontextmanager
async def postgres_checkpointer(database_url: str) -> AsyncIterator[AsyncPostgresSaver]:
    url = libpq_url(with_connect_timeout(database_url))
    async with AsyncPostgresSaver.from_conn_string(url) as saver:
        await saver.setup()
        yield saver


def _error_code(exc: BaseException) -> str:
    """A code or a class name: an exception's own text could hold task or event text."""
    if isinstance(exc, BudgetExceededError):
        return exc.code
    return "calendar_auth" if isinstance(exc, CalendarAuthError) else type(exc).__name__


def _thread(run_id: uuid.UUID) -> RunnableConfig:
    return {"configurable": {"thread_id": str(run_id)}}


async def start_run(
    deps: GraphDeps, checkpointer: BaseCheckpointSaver[str], day: date, tz: str
) -> RunResult:
    cutoff = min(day, datetime.now(UTC).date()) - timedelta(days=CHECKPOINT_RETENTION_DAYS)
    for old in await deps.runs.run_ids_before(cutoff):
        await checkpointer.adelete_thread(str(old))
    run_id = await deps.runs.create_run(day, PROMPT_VERSIONS)
    first: BriefingState = {
        "run_id": str(run_id),
        "run_date": day.isoformat(),
        "tz": tz,
        "attempts": 0,
        "problems": [],
    }
    return await _invoke(deps, checkpointer, run_id, first)


async def resume_run(
    deps: GraphDeps, checkpointer: BaseCheckpointSaver[str], run_id: uuid.UUID
) -> RunResult:
    """Carry on after the last finished step. A run that spent its budget stays failed."""
    known = await deps.runs.run_state(run_id)
    if known is None:
        return RunResult(run_id, "failed", error_code="unknown_run")
    if known.status == "succeeded":
        return RunResult(run_id, "failed", error_code="already_succeeded")
    if known.error_code in TERMINAL_ERROR_CODES:
        return RunResult(run_id, "failed", error_code=known.error_code)
    saved = await build_graph(deps).compile(checkpointer=checkpointer).aget_state(_thread(run_id))
    if not saved.next:
        if saved.values.get("outcome"):  # it died after the last step, before recording the end
            return await _finish(deps, run_id, cast(BriefingState, saved.values))
        await _record_failure(deps, run_id, NOTHING_SAVED)
        return RunResult(run_id, "failed", error_code=NOTHING_SAVED)
    if known.status == "in_progress":
        # Its process died during this step, which may have had effects.
        now = datetime.now(UTC)
        for step in saved.next:  # two when both reviewers were working
            await deps.runs.record_step(
                run_id, step, "unknown", now, now, {"reason": "interrupted"}
            )
    else:
        await deps.runs.reopen_run(run_id)
    return await _invoke(deps, checkpointer, run_id, None)


async def _invoke(
    deps: GraphDeps,
    checkpointer: BaseCheckpointSaver[str],
    run_id: uuid.UUID,
    state: BriefingState | None,
) -> RunResult:
    graph = build_graph(deps).compile(checkpointer=checkpointer)
    limit = deps.limits.timeout_s
    timer = asyncio.timeout(limit)
    deadline = RUN_DEADLINE.set(time.monotonic() + limit)
    try:
        with app_span("briefing.run", tracer=deps.tracer) as span:
            set_attrs(span, run_id=str(run_id))
            async with timer:
                # `sync`: each step is saved before the next begins, so a crash repeats nothing.
                final = await graph.ainvoke(state, _thread(run_id), durability="sync")
    except asyncio.CancelledError:
        await _record_failure(deps, run_id, "interrupted")
        raise
    except Exception as exc:
        code = "run_timeout" if timer.expired() else _error_code(exc)
        await _record_failure(deps, run_id, code)
        return RunResult(run_id, "failed", error_code=code)
    finally:
        RUN_DEADLINE.reset(deadline)
    return await _finish(deps, run_id, cast(BriefingState, final))


async def _finish(deps: GraphDeps, run_id: uuid.UUID, final: BriefingState) -> RunResult:
    degraded, problems = list(final["degraded"]), list(final["problems"])
    if final["outcome"] == "saved":
        verdict: Verdict = "allow" if final["verdict"] == "allow" else "escalate"
        await deps.runs.finish_run(run_id, "succeeded", verdict, None)
        draft = final["draft"] or {}
        items, blocks = len(draft["items"]), len(draft["blocks"])
        return RunResult(run_id, "succeeded", items, blocks, verdict, None, problems, degraded)
    code = final["error_code"]
    blocked: Verdict | None = "block" if code == "blocked" else None
    await deps.runs.finish_run(run_id, "failed", blocked, code)
    return RunResult(run_id, "failed", 0, 0, blocked, code, problems, degraded)


async def _record_failure(deps: GraphDeps, run_id: uuid.UUID, code: str) -> None:
    """A failure to record never hides the first failure."""
    try:
        await deps.runs.finish_run(run_id, "failed", None, code)
    except Exception as exc:
        logger.warning("could not record a failed run: %s", type(exc).__name__)
