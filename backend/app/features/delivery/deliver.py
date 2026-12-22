"""Sends a run's briefing once to each channel that is switched on (spec 016)."""

import asyncio
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

from sqlalchemy import func, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.app.features.briefing.store import BriefingView, SqlBriefingStore
from backend.app.features.db.models import Run
from backend.app.features.delivery.channels import Channel, DeliveryError
from backend.app.features.delivery.render import as_email, as_slack
from backend.app.features.runs.repo import RunStore
from backend.app.features.runs.tracing import StepResult, traced_step

WAITS_S = (1.0, 2.0)  # so 3 tries in all
Sessions = async_sessionmaker[AsyncSession]
Sleep = Callable[[float], Awaitable[None]]


@dataclass(frozen=True)
class Delivered:
    channel: str
    error: str | None  # a code


async def _claim(sessions: Sessions, run_id: uuid.UUID) -> bool:
    """True once per run. Claimed before the send: a lost message is better than a repeated one."""
    mine = update(Run).where(Run.id == run_id, Run.delivered_at.is_(None))
    async with sessions.begin() as session:
        claimed = await session.scalar(mine.values(delivered_at=func.now()).returning(Run.id))
    return claimed is not None


async def _send(
    channel: Channel, view: BriefingView, tz: str, step: StepResult, sleep: Sleep
) -> None:
    payload = as_email(view, tz) if channel.name == "email" else as_slack(view, tz)
    for tries in range(1, len(WAITS_S) + 2):
        step.detail["attempts"] = tries
        try:
            await channel.send(payload)
            return
        except DeliveryError as error:
            if not error.retriable or tries > len(WAITS_S):
                # After the handover nobody can tell whether it arrived.
                step.status = "unknown" if error.handed_over else "error"
                step.detail["error"] = error.code
                return
            await sleep(error.retry_after or WAITS_S[tries - 1])
        except Exception as error:  # a bug in a channel must not fail the run
            step.status, step.detail["error"] = "error", type(error).__name__
            return


async def deliver(
    sessions: Sessions,
    run_id: uuid.UUID,
    channels: Sequence[Channel],
    sleep: Sleep = asyncio.sleep,
    tz: str = "Europe/London",
) -> list[Delivered]:
    view = await SqlBriefingStore(sessions).for_run(run_id) if channels else None
    if view is None or view.status not in ("published", "needs_review"):
        return []
    if not await _claim(sessions, run_id):
        return []
    results = []
    for channel in channels:
        step = StepResult(detail={"channel": channel.name})
        async with traced_step(RunStore(sessions), run_id, "deliver", result=step):
            await _send(channel, view, tz, step, sleep)
        error = step.detail.get("error")
        results.append(Delivered(channel.name, None if error is None else str(error)))
    return results
