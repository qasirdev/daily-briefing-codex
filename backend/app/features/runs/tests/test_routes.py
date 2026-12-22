"""Run history over HTTP (spec 006, check 5)."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.app.features.db.models import Run
from backend.app.features.llm.client import LlmUsage
from backend.app.features.runs.repo import RunStore
from backend.app.features.web.testing import browser, web_app

pytestmark = pytest.mark.db
DAY = date(2026, 12, 14)
Sessions = async_sessionmaker[AsyncSession]


async def test_pages_have_no_gaps_or_repeats(db_sessionmaker: Sessions) -> None:
    store = RunStore(db_sessionmaker)
    made = {str(await store.create_run(DAY, "v")) for _ in range(45)}
    async with db_sessionmaker() as session:  # equal start times are the hard case
        await session.execute(update(Run).values(started_at=datetime(2026, 12, 14, 9, tzinfo=UTC)))
        await session.commit()
    seen: list[str] = []
    sizes = []
    with browser(web_app(db_sessionmaker)) as client:
        page = client.get("/api/runs").json()
        while True:
            seen += [run["id"] for run in page["runs"]]
            sizes.append(len(page["runs"]))
            if page["next"] is None:
                break
            page = client.get("/api/runs", params={"before": page["next"]}).json()
    assert sizes == [20, 20, 5]
    assert len(seen) == 45 and set(seen) == made


async def test_exactly_one_full_page_has_no_next(db_sessionmaker: Sessions) -> None:
    store = RunStore(db_sessionmaker)
    for _ in range(20):
        await store.create_run(DAY, "v")
    with browser(web_app(db_sessionmaker)) as client:
        assert client.get("/api/runs").json()["next"] is None


async def test_one_run_shows_its_steps_and_cost(db_sessionmaker: Sessions) -> None:
    store = RunStore(db_sessionmaker)
    run_id = await store.create_run(DAY, "planner_v1")
    now = datetime.now(UTC)
    await store.record_step(run_id, "plan", "ok", now, now, {"attempt": 1})
    await store.add_usage(run_id, LlmUsage(10, 5, Decimal("0.02")), "m/one")
    await store.finish_run(run_id, "failed", None, "validation_failed")
    with browser(web_app(db_sessionmaker)) as client:
        run = client.get(f"/api/runs/{run_id}").json()
        assert client.get(f"/api/runs/{str(run_id)[:-1]}").status_code == 422
        assert client.get("/api/runs/00000000-0000-0000-0000-000000000000").status_code == 404
    assert (run["status"], run["error_code"], run["models"]) == (
        "failed",
        "validation_failed",
        "m/one",
    )
    assert (run["input_tokens"], run["output_tokens"], run["cost_usd"]) == (10, 5, "0.020000")
    assert [(s["name"], s["status"], s["detail"]) for s in run["steps"]] == [
        ("plan", "ok", {"attempt": 1})
    ]
