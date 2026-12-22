"""Shared fixtures. Tests marked `db` need TEST_DATABASE_URL, a Postgres they may write to."""

import os
import subprocess
import sys
from collections.abc import AsyncIterator, Iterator

import psycopg
import pytest
from psycopg import sql
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.app.features.config.settings import Settings
from backend.app.features.db.models import Base
from backend.app.features.db.session import libpq_url, make_engine, make_sessionmaker


@pytest.fixture(autouse=True)
def _no_settings_from_this_machine(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)


@pytest.fixture(scope="session")
def db_url(worker_id: str) -> Iterator[str]:
    """A migrated database of this test process's own, so that processes can run side by side."""
    base = os.environ.get("TEST_DATABASE_URL")
    if not base:
        pytest.skip("TEST_DATABASE_URL not set")
    name = f"test_{worker_id}_{os.getpid()}"
    url = make_url(base).set(database=name).render_as_string(hide_password=False)
    with psycopg.connect(libpq_url(base), autocommit=True, connect_timeout=5) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        os.environ["TEST_DATABASE_URL"] = url
        try:
            subprocess.run(  # noqa: S603 - fixed argv, no shell
                [sys.executable, "-m", "alembic", "upgrade", "head"], check=True, timeout=60
            )
            yield url
        finally:
            os.environ["TEST_DATABASE_URL"] = base
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture
async def db_sessionmaker(db_url: str) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = make_engine(db_url)
    try:
        yield make_sessionmaker(engine)
    finally:
        names = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
        async with engine.begin() as conn:
            await conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
        await engine.dispose()
