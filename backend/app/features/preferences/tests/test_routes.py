"""The owner's preferences over HTTP (spec 011, checks 1 and 2)."""

import uuid

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.app.features.preferences.repo import MAX_PREFERENCES, add_preference, texts
from backend.app.features.preferences.schemas import PreferenceIn
from backend.app.features.web.testing import browser, web_app

pytestmark = pytest.mark.db
Sessions = async_sessionmaker[AsyncSession]
URL = "/api/preferences"


def test_preferences_are_added_listed_and_deleted(db_sessionmaker: Sessions) -> None:
    with browser(web_app(db_sessionmaker)) as client:
        first = client.post(URL, json={"text": " No focus work after 16:00 "})
        assert (first.status_code, first.json()["text"]) == (201, "No focus work after 16:00")
        again = client.post(URL, json={"text": "No focus work after 16:00"})
        assert again.json() == first.json()
        client.post(URL, json={"text": "Lunch at noon"})
        listed = client.get(URL).json()
        assert [row["text"] for row in listed] == ["No focus work after 16:00", "Lunch at noon"]
        assert client.delete(f"{URL}/{listed[0]['id']}").status_code == 204
        assert client.delete(f"{URL}/{listed[0]['id']}").status_code == 404
        assert [row["text"] for row in client.get(URL).json()] == ["Lunch at noon"]
        assert client.delete(f"{URL}/{uuid.uuid4()}").status_code == 404


@pytest.mark.parametrize(
    "text", ["", "  ", "x" * 201, "one\ntwo", "one\u2028two", "a\x00b", "a\u202eb", "a\u200bb"]
)
def test_only_one_plain_line_is_accepted(db_sessionmaker: Sessions, text: str) -> None:
    with browser(web_app(db_sessionmaker)) as client:
        reply = client.post(URL, json={"text": text})
        assert (reply.status_code, reply.json()) == (
            422,
            {"error": "bad_input", "fields": ["text"]},
        )


@pytest.mark.parametrize("text", ["می\u200cخواهم", "Family \U0001f468\u200d\U0001f469 time"])
def test_joiners_that_writing_and_emoji_need_are_kept(db_sessionmaker: Sessions, text: str) -> None:
    with browser(web_app(db_sessionmaker)) as client:
        reply = client.post(URL, json={"text": text})
        assert (reply.status_code, reply.json()["text"]) == (201, text)


def test_half_a_character_is_refused(db_sessionmaker: Sessions) -> None:
    with browser(web_app(db_sessionmaker)) as client:
        headers = {"Content-Type": "application/json"}
        reply = client.post(URL, content=b'{"text": "a\\ud800"}', headers=headers)
        assert (reply.status_code, reply.json()["error"]) == (422, "bad_input")


async def test_the_list_has_a_limit(db_sessionmaker: Sessions) -> None:
    async with db_sessionmaker() as session:
        for n in range(MAX_PREFERENCES):
            assert await add_preference(session, PreferenceIn(text=f"Wish {n}"))
            await session.commit()
        assert len(await texts(session)) == MAX_PREFERENCES
    with browser(web_app(db_sessionmaker)) as client:
        full = client.post(URL, json={"text": "One more"})
        assert (full.status_code, full.json()) == (409, {"error": "preferences_full"})
        assert client.post(URL, json={"text": "Wish 3"}).status_code == 201  # already there
