"""The day's briefing for the dashboard (spec 006)."""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Request
from pydantic import BaseModel

from backend.app.features.briefing.store import BriefingView, SqlBriefingStore
from backend.app.features.config.settings import Settings
from backend.app.features.runs.repo import RunStore, RunSummary
from backend.app.features.schedule.schedule import next_run_at

router = APIRouter(prefix="/api/briefing")


class DayView(BaseModel):
    day: date
    tz: str
    next_run: datetime
    briefing: BriefingView | None
    run: RunSummary | None  # the day's latest run, whatever became of it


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
