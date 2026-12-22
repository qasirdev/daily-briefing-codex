"""Signing in, request checks, errors and headers (spec 006, checks 1 to 3, 7 and 8)."""

import base64
import hashlib
import logging
import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.routing import iter_route_contexts
from fastapi.testclient import TestClient
from itsdangerous import TimestampSigner
from pydantic import SecretStr

from backend.app.features.db.session import make_engine, make_sessionmaker
from backend.app.features.web.app import SESSION_COOKIE, SESSION_SECONDS, create_app
from backend.app.features.web.testing import HOST, TOKEN, browser, web_app, web_settings

NOWHERE = "postgresql+psycopg://me:pw@127.0.0.1:1/private"
ID = "00000000-0000-0000-0000-000000000000"


@pytest.fixture
def app() -> FastAPI:
    return web_app(make_sessionmaker(make_engine(NOWHERE)))


def api_routes(app: FastAPI) -> Iterator[tuple[str, str]]:
    for route in iter_route_contexts(app.routes):
        assert route.path is not None
        for method in sorted((route.methods or set()) - {"HEAD"}):
            yield method, re.sub(r"\{\w+\}", ID, route.path)


def test_every_route_needs_a_session(app: FastAPI) -> None:
    routes = [r for r in api_routes(app) if r != ("POST", "/api/session")]
    assert len(routes) >= 9
    client = browser(app, signed_in=False)
    replies = {route: client.request(*route, json={}) for route in routes}
    assert {r.status_code for r in replies.values()} == {401}
    assert replies["GET", "/api/tasks"].json() == {"error": "not_signed_in"}


@pytest.mark.parametrize("origin", [None, "null", "http://evil.example", "http://localhost:9000"])
def test_every_change_needs_our_origin(app: FastAPI, origin: str | None) -> None:
    client = browser(app)
    changing = [r for r in api_routes(app) if r[0] != "GET"]
    assert len(changing) >= 5
    client.headers.pop("origin")
    headers = {} if origin is None else {"Origin": origin}
    for method, path in changing:
        reply = client.request(method, path, headers=headers, json={})
        assert (reply.status_code, reply.json()) == (403, {"error": "wrong_origin"}), path


def test_a_development_origin_must_be_listed(app: FastAPI) -> None:
    dev = "http://localhost:3010"
    listed = create_app(web_settings(dev_origins=[dev]), app.state.sessions, Path("/nonexistent"))
    for candidate, status in ((app, 403), (listed, 204)):
        client = TestClient(candidate, base_url=HOST, headers={"Origin": dev})
        assert client.post("/api/session", json={"token": TOKEN}).status_code == status


def test_unknown_host_is_refused(app: FastAPI) -> None:
    client = TestClient(app, base_url="http://evil.example")
    assert client.get("/api/session").status_code == 400


def test_sign_in_and_out(app: FastAPI) -> None:
    client = browser(app, signed_in=False)
    wrong = client.post("/api/session", json={"token": "x" * 21})
    assert (wrong.status_code, wrong.json()) == (401, {"error": "wrong_token"})
    assert client.get("/api/session").status_code == 401

    right = client.post("/api/session", json={"token": TOKEN})
    cookie = right.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert f"max-age={SESSION_SECONDS}" in cookie
    assert client.get("/api/session").status_code == 204

    assert client.delete("/api/session").status_code == 204
    assert client.get("/api/session").status_code == 401


def test_signing_out_ends_that_session_on_the_server_too(app: FastAPI) -> None:
    client, other = browser(app), browser(app)
    copied = {"Cookie": f"{SESSION_COOKIE}={client.cookies[SESSION_COOKIE]}"}
    client.delete("/api/session")
    assert browser(app, signed_in=False).get("/api/session", headers=copied).status_code == 401
    assert other.get("/api/session").status_code == 204


def test_changing_the_access_token_ends_every_session(app: FastAPI) -> None:
    cookie = {"Cookie": f"{SESSION_COOKIE}={browser(app).cookies[SESSION_COOKIE]}"}
    for token, status in ((TOKEN, 204), ("another-invented-token", 401)):
        settings = web_settings(app_access_token=SecretStr(token))
        again = create_app(settings, app.state.sessions, Path("/nonexistent"))
        client = browser(again, signed_in=False)
        assert client.get("/api/session", headers=cookie).status_code == status


def test_changed_or_expired_cookie_is_refused(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = browser(app)
    good = client.cookies[SESSION_COOKIE]
    client.cookies.clear()
    # Not the last character: some of its bits are padding, so changing it may change nothing.
    changed = good[:-5] + ("A" if good[-5] != "A" else "B") + good[-4:]
    for cookie, status in ((good, 204), (changed, 401)):
        reply = client.get("/api/session", headers={"Cookie": f"{SESSION_COOKIE}={cookie}"})
        assert reply.status_code == status
    now = TimestampSigner("any").get_timestamp()
    monkeypatch.setattr(TimestampSigner, "get_timestamp", lambda _: now + SESSION_SECONDS + 60)
    reply = client.get("/api/session", headers={"Cookie": f"{SESSION_COOKIE}={good}"})
    assert reply.status_code == 401


@pytest.mark.parametrize("name", ["app_access_token", "session_secret"])
@pytest.mark.parametrize("value", [None, SecretStr(""), SecretStr("short")])
def test_missing_or_short_secret_stops_the_server(
    app: FastAPI, name: str, value: SecretStr | None
) -> None:
    with pytest.raises(RuntimeError, match=name.upper()) as info:
        create_app(web_settings(**{name: value}), app.state.sessions)
    assert "short" not in str(info.value)


def test_database_outage_gives_a_code(app: FastAPI, caplog: pytest.LogCaptureFixture) -> None:
    client = browser(app)
    for path in ("/api/tasks", "/api/runs", "/api/briefing"):
        reply = client.get(path)
        assert (reply.status_code, reply.json()) == (503, {"error": "database_unavailable"})
    assert client.get("/api/session").status_code == 204
    assert "private" not in caplog.text


def test_crash_gives_a_code_and_logs_no_text(caplog: pytest.LogCaptureFixture) -> None:
    def broken() -> None:
        raise ValueError("PRIVATE")

    client = browser(web_app(broken))  # type: ignore[arg-type]
    with caplog.at_level(logging.DEBUG):
        reply = client.get("/api/tasks")
    assert (reply.status_code, reply.json()) == (500, {"error": "server_error"})
    assert reply.headers["x-content-type-options"] == "nosniff"
    assert "ValueError" in caplog.text and "PRIVATE" not in caplog.text


def test_unknown_address_is_a_plain_404(app: FastAPI) -> None:
    assert browser(app).get("/api/nothing").json() == {"error": "not_found"}


def test_unknown_api_address_is_json_with_a_dashboard_too(tmp_path: Path) -> None:
    for name in ("index.html", "404.html"):
        (tmp_path / name).write_text("<p>Page</p>")
    client = browser(web_app(make_sessionmaker(make_engine(NOWHERE)), tmp_path))
    assert client.get("/api/nothing").json() == {"error": "not_found"}
    assert client.get("/nothing").text == "<p>Page</p>"


def test_pages_may_run_only_their_own_scripts(tmp_path: Path) -> None:
    inline = "self.x=1"
    page = f'<script src="/a.js" async=""></script><script id="n">{inline}</script><p>Hello</p>'
    (tmp_path / "index.html").write_text(page)
    (tmp_path / "runs.html").write_text("<p>Runs</p>")
    client = browser(web_app(make_sessionmaker(make_engine(NOWHERE)), tmp_path), signed_in=False)
    reply = client.get("/")
    assert reply.text == page  # the page holds no data, so it needs no session
    policy = reply.headers["content-security-policy"]
    digest = base64.b64encode(hashlib.sha256(inline.encode()).digest()).decode()
    assert f"script-src 'self' 'sha256-{digest}';" in policy
    assert "frame-ancestors 'none'" in policy
    assert "cache-control" not in reply.headers
    assert client.get("/api/session").headers["cache-control"] == "no-store"


def test_a_token_that_is_not_valid_text_is_just_wrong(app: FastAPI) -> None:
    client = browser(app, signed_in=False)
    reply = client.post(
        "/api/session",
        content=b'{"token": "invented\\ud800token"}',
        headers={"Content-Type": "application/json"},
    )
    assert (reply.status_code, reply.json()) == (401, {"error": "wrong_token"})
