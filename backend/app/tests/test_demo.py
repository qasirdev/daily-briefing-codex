"""The demo's days, made by the real graph (spec 015, checks 1 to 3)."""

from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.app import demo
from backend.app.features.briefing.store import SqlBriefingStore
from backend.app.features.db.session import make_engine, make_sessionmaker
from backend.app.features.runs.repo import RunStore
from backend.app.features.tasks.repo import list_tasks

Sessions = async_sessionmaker[AsyncSession]


@pytest.mark.db
async def test_the_three_days(db_sessionmaker: Sessions) -> None:
    now = datetime(2026, 12, 14, 10, tzinfo=ZoneInfo(demo.TZ))
    await demo.fill(db_sessionmaker, now)
    store, runs = SqlBriefingStore(db_sessionmaker), RunStore(db_sessionmaker)

    today = await store.for_date(now.date())
    assert today is not None and today.status == "published"
    assert today.items and today.blocks
    assert {p.kind for p in today.proposals} == {
        "create_task",
        "change_task",
        "finish_task",
        "remember",
    }
    assert {p.status for p in today.proposals} == {"proposed"}
    record = await runs.latest_for(now.date())
    assert record is not None and (record.verdict, record.cost_usd) == ("allow", Decimal(0))
    run = await runs.get_run(record.id)
    assert run is not None and [s.name for s in run.steps].count("plan") == 2

    yesterday = await store.for_date(now.date() - timedelta(days=1))
    assert yesterday is not None and yesterday.status == "needs_review"
    assert [concern.category for concern in yesterday.concerns] == ["unsure"]

    before = await runs.latest_for(now.date() - timedelta(days=2))
    assert before is not None and before.error_code == "validation_failed"


def test_settings_come_from_the_demo_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    real = "postgresql+psycopg://me:mine@db.example/briefing"
    for name in ("DATABASE_URL", "OPENROUTER_API_KEY", "SESSION_SECRET", "APP_ACCESS_TOKEN"):
        monkeypatch.setenv(name, real)
    monkeypatch.setenv("CALENDAR_SOURCE", "google")
    settings = demo.demo_settings()
    assert make_url(settings.database_url).database == demo.DATABASE
    assert make_url(settings.database_url).host == "localhost"
    assert (settings.openrouter_api_key, settings.calendar_source) == (None, "fixture")
    assert settings.app_access_token is not None and settings.session_secret is not None
    assert settings.app_access_token.get_secret_value() == demo.ACCESS_TOKEN
    assert real not in settings.session_secret.get_secret_value()


@pytest.mark.parametrize("server", ["db.example/briefing", "a@b", "x?dbname=briefing", "x:y", ""])
def test_only_a_server_address_is_accepted(monkeypatch: pytest.MonkeyPatch, server: str) -> None:
    monkeypatch.setenv("DEMO_DB_SERVER", server)
    with pytest.raises(SystemExit, match="DEMO_DB_SERVER"):
        demo.demo_settings()


@pytest.mark.db
async def test_every_start_is_fresh(db_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    base = make_url(db_url)
    monkeypatch.setenv("DEMO_DB_SERVER", f"{base.host}:{base.port or 5432}")
    monkeypatch.setattr(demo, "DATABASE", f"{base.database}_demo")  # tests run side by side
    settings = demo.demo_settings()
    for _ in range(2):
        await demo.prepare(settings)
        engine = make_engine(settings.database_url)
        async with make_sessionmaker(engine)() as session:
            assert len(await list_tasks(session)) == 4
        await engine.dispose()
    await demo.drop(settings)
