"""Signing in, and the checks every route depends on (standing rule 1)."""

import hmac
import secrets
from collections.abc import AsyncIterator
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

SESSION_ID = "id"


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.sessions() as session:
        yield session


def require_user(request: Request) -> None:
    session_id = request.session.get(SESSION_ID)
    if not session_id or session_id in request.app.state.signed_out:
        raise HTTPException(401, "not_signed_in")


def same_origin(request: Request) -> None:
    """The page that sent this must be one of ours. Browsers always name it in `Origin`."""
    origin = request.headers.get("origin", "")
    if origin in request.app.state.dev_origins:
        return
    try:
        sender = urlsplit(origin)
    except ValueError:
        sender = urlsplit("")
    # The host itself was checked against the allowed names before this point.
    host = request.headers.get("host", "").lower()
    if sender.scheme not in ("http", "https") or not host or sender.netloc.lower() != host:
        raise HTTPException(403, "wrong_origin")


class SignIn(BaseModel):
    token: SecretStr = Field(max_length=500)


signed_in = [Depends(require_user)]
changes = [Depends(same_origin)]
router = APIRouter(prefix="/api/session")


@router.post("", status_code=204, dependencies=changes)
async def sign_in(body: SignIn, request: Request) -> Response:
    expected: SecretStr = request.app.state.access_token
    given = body.token.get_secret_value()
    if not hmac.compare_digest(
        given.encode(errors="surrogatepass"), expected.get_secret_value().encode()
    ):
        raise HTTPException(401, "wrong_token")
    request.session[SESSION_ID] = secrets.token_urlsafe(16)
    return Response(status_code=204)


@router.get("", status_code=204, dependencies=signed_in)
async def check() -> Response:
    return Response(status_code=204)


@router.delete("", status_code=204, dependencies=[*changes, *signed_in])
async def sign_out(request: Request) -> Response:
    # A copy of the cookie must stop working too.
    request.app.state.signed_out.add(request.session[SESSION_ID])
    request.session.clear()
    return Response(status_code=204)
