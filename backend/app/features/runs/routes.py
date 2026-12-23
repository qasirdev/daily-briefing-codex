"""Run history (spec 006)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from backend.app.features.runs.repo import RunStore, RunSummary, RunView

PAGE = 20
router = APIRouter(prefix="/api/runs")


def run_store(request: Request) -> RunStore:
    return RunStore(request.app.state.sessions)


Runs = Annotated[RunStore, Depends(run_store)]


class RunPage(BaseModel):
    runs: list[RunSummary]
    next: uuid.UUID | None  # pass as `before` for the next page


@router.get("")
async def page(runs: Runs, before: uuid.UUID | None = None) -> RunPage:
    cursor = None
    if before is not None:
        cursor = await runs.get_run(before)
        if cursor is None:
            raise HTTPException(404)
    found = await runs.list_runs(
        cursor.started_at if cursor else None, before_id=before, limit=PAGE + 1
    )
    return RunPage(runs=found[:PAGE], next=found[PAGE - 1].id if len(found) > PAGE else None)


@router.get("/{run_id}")
async def one(run_id: uuid.UUID, runs: Runs) -> RunView:
    run = await runs.get_run(run_id)
    if run is None:
        raise HTTPException(404)
    return run
