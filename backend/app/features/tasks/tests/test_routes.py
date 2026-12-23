"""The task list over HTTP (spec 006, check 6)."""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.app.features.web.testing import browser, web_app

pytestmark = pytest.mark.db
UNKNOWN = "/api/tasks/00000000-0000-0000-0000-000000000000"
Sessions = async_sessionmaker[AsyncSession]


def test_task_life(db_sessionmaker: Sessions) -> None:
    with browser(web_app(db_sessionmaker)) as client:
        made = client.post("/api/tasks", json={"title": " Pay rent ", "due_date": "2026-12-31"})
        assert made.status_code == 201
        task = made.json()
        assert (task["title"], task["status"], task["priority"]) == ("Pay rent", "open", 2)
        path = f"/api/tasks/{task['id']}"

        edited = client.patch(path, json={"title": "Pay rent early", "priority": 1}).json()
        assert (edited["title"], edited["priority"], edited["status"]) == (
            "Pay rent early",
            1,
            "open",
        )
        done = client.patch(path, json={**edited, "id": None, "status": "done"}).json()
        assert done["status"] == "done"
        assert client.get("/api/tasks").json() == [done]
        assert client.delete(path).status_code == 204
        assert client.get("/api/tasks").json() == []


def test_bad_input_names_the_field_only(db_sessionmaker: Sessions) -> None:
    with browser(web_app(db_sessionmaker)) as client:
        reply = client.post("/api/tasks", json={"title": "PRIVATE" * 50, "priority": 9})
        assert reply.status_code == 422
        assert reply.json() == {"error": "bad_input", "fields": ["priority", "title"]}
        assert client.patch(UNKNOWN, json={"title": "x"}).status_code == 404
        assert client.delete(UNKNOWN).status_code == 404
