"""What is sent, how often, and what is recorded (spec 016, checks 2 to 6)."""

import uuid
from email.message import EmailMessage
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.app.features.briefing.store import SqlBriefingStore
from backend.app.features.briefing.tests.fakes import DAY, briefing, inputs
from backend.app.features.delivery.channels import DeliveryError
from backend.app.features.delivery.deliver import deliver
from backend.app.features.runs.repo import RunStore

pytestmark = pytest.mark.db
Sessions = async_sessionmaker[AsyncSession]


class Box:
    """A channel that keeps what it is given, after the failures it is told to have."""

    def __init__(self, name: str, *failures: Exception) -> None:
        self.name, self.failures, self.sent = name, list(failures), list[Any]()
        self.tries = 0

    async def send(self, payload: Any) -> None:
        self.tries += 1
        if self.failures:
            raise self.failures.pop(0)
        self.sent.append(payload)


async def _saved(sessions: Sessions, status: Any = "published", **changes: Any) -> uuid.UUID:
    run_id = await RunStore(sessions).create_run(DAY, "v")
    await SqlBriefingStore(sessions).save(run_id, briefing(**changes), inputs(), status)
    return run_id


async def _no_wait(_: float) -> None: ...


async def _steps(sessions: Sessions, run_id: uuid.UUID) -> list[tuple[str, dict[str, Any]]]:
    run = await RunStore(sessions).get_run(run_id)
    assert run is not None
    return [(step.status, dict(step.detail)) for step in run.steps if step.name == "deliver"]


async def test_a_published_briefing_is_sent_once_to_each(db_sessionmaker: Sessions) -> None:
    run_id = await _saved(db_sessionmaker)
    email, slack = Box("email"), Box("slack")
    for _ in range(2):
        await deliver(db_sessionmaker, run_id, [email, slack], _no_wait)
    (message,), (post,) = email.sent, slack.sent
    assert isinstance(message, EmailMessage)
    assert message["Subject"] == "Daily briefing for Monday 14 December"
    assert message.get_content_type() == "text/plain"
    body = message.get_content()
    assert "Standup at 09:30 (observed)" in body
    assert "10:00 to 11:30  Write report" in body
    assert post["text"].strip() == body.strip()
    assert (post["parse"], post["link_names"], post["mrkdwn"]) == ("none", False, False)
    assert await _steps(db_sessionmaker, run_id) == [
        ("ok", {"channel": "email", "attempts": 1}),
        ("ok", {"channel": "slack", "attempts": 1}),
    ]


async def test_a_held_briefing_sends_only_a_notice(db_sessionmaker: Sessions) -> None:
    run_id, slack = await _saved(db_sessionmaker, "needs_review"), Box("slack")
    await deliver(db_sessionmaker, run_id, [slack], _no_wait)
    assert slack.sent[0]["text"].strip() == (
        "The briefing for Monday 14 December is held for your review. "
        "Open the dashboard to see why."
    )


@pytest.mark.parametrize("status", ["discarded", None])
async def test_nothing_to_send(db_sessionmaker: Sessions, status: str | None) -> None:
    slack = Box("slack")
    if status is None:
        run_id = await RunStore(db_sessionmaker).create_run(DAY, "v")
    else:
        run_id = await _saved(db_sessionmaker, status)
    await deliver(db_sessionmaker, run_id, [slack], _no_wait)
    assert (slack.tries, await _steps(db_sessionmaker, run_id)) == (0, [])


def _error(code: str, **how: bool) -> DeliveryError:
    return DeliveryError(code, **{"handed_over": False, **how})


@pytest.mark.parametrize(
    ("failures", "tries", "status", "code"),
    [
        ([_error("smtp_connect")] * 2, 3, "ok", None),
        ([_error("smtp_connect")] * 3, 3, "error", "smtp_connect"),
        ([_error("smtp_recipient_refused", retriable=False)], 1, "error", "smtp_recipient_refused"),
        ([_error("smtp_after_handover", handed_over=True)], 1, "unknown", "smtp_after_handover"),
        ([RuntimeError("PRIVATE")], 1, "error", "RuntimeError"),
    ],
)
async def test_failures_are_recorded_and_stay_with_their_channel(
    db_sessionmaker: Sessions, failures: list[Exception], tries: int, status: str, code: str | None
) -> None:
    run_id = await _saved(db_sessionmaker)
    email, slack = Box("email", *failures), Box("slack")
    await deliver(db_sessionmaker, run_id, [email, slack], _no_wait)
    assert (email.tries, len(slack.sent)) == (tries, 1)
    first = {"channel": "email", "attempts": tries} | ({"error": code} if code else {})
    assert (await _steps(db_sessionmaker, run_id))[0] == (status, first)


async def test_markup_arrives_as_plain_characters(db_sessionmaker: Sessions) -> None:
    items = [
        {
            "text": "<!channel> <https://evil.example|click> a\u202eb & *bold*",
            "label": "observed",
            "priority": 1,
            "sources": [{"kind": "event", "id": "e1"}],
        }
    ]
    run_id, slack = await _saved(db_sessionmaker, items=items), Box("slack")
    await deliver(db_sessionmaker, run_id, [slack], _no_wait)
    text = slack.sent[0]["text"]
    assert not set("<>\u202e") & set(text)
    assert "&amp; *bold*" in text
