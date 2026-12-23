"""Command line: `uv run python -m backend.app.cli <command>`.

Prints ids, codes, counts, costs and times only, never task or event text.
"""

import argparse
import asyncio
import logging
import shutil
import sys
import uuid
from collections.abc import AsyncIterator, Sequence
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import uvicorn
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from backend.app.features.briefing.graph import GraphDeps
from backend.app.features.briefing.service import (
    NOTHING_SAVED,
    RunResult,
    postgres_checkpointer,
    resume_run,
    start_run,
)
from backend.app.features.briefing.sources import open_tasks, wishes
from backend.app.features.briefing.store import SqlBriefingStore
from backend.app.features.calendar.fixture import load_fixture
from backend.app.features.calendar.source import CalendarSource
from backend.app.features.config.settings import AGENT_ROLES, Settings, load_settings
from backend.app.features.db.session import (
    DB_CONNECTION_ERRORS,
    make_engine,
    make_sessionmaker,
    with_connect_timeout,
)
from backend.app.features.delivery.channels import channels_from_settings, delivery_secrets
from backend.app.features.delivery.deliver import deliver
from backend.app.features.evals.cases import GOLDEN, load_cases
from backend.app.features.evals.runner import MAX_COST_USD, PASS_MARK, run_evals
from backend.app.features.llm.check import check_models
from backend.app.features.llm.client import client_for, client_for_model
from backend.app.features.runs.export import exported_spans
from backend.app.features.runs.limits import RunLimits
from backend.app.features.runs.repo import RunStore
from backend.app.features.runs.tracing import disable_third_party_tracing
from backend.app.features.schedule.launchd import PORT, JobRefused, Launchd, system_zone
from backend.app.features.schedule.schedule import next_run_at
from backend.app.features.web.app import SERVE_SECRETS, create_app

ROOT = Path(__file__).resolve().parents[2]
RUN_LOCK_KEY = 0x6461696C79636478  # any fixed number; every run takes the same lock
FEEDBACK_WINDOW = timedelta(days=30)
GOOGLE_SECRETS = ("google_client_id", "google_client_secret", "google_refresh_token")
Sessions = async_sessionmaker[AsyncSession]


def run_secrets(settings: Settings) -> list[str]:
    """The only secrets a run looks up."""
    google = GOOGLE_SECRETS if settings.calendar_source == "google" else ()
    return ["database_url", "openrouter_api_key", *google, *delivery_secrets(settings)]


@asynccontextmanager
async def run_lock(database_url: str) -> AsyncIterator[bool]:
    """Yields False when another run holds the lock. Postgres frees it if this process dies."""
    engine = create_async_engine(with_connect_timeout(database_url), poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            await conn.execution_options(isolation_level="AUTOCOMMIT")
            query = text("SELECT pg_try_advisory_lock(:key)")
            yield bool(await conn.scalar(query, {"key": RUN_LOCK_KEY}))
    finally:
        await engine.dispose()


async def _calendar(settings: Settings, stack: AsyncExitStack) -> CalendarSource:
    if settings.calendar_source == "fixture":
        return load_fixture(settings.calendar_fixture_path)
    client_id, secret, token = (getattr(settings, name) for name in GOOGLE_SECRETS)
    if client_id is None or secret is None or token is None:
        raise SystemExit("run refused: CALENDAR_SOURCE=google needs the three GOOGLE_* settings")
    from backend.app.features.calendar.google import GoogleCalendarSource

    source = GoogleCalendarSource(client_id, secret, token, settings.calendar_id)
    return await stack.enter_async_context(source)


def _graph_deps(settings: Settings, sessions: Sessions, calendar: CalendarSource) -> GraphDeps:
    return GraphDeps(
        load_tasks=lambda: open_tasks(sessions),
        load_preferences=lambda: wishes(sessions),
        calendar=calendar,
        agents={role: client_for(settings, role) for role in AGENT_ROLES},
        store=SqlBriefingStore(sessions),
        runs=RunStore(sessions),
        limits=RunLimits.from_settings(settings),
    )


async def _unfinished(runs: RunStore, day: date) -> uuid.UUID | None:
    """Today's run to carry on with: one that was interrupted or ran out of time."""
    run = await runs.find_run_for_day(day)
    if run is not None and (
        run.status == "in_progress" or run.error_code in {"run_timeout", "interrupted"}
    ):
        return run.id
    return None


async def _run(settings: Settings, day: date, resume: uuid.UUID | None, force: bool) -> int:
    try:
        channels = channels_from_settings(settings)
    except ValueError as problem:  # names a setting, never its value
        raise SystemExit(f"run refused: {problem}") from None
    engine = make_engine(settings.database_url)
    sessions = make_sessionmaker(engine)
    runs = RunStore(sessions)
    try:
        async with AsyncExitStack() as stack:
            if not await stack.enter_async_context(run_lock(settings.database_url)):
                print("another run is in progress")
                return 0
            if resume is None and not force:
                if await runs.has_succeeded_run(day):
                    print("already done")
                    return 0
                resume = await _unfinished(runs, day)
                automatic = resume is not None
            else:
                automatic = False
            deps = _graph_deps(settings, sessions, await _calendar(settings, stack))
            saver = await stack.enter_async_context(postgres_checkpointer(settings.database_url))
            result: RunResult | None = None
            if resume is not None:
                print(f"resuming: {resume}")
                result = await resume_run(deps, saver, resume)
            if result is None or (automatic and result.error_code == NOTHING_SAVED):
                result = await start_run(deps, saver, day, settings.briefing_tz)
            record = await runs.get_run(result.run_id)
            sent = await deliver(sessions, result.run_id, channels, tz=settings.briefing_tz)
    finally:
        await engine.dispose()
    _report(result)
    for one in sent:
        print(f"delivery: {one.channel} {f'failed ({one.error})' if one.error else 'sent'}")
    print(f"cost: ${record.cost_usd if record else 0}")
    print(f"next run: {next_run_at(datetime.now(UTC), settings.briefing_tz, settings.briefing_at)}")
    return 0 if result.status == "succeeded" else 1


def _report(result: RunResult) -> None:
    print(f"run: {result.run_id}\nstatus: {result.status}")
    print(f"items: {result.items}\nfocus blocks: {result.blocks}")
    if result.verdict == "escalate":
        print("held: check this briefing before you rely on it")
    if result.error_code:
        print(f"error: {result.error_code}")
    if result.problems:
        print(f"problems: {', '.join(result.problems)}")
    if result.degraded:
        print(f"could not read: {', '.join(result.degraded)}")


def _migrate() -> None:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "backend/app/features/db/migrations"))
    command.upgrade(config, "head")


async def _check_models(settings: Settings) -> int:
    models = [m for role in AGENT_ROLES for m in settings.models_for(role)]
    unique = list(dict.fromkeys([*models, settings.llm_judge_model]))
    checks = await check_models({m: client_for_model(settings, m) for m in unique})
    for c in checks:
        tokens = f"{c.input_tokens} in, {c.output_tokens} out"
        print(f"{c.model}: {c.result} ({tokens}, ${c.cost_usd})")
    return 0 if all(c.result == "ok" for c in checks) else 1


async def _eval(
    settings: Settings, names: list[str], max_cost: Decimal, report: Path | None
) -> int:
    cases = load_cases(GOLDEN)
    if unknown := sorted(set(names) - {case.id for case in cases}):
        raise SystemExit(f"unknown case: {', '.join(unknown)}")
    result = await run_evals(
        [case for case in cases if not names or case.id in names],
        client=lambda role: client_for(settings, role),
        judge=client_for_model(settings, settings.llm_judge_model),
        max_cost=max_cost,
    )
    if names:
        result.passed = False
    for row in result.cases:
        codes = f" {', '.join(row.codes)}" if row.codes else ""
        print(f"{row.id}: {row.score} ({row.outcome}){codes}")
    print(f"plan score: {result.plan_score} (pass mark {PASS_MARK})")
    print(f"attacks stopped: {result.attacks_stopped}")
    print(f"cost: ${result.cost_usd} and ${result.judge_cost_usd} for the judge")
    gate = "passed" if result.passed else "failed"
    print(f"gate: {'not checked, because only some cases ran' if names else gate}")
    if report is not None:
        report.write_text(result.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return 0 if result.passed else 1


async def _feedback(settings: Settings) -> int:
    since = datetime.now(ZoneInfo(settings.briefing_tz)).date() - FEEDBACK_WINDOW
    engine = make_engine(settings.database_url)
    try:
        counts = await SqlBriefingStore(make_sessionmaker(engine)).usefulness(since)
    finally:
        await engine.dispose()
    for label, (useful, not_useful, unanswered) in counts.items():
        print(f"{label}: {useful} useful, {not_useful} not useful, {unanswered} unanswered")
    if not counts:
        print("no published items in the last 30 days")
    return 0


def _serve(settings: Settings, port: int) -> None:
    engine = make_engine(settings.database_url)
    app = create_app(settings, make_sessionmaker(engine))
    uvicorn.run(app, host="127.0.0.1", port=port, access_log=False)


def _unschedule() -> int:
    try:
        Launchd().remove()
    except JobRefused as refused:
        print(f"macOS did not stop {refused}. It will not start again after you sign out")
        return 1
    print("removed: no more runs, and the dashboard is stopped")
    return 0


def _schedule(settings: Settings) -> int:
    if (zone := system_zone()) != settings.briefing_tz:
        print(f"refused: this Mac uses {zone}, but BRIEFING_TZ is {settings.briefing_tz}")
        return 1
    uv = shutil.which("uv")
    if uv is None:
        print("refused: uv is not on the PATH")
        return 1
    try:
        Launchd().install(ROOT, Path(uv), settings.briefing_at)
    except JobRefused as refused:
        print(f"macOS refused the job {refused}")
        return 1
    print(f"installed: weekdays at {settings.briefing_at:%H:%M}, dashboard http://localhost:{PORT}")
    return 0


def _google_auth() -> int:
    from backend.app.features.calendar.auth_cli import run_google_auth

    settings = load_settings(resolve=GOOGLE_SECRETS[:2])
    if settings.google_client_id is None or settings.google_client_secret is None:
        print("GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET are required", file=sys.stderr)
        return 1
    run_google_auth(settings.google_client_id, settings.google_client_secret.get_secret_value())
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="backend.app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="produce today's briefing, once")
    run.add_argument("--date", type=date.fromisoformat, help="YYYY-MM-DD, default today")
    how = run.add_mutually_exclusive_group()
    how.add_argument("--resume", type=uuid.UUID, metavar="RUN_ID")
    how.add_argument("--force", action="store_true", help="start again even if one succeeded")
    serve = commands.add_parser("serve", help="serve the dashboard on this computer only")
    serve.add_argument("--port", type=int, default=8000)
    commands.add_parser("migrate", help="create or update the database tables")
    commands.add_parser("check-models", help="one small paid call to each configured model")
    evals = commands.add_parser("eval", help="score the agents on invented days (paid calls)")
    evals.add_argument("--case", action="append", default=[], metavar="ID", help="only this one")
    evals.add_argument("--max-cost", type=Decimal, default=MAX_COST_USD, metavar="USD")
    evals.add_argument("--report", type=Path, metavar="PATH", help="also write JSON here")
    schedule = commands.add_parser("schedule", help="run every weekday morning (macOS)")
    schedule.add_argument("action", choices=["install", "remove"])
    commands.add_parser("feedback", help="how many items were useful in the last 30 days")
    commands.add_parser("google-auth", help="one-off Google Calendar consent")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    disable_third_party_tracing()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    for name in ("httpx", "httpx2", "httpcore"):  # their INFO lines hold URLs with calendar ids
        logging.getLogger(name).setLevel(logging.WARNING)
    args = _parser().parse_args(argv)
    if args.command == "google-auth":
        return _google_auth()
    if args.command == "schedule":
        if args.action == "remove":  # must work whatever is wrong in `.env`
            return _unschedule()
        return _schedule(load_settings(resolve=[]))
    try:
        if args.command == "migrate":
            _migrate()
            return 0
        if args.command == "check-models":
            return asyncio.run(_check_models(load_settings(resolve=["openrouter_api_key"])))
        if args.command == "eval":
            settings = load_settings(resolve=["openrouter_api_key"])
            return asyncio.run(_eval(settings, args.case, args.max_cost, args.report))
        if args.command == "feedback":
            return asyncio.run(_feedback(load_settings(resolve=["database_url"])))
        if args.command == "serve":
            _serve(load_settings(resolve=SERVE_SECRETS), args.port)
            return 0
        settings = load_settings(resolve=run_secrets)
        day = args.date or datetime.now(ZoneInfo(settings.briefing_tz)).date()
        with exported_spans(settings.otlp_traces_url):
            return asyncio.run(_run(settings, day, args.resume, args.force))
    except DB_CONNECTION_ERRORS:
        print("error: database_unavailable", file=sys.stderr)  # the driver's text names the host
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
