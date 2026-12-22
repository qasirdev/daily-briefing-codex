"""Helpers for tests of the web server."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.app.features.config.settings import Settings
from backend.app.features.web.app import create_app

HOST = "http://localhost:8000"
ORIGIN = {"Origin": HOST}
TOKEN = "invented-access-token"  # noqa: S105 - invented


def web_settings(**changes: object) -> Settings:
    known = {"app_access_token": SecretStr(TOKEN), "session_secret": SecretStr("x" * 32)}
    return Settings.model_validate({**known, **changes})


def web_app(sessions: async_sessionmaker[AsyncSession], dashboard: Path | None = None) -> FastAPI:
    return create_app(web_settings(), sessions, dashboard or Path("/nonexistent"))


def browser(app: FastAPI, *, signed_in: bool = True) -> TestClient:
    """Sends `Origin` as a browser on our own page would."""
    client = TestClient(app, base_url=HOST, headers=ORIGIN)
    if signed_in:
        response = client.post("/api/session", json={"token": TOKEN})
        assert response.status_code == 204  # noqa: S101
    return client
