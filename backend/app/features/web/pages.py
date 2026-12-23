"""Serves the built dashboard (`frontend/out`) with a policy that allows only its own scripts."""

import base64
import hashlib
import re
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.types import Scope

_INLINE_SCRIPT = re.compile(r"<script(?![^>]*\ssrc=)[^>]*>(.*?)</script>", re.DOTALL)


def content_policy(folder: Path) -> str:
    """Next.js writes small inline scripts into each page; each is allowed by its hash."""
    hashes = {
        base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        for page in folder.rglob("*.html")
        for script in _INLINE_SCRIPT.findall(page.read_text(encoding="utf-8"))
    }
    scripts = " ".join(["'self'", *(f"'sha256-{h}'" for h in sorted(hashes))])
    return (
        f"default-src 'none'; script-src {scripts}; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; font-src 'self'; connect-src 'self'; "
        "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    )


class _Pages(StaticFiles):
    async def get_response(self, path: str, scope: Scope) -> Response:
        if scope["path"].startswith("/api/") and scope["method"] in ("GET", "HEAD"):
            raise HTTPException(404)  # a code, not the dashboard's "not found" page
        return await super().get_response(path, scope)


def mount_dashboard(app: FastAPI, folder: Path) -> None:
    if (folder / "index.html").is_file():
        app.mount("/", _Pages(directory=folder, html=True), name="dashboard")
