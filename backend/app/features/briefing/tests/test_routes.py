"""The day's briefing over HTTP (spec 006, check 4)."""

import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.app.features.briefing.store import SqlBriefingStore
from backend.app.features.briefing.tests.fakes import DAY, TZ, briefing, inputs
from backend.app.features.runs.repo import RunStore
from backend.app.features.web.testing import browser, web_app

pytestmark = pytest.mark.db
Sessions = async_sessionmaker[AsyncSession]


async def test_a_day_with_a_briefing(db_sessionmaker: Sessions) -> None:
    runs = RunStore(db_sessionmaker)
    run_id = await runs.create_run(DAY, "v")
    await runs.mark_degraded(run_id)
    await SqlBriefingStore(db_sessionmaker).save(run_id, briefing(), inputs(), "needs_review")
    with browser(web_app(db_sessionmaker)) as client:
        view = client.get("/api/briefing", params={"day": DAY.isoformat()}).json()
    shown = view["briefing"]
    assert (shown["status"], shown["degraded"]) == ("needs_review", True)
    assert shown["items"][0] == {
        "position": 0,
        "text": "Standup at 09:30",
        "label": "observed",
        "priority": 1,
        "useful": None,
        "sources": [
            {
                "kind": "event",
                "id": "e1",
                "title": "Standup",
                "starts_at": "2026-12-14T09:30:00Z",
                "ends_at": "2026-12-14T10:00:00Z",
            }
        ],
    }
    assert [(b["starts_at"], b["task"]["title"]) for b in shown["blocks"]] == [
        ("2026-12-14T10:00:00Z", "Write report")
    ]
    assert (view["run"]["id"], view["run"]["status"]) == (str(run_id), "in_progress")


async def test_a_day_without_one(db_sessionmaker: Sessions) -> None:
    before = datetime.now(ZoneInfo(TZ))
    with browser(web_app(db_sessionmaker)) as client:
        view = client.get("/api/briefing").json()
        assert client.get("/api/briefing", params={"day": "soon"}).status_code == 422
    assert (view["briefing"], view["run"], view["tz"]) == (None, None, TZ)
    assert view["day"] in {before.date().isoformat(), datetime.now(ZoneInfo(TZ)).date().isoformat()}
    assert before < datetime.fromisoformat(view["next_run"]) < before + timedelta(days=4)


async def test_the_owner_decides_about_a_held_briefing(db_sessionmaker: Sessions) -> None:
    """Spec 009, checks 1 to 4."""
    run_id = await RunStore(db_sessionmaker).create_run(DAY, "v")
    await SqlBriefingStore(db_sessionmaker).save(
        run_id, briefing(), inputs(), "needs_review", ["wrong_label:item:0"]
    )
    path = f"/api/briefing/{run_id}/review"
    with browser(web_app(db_sessionmaker)) as client:

        def shown() -> dict[str, object]:
            view = client.get("/api/briefing", params={"day": DAY.isoformat()}).json()
            return dict(view["briefing"])

        assert shown()["concerns"] == [{"category": "wrong_label", "entry": "item:0"}]
        assert client.post(path, json={"decision": "maybe"}).status_code == 422
        for _ in range(2):
            assert client.post(path, json={"decision": "publish"}).status_code == 204
        refused = client.post(path, json={"decision": "discard"})
        assert (refused.status_code, refused.json()) == (409, {"error": "already_decided"})
        assert shown()["status"] == "published"
        unknown = f"/api/briefing/{uuid.uuid4()}/review"
        assert client.post(unknown, json={"decision": "publish"}).status_code == 404


async def test_the_owner_says_whether_an_item_was_useful(db_sessionmaker: Sessions) -> None:
    """Spec 014, checks 1 and 2."""
    store, runs = SqlBriefingStore(db_sessionmaker), RunStore(db_sessionmaker)
    run_id = await runs.create_run(DAY, "v")
    await store.save(run_id, briefing(), inputs())
    url = f"/api/briefing/{run_id}/items/0/feedback"
    with browser(web_app(db_sessionmaker)) as client:
        for answer in (True, False, None, True):
            assert client.put(url, json={"useful": answer}).status_code == 204
            view = client.get("/api/briefing", params={"day": DAY.isoformat()}).json()
            assert [item["useful"] for item in view["briefing"]["items"]] == [answer, None]
        assert await store.usefulness(DAY) == {"observed": (1, 0, 0), "suggested": (0, 0, 1)}
        assert await store.usefulness(DAY + timedelta(days=1)) == {}
        assert client.put(url, json={}).status_code == 422
        none_there = [url.replace("/0/", f"/{n}/") for n in (7, -1, 2**31, -(2**63))]
        for wrong in (*none_there, url.replace(str(run_id), str(uuid.uuid4()))):
            assert client.put(wrong, json={"useful": True}).status_code == 404
        later = await runs.create_run(DAY, "v")
        await store.save(later, briefing(), inputs(), "needs_review")
        for run in (run_id, later):
            held = f"/api/briefing/{run}/items/0/feedback"
            assert client.put(held, json={"useful": True}).status_code == 404
