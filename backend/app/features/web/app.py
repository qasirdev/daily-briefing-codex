"""Builds the web server: sign-in, the JSON API and the dashboard's files (spec 006)."""

import hashlib
import hmac
import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.exceptions import HTTPException
from starlette.middleware.sessions import SessionMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from backend.app.features.approvals.routes import router as approvals_router
from backend.app.features.briefing.routes import router as briefing_router
from backend.app.features.config.settings import Settings
from backend.app.features.db.session import DB_CONNECTION_ERRORS
from backend.app.features.preferences.routes import router as preferences_router
from backend.app.features.runs.routes import router as runs_router
from backend.app.features.tasks.routes import router as tasks_router
from backend.app.features.web import auth
from backend.app.features.web.pages import content_policy, mount_dashboard

SERVE_SECRETS = ("database_url", "app_access_token", "session_secret")
DASHBOARD = Path(__file__).resolve().parents[4] / "frontend" / "out"
SESSION_COOKIE = "daily_briefing"
SESSION_SECONDS = 7 * 24 * 60 * 60
MIN_TOKEN, MIN_SECRET = 16, 32

logger = logging.getLogger(__name__)


class _Outermost:
    """Adds the protective headers to every response, and turns a crash into a plain 500.

    Only the exception's class is logged: left alone, the server would log its text too.
    """

    def __init__(self, app: ASGIApp, *, policy: str) -> None:
        self.app = app
        self.headers = [
            (b"content-security-policy", policy.encode()),
            (b"x-content-type-options", b"nosniff"),
            (b"referrer-policy", b"no-referrer"),
        ]

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        started = False

        async def with_headers(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                headers = [*message["headers"], *self.headers]
                if scope["path"].startswith("/api/"):
                    headers.append((b"cache-control", b"no-store"))
                message = {**message, "headers": headers}
            await send(message)

        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        try:
            await self.app(scope, receive, with_headers)
        except Exception as exc:
            logger.error("request failed: %s", type(exc).__name__)
            if not started:
                await _error(500, "server_error")(scope, receive, with_headers)


def _secret(value: SecretStr | None, name: str, length: int) -> SecretStr:
    if value is None or len(value.get_secret_value()) < length:
        raise RuntimeError(f"{name} needs {length} characters or more")
    return value


def _signing_key(secret: SecretStr, token: SecretStr) -> str:
    """Depends on both, so that changing either one ends every session."""
    return hmac.new(
        secret.get_secret_value().encode(), token.get_secret_value().encode(), hashlib.sha256
    ).hexdigest()


def _error(status: int, code: str, **more: object) -> JSONResponse:
    return JSONResponse({"error": code, **more}, status_code=status)


async def _http_error(_: Request, exc: Exception) -> Response:
    assert isinstance(exc, HTTPException)  # noqa: S101 - registered for this type only
    codes = {404: "not_found", 405: "method_not_allowed"}
    return _error(exc.status_code, codes.get(exc.status_code, str(exc.detail)))


async def _bad_input(_: Request, exc: Exception) -> Response:
    """Names the fields only: the default reply would repeat what was typed."""
    assert isinstance(exc, RequestValidationError)  # noqa: S101 - registered for this type only
    fields = {str(error["loc"][1]) for error in exc.errors() if len(error["loc"]) > 1}
    return _error(422, "bad_input", fields=sorted(fields))


async def _database_down(_: Request, exc: Exception) -> Response:
    logger.warning("database unavailable: %s", type(exc).__name__)
    return _error(503, "database_unavailable")


def create_app(
    settings: Settings,
    sessions: async_sessionmaker[AsyncSession],
    dashboard: Path = DASHBOARD,
) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.state.access_token = _secret(settings.app_access_token, "APP_ACCESS_TOKEN", MIN_TOKEN)
    secret = _secret(settings.session_secret, "SESSION_SECRET", MIN_SECRET)
    app.state.signed_out = set[str]()
    app.state.sessions = sessions
    app.state.settings = settings
    app.state.dev_origins = frozenset(settings.dev_origins)

    app.add_middleware(
        SessionMiddleware,
        secret_key=_signing_key(secret, app.state.access_token),
        session_cookie=SESSION_COOKIE,
        max_age=SESSION_SECONDS,
        same_site="strict",
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)
    app.add_middleware(_Outermost, policy=content_policy(dashboard))

    app.add_exception_handler(HTTPException, _http_error)
    app.add_exception_handler(RequestValidationError, _bad_input)
    for error in DB_CONNECTION_ERRORS:
        app.add_exception_handler(error, _database_down)

    app.include_router(auth.router)
    for router in (
        approvals_router,
        briefing_router,
        preferences_router,
        runs_router,
        tasks_router,
    ):
        app.include_router(router, dependencies=auth.signed_in)
    mount_dashboard(app, dashboard)
    return app
