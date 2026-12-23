"""The day's briefing for the dashboard (specs 006, 009 and 014)."""

import uuid
from datetime import UTC, date, datetime
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from backend.app.features.briefing.schema import MAX_ITEMS
from backend.app.features.briefing.store import BriefingView, SqlBriefingStore
from backend.app.features.config.settings import Settings
from backend.app.features.runs.repo import RunStore, RunSummary
from backend.app.features.schedule.schedule import next_run_at
from backend.app.features.web.auth import changes

router = APIRouter(prefix="/api/briefing")


class DayView(BaseModel):
    day: date
    tz: str
    next_run: datetime
    briefing: BriefingView | None
    run: RunSummary | None  # the day's latest run, whatever became of it


class ReviewIn(BaseModel):
    decision: Literal["publish", "discard"]


class FeedbackIn(BaseModel):
    useful: bool | None  # required, so that taking an answer back is always deliberate


@router.get("")
async def for_day(request: Request, day: date | None = None) -> DayView:
    settings: Settings = request.app.state.settings
    now = datetime.now(UTC)
    chosen = day or now.astimezone(ZoneInfo(settings.briefing_tz)).date()
    return DayView(
        day=chosen,
        tz=settings.briefing_tz,
        next_run=next_run_at(now, settings.briefing_tz, settings.briefing_at),
        briefing=await SqlBriefingStore(request.app.state.sessions).for_date(chosen),
        run=await RunStore(request.app.state.sessions).latest_for(chosen),
    )


@router.post("/{run_id}/review", status_code=204, dependencies=changes)
async def review(request: Request, run_id: uuid.UUID, data: ReviewIn) -> Response:
    """Names the run, not the day, so it can only be about the text the owner read."""
    status: Literal["published", "discarded"] = (
        "published" if data.decision == "publish" else "discarded"
    )
    result = await SqlBriefingStore(request.app.state.sessions).review(run_id, status)
    if result == "not_held":
        raise HTTPException(404)
    if result == "already_decided":
        raise HTTPException(409, result)
    return Response(status_code=204)


@router.put("/{run_id}/items/{position}/feedback", status_code=204, dependencies=changes)
async def rate(request: Request, run_id: uuid.UUID, position: int, data: FeedbackIn) -> Response:
    store = SqlBriefingStore(request.app.state.sessions)
    # A number the database cannot hold is just as unknown as any other.
    known = position in range(MAX_ITEMS) and await store.rate(run_id, position, data.useful)
    if not known:
        raise HTTPException(404)
    return Response(status_code=204)
