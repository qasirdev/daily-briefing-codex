"""Cards over HTTP (spec 013, checks 1, 6 and 8)."""

import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.app.features.briefing.store import SqlBriefingStore
from backend.app.features.briefing.tests.fakes import FOLLOW_UP, TZ, briefing, inputs
from backend.app.features.runs.repo import RunStore
from backend.app.features.web.testing import browser, web_app

pytestmark = pytest.mark.db


async def test_a_card_is_approved_and_undone(
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    today = datetime.now(ZoneInfo(TZ)).date()
    run_id = await RunStore(db_sessionmaker).create_run(today, "v")
    plan = briefing(date=today.isoformat(), proposals=[FOLLOW_UP])
    await SqlBriefingStore(db_sessionmaker).save(run_id, plan, inputs(date=today))
    with browser(web_app(db_sessionmaker)) as client:

        def card() -> dict[str, object]:
            return dict(client.get("/api/briefing").json()["briefing"]["proposals"][0])

        first = card()
        assert (first["status"], first["decided_at"]) == ("proposed", None)
        url = f"/api/proposals/{first['id']}"
        assert client.post(f"{url}/approve").status_code == 204
        assert [task["title"] for task in client.get("/api/tasks").json()] == ["Share the report"]
        assert card()["status"] == "applied" and card()["decided_at"] is not None
        refused = client.post(f"{url}/reject")
        assert (refused.status_code, refused.json()) == (409, {"error": "already_decided"})
        assert client.post(f"{url}/undo").status_code == 204
        assert client.get("/api/tasks").json() == []
        assert client.post(f"/api/proposals/{uuid.uuid4()}/undo").status_code == 404
        assert client.post(f"{url}/destroy").status_code == 422
