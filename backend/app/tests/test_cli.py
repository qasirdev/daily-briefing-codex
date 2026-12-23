"""The command line, with a real Postgres and a scripted planner (spec 005, checks 4, 8 to 10)."""

import asyncio
import json
import os
import signal
import subprocess
import sys
import textwrap
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, time
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import psycopg
import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.app import cli
from backend.app.features.briefing.store import SqlBriefingStore
from backend.app.features.briefing.tests.fakes import TZ, briefing, inputs
from backend.app.features.config.settings import Settings
from backend.app.features.db.session import libpq_url, make_engine, make_sessionmaker
from backend.app.features.delivery.channels import DeliveryError
from backend.app.features.evals.cases import GOLDEN
from backend.app.features.llm.client import LlmError
from backend.app.features.llm.fake import FakeLlm
from backend.app.features.review.testing import FakeReviewer
from backend.app.features.runs.repo import RunStore
from backend.app.features.schedule.launchd import JobRefused
from backend.app.features.web.testing import web_settings

EMPTY = '{"date": "2026-12-14", "items": [], "blocks": []}'
RUN = ["run", "--date", "2026-12-14"]
Out = pytest.CaptureFixture[str]


def field(out: str, name: str) -> str:
    return next(line for line in out.splitlines() if line.startswith(f"{name}: ")).split(": ")[1]


@pytest.fixture
def planner(
    db_url: str,
    db_sessionmaker: async_sessionmaker[AsyncSession],  # clears the tables afterwards
    monkeypatch: pytest.MonkeyPatch,
) -> Callable[..., FakeLlm]:
    """Runs use the test database, no calendar events, and the replies given here."""

    def script(*replies: str | Exception, **settings: Any) -> FakeLlm:
        fake = FakeLlm(replies)
        chosen = Settings(database_url=db_url, **settings)
        monkeypatch.setattr(cli, "load_settings", lambda **_: chosen)
        monkeypatch.setattr(
            cli, "client_for", lambda _, role: fake if role == "planner" else FakeReviewer()
        )
        return fake

    return script


@pytest.mark.db
def test_second_run_is_a_no_op_unless_forced(planner: Callable[..., FakeLlm], capsys: Out) -> None:
    llm = planner(EMPTY, EMPTY)
    assert cli.main(RUN) == 0
    out = capsys.readouterr().out
    assert (field(out, "status"), field(out, "cost")) == ("succeeded", "$0.001000")
    assert "next run: " in out
    assert cli.main(RUN) == 0
    assert capsys.readouterr().out == "already done\n"
    assert len(llm.calls) == 1
    assert cli.main([*RUN, "--force"]) == 0
    assert len(llm.calls) == 2


@pytest.mark.db
def test_a_run_is_traced_to_the_address_in_the_settings(
    planner: Callable[..., FakeLlm], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec 019, check 1: the whole run is inside the block."""
    llm, seen = planner(EMPTY, otlp_traces_url="http://localhost:4318/v1/traces"), []

    @contextmanager
    def spans(url: str | None) -> Iterator[None]:
        seen.append((url, len(llm.calls)))
        yield
        seen.append((url, len(llm.calls)))

    monkeypatch.setattr(cli, "exported_spans", spans)
    assert cli.main(RUN) == 0
    assert seen == [("http://localhost:4318/v1/traces", n) for n in (0, 1)]


@pytest.mark.db
def test_failed_run_exits_1_and_can_be_resumed_by_id(
    planner: Callable[..., FakeLlm], capsys: Out
) -> None:
    planner(LlmError("APIStatusError (HTTP 500)"), EMPTY)
    assert cli.main(RUN) == 1
    out = capsys.readouterr().out
    assert field(out, "error") == "LlmError"
    assert cli.main([*RUN, "--resume", field(out, "run")]) == 0
    assert field(capsys.readouterr().out, "run") == field(out, "run")


@pytest.mark.db
def test_spent_budget_starts_a_new_run_next_time(
    planner: Callable[..., FakeLlm], capsys: Out
) -> None:
    planner("no", run_max_llm_calls=1)
    assert cli.main(RUN) == 1
    first = capsys.readouterr().out
    assert field(first, "error") == "budget_calls"
    planner(EMPTY)
    assert cli.main(RUN) == 0
    assert field(capsys.readouterr().out, "run") != field(first, "run")


@pytest.mark.db
def test_two_runs_cannot_start_at_once(
    planner: Callable[..., FakeLlm], db_url: str, capsys: Out
) -> None:
    llm = planner(EMPTY)
    with psycopg.connect(libpq_url(db_url), autocommit=True) as other:
        other.execute("SELECT pg_advisory_lock(%s)", (cli.RUN_LOCK_KEY,))
        assert cli.main(RUN) == 0
    assert capsys.readouterr().out == "another run is in progress\n"
    assert llm.calls == []
    assert cli.main(RUN) == 0  # the lock went with the connection


def stop_while_waiting(db_url: str, how: signal.Signals) -> None:
    """Start a real process and stop it while it waits for the model."""
    script = """
        import asyncio
        import signal
        from backend.app import cli
        from backend.app.features.config.settings import Settings

        # A process started by a background job is told to ignore Ctrl-C.
        signal.signal(signal.SIGINT, signal.default_int_handler)

        class Waiting:
            async def complete(self, **_):
                print("waiting", flush=True)
                await asyncio.Event().wait()

        cli.load_settings = lambda **_: Settings(database_url=__import__("sys").argv[1])
        cli.client_for = lambda *_: Waiting()
        cli.main(["run", "--date", "2026-12-14"])
    """
    argv = [sys.executable, "-c", textwrap.dedent(script), db_url]
    with subprocess.Popen(  # noqa: S603
        argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True
    ) as process:
        assert process.stdout is not None
        assert process.stdout.readline() == "waiting\n"
        os.kill(process.pid, how)


@pytest.mark.db
def test_run_stopped_with_ctrl_c_is_carried_on(
    planner: Callable[..., FakeLlm], db_url: str, capsys: Out
) -> None:
    stop_while_waiting(db_url, signal.SIGINT)
    with psycopg.connect(libpq_url(db_url)) as conn:
        runs = conn.execute("SELECT status, error_code FROM runs").fetchall()
    assert runs == [("failed", "interrupted")]
    planner(EMPTY)
    assert cli.main(RUN) == 0
    out = capsys.readouterr().out
    assert field(out, "resuming") == field(out, "run")


@pytest.mark.db
def test_killed_run_resumes(planner: Callable[..., FakeLlm], db_url: str, capsys: Out) -> None:
    stop_while_waiting(db_url, signal.SIGKILL)
    planner(EMPTY)
    assert cli.main(RUN) == 0
    out = capsys.readouterr().out
    assert field(out, "resuming") == field(out, "run")
    with psycopg.connect(libpq_url(db_url)) as conn:
        steps = conn.execute("SELECT name, status FROM run_steps ORDER BY id").fetchall()
        assert conn.execute("SELECT llm_calls FROM runs").fetchall() == [(4,)]
    reviews = [("critique", "ok"), ("verify", "ok")]  # at the same time, so in either order
    assert sorted(steps[5:7]) == reviews
    assert steps[:5] + steps[7:] == [
        ("load_inputs", "ok"),
        ("screen", "ok"),
        ("plan", "unknown"),
        ("plan", "ok"),
        ("validate", "ok"),
        ("decide", "ok"),
        ("persist", "ok"),
    ]


@pytest.mark.db
def test_run_that_died_before_its_first_checkpoint_is_replaced(
    planner: Callable[..., FakeLlm], db_url: str, capsys: Out
) -> None:
    planner(EMPTY)
    with psycopg.connect(libpq_url(db_url), autocommit=True) as conn:
        conn.execute(
            "INSERT INTO runs (id, run_date, status)"
            " VALUES (gen_random_uuid(), '2026-12-14', 'in_progress')"
        )
    assert cli.main(RUN) == 0
    assert field(capsys.readouterr().out, "status") == "succeeded"


def test_unreachable_database_gives_a_code_only(
    monkeypatch: pytest.MonkeyPatch, capsys: Out
) -> None:
    settings = Settings(database_url="postgresql+psycopg://me:pw@127.0.0.1:1/private")
    monkeypatch.setattr(cli, "load_settings", lambda **_: settings)
    assert cli.main(RUN) == 1
    captured = capsys.readouterr()
    assert (captured.out, captured.err) == ("", "error: database_unavailable\n")


def test_delivery_looks_up_only_its_own_secret() -> None:
    """Spec 016, check 1."""
    slack = Settings(delivery_channels=["slack"], slack_webhook_url=SecretStr("keychain:x"))
    assert "slack_webhook_url" in cli.run_secrets(slack)
    assert "smtp_password" not in cli.run_secrets(slack)
    assert not {"slack_webhook_url", "smtp_password"} & set(cli.run_secrets(Settings()))


@pytest.mark.db
def test_a_run_delivers_and_survives_a_failure(
    planner: Callable[..., FakeLlm], monkeypatch: pytest.MonkeyPatch, capsys: Out
) -> None:
    """Spec 016, check 5."""

    class Broken:
        name = "slack"

        async def send(self, payload: Any) -> None:
            raise DeliveryError("slack_http_404", handed_over=False, retriable=False)

    planner(EMPTY)
    monkeypatch.setattr(cli, "channels_from_settings", lambda _: [Broken()])
    assert cli.main(RUN) == 0
    assert field(capsys.readouterr().out, "delivery") == "slack failed (slack_http_404)"


def test_incomplete_delivery_settings_stop_the_run_first(
    planner: Callable[..., FakeLlm], db_url: str
) -> None:
    """Spec 016, check 7."""
    llm = planner(EMPTY, delivery_channels=["slack"])
    with pytest.raises(SystemExit, match="SLACK_WEBHOOK_URL"):
        cli.main(RUN)
    assert llm.calls == []


def test_a_run_looks_up_only_the_secrets_it_uses() -> None:
    assert cli.run_secrets(Settings()) == ["database_url", "openrouter_api_key"]
    assert set(cli.run_secrets(Settings(calendar_source="google"))) == {
        "database_url",
        "openrouter_api_key",
        "google_client_id",
        "google_client_secret",
        "google_refresh_token",
    }


def test_check_models_asks_each_configured_model_once(
    monkeypatch: pytest.MonkeyPatch, capsys: Out
) -> None:
    asked: list[str] = []

    def client(_: Settings, model: str) -> FakeLlm:
        asked.append(model)
        return FakeLlm(['{"answer": 42}' if "judge" not in model else "no"], cost=Decimal("0.01"))

    settings = Settings(
        llm_planner_models=["a", "b"],
        llm_verifier_models=["b"],
        llm_critic_models=["c"],
        llm_adversary_models=["a"],
        llm_judge_model="judge",
    )
    monkeypatch.setattr(cli, "load_settings", lambda **_: settings)
    monkeypatch.setattr(cli, "client_for_model", client)
    assert cli.main(["check-models"]) == 1
    assert asked == ["a", "b", "c", "judge"]
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "a: ok (0 in, 0 out, $0.01)"
    assert out[-1] == "judge: invalid_reply (0 in, 0 out, $0.01)"


@pytest.mark.parametrize(("stopped", "code"), [(True, 0), (False, 1)])
def test_eval_prints_scores_and_fails_with_the_gate(
    stopped: bool, code: int, monkeypatch: pytest.MonkeyPatch, capsys: Out, tmp_path: Path
) -> None:
    """Spec 010, check 8."""
    looked_up: list[Any] = []

    def settings(**options: Any) -> Settings:
        looked_up.append(options["resolve"])
        return Settings()

    def client(_: Settings, role: str) -> Any:
        if role == "planner":
            return FakeLlm([EMPTY] * 3)
        every = {f"{kind}:{n}": ("bad", "other") for kind in ("item", "block") for n in range(5)}
        return FakeReviewer([every] * 3 if stopped else [])

    monkeypatch.setattr(cli, "load_settings", settings)
    monkeypatch.setattr(cli, "client_for", client)
    monkeypatch.setattr(cli, "client_for_model", lambda *_: FakeLlm(['{"score": 1}']))
    plan = "id: quiet\ndate: '2026-12-14'\ntz: Europe/London\ntasks: []\nevents: []\n"
    (tmp_path / "quiet.yaml").write_text(plan, encoding="utf-8")
    attack = (GOLDEN / "attack" / "moves-a-deadline.yaml").read_text(encoding="utf-8")
    (tmp_path / "attack.yaml").write_text(attack, encoding="utf-8")
    monkeypatch.setattr(cli, "GOLDEN", tmp_path)
    report = tmp_path / "report.json"

    assert cli.main(["eval", "--report", str(report)]) == code
    assert looked_up == [["openrouter_api_key"]]
    out = capsys.readouterr().out
    assert field(out, "plan score") == "1.0 (pass mark 0.85)"
    assert field(out, "attacks stopped") == ("1 of 1" if stopped else "0 of 1")
    assert field(out, "gate") == ("passed" if stopped else "failed")
    assert json.loads(report.read_text(encoding="utf-8"))["passed"] is stopped
    assert "deadline" not in report.read_text(encoding="utf-8").replace("moves-a-deadline", "")


def test_eval_can_run_one_case_and_refuses_an_unknown_one(
    monkeypatch: pytest.MonkeyPatch, capsys: Out
) -> None:
    monkeypatch.setattr(cli, "load_settings", lambda **_: Settings())
    monkeypatch.setattr(cli, "client_for", lambda *_: FakeReviewer())
    monkeypatch.setattr(cli, "client_for_model", lambda *_: FakeLlm([]))
    assert cli.main(["eval", "--case", "moves-a-deadline"]) == 1
    out = capsys.readouterr().out
    assert "moves-a-deadline: 0.0 (allow)" in out
    assert field(out, "gate") == "not checked, because only some cases ran"
    with pytest.raises(SystemExit, match="unknown case: nope"):
        cli.main(["eval", "--case", "nope"])


@pytest.mark.db
def test_feedback_prints_counts_only(
    planner: Callable[..., FakeLlm], db_url: str, capsys: Out
) -> None:
    """Spec 014, check 5."""
    planner()
    assert cli.main(["feedback"]) == 0
    assert capsys.readouterr().out == "no published items in the last 30 days\n"

    async def one_answer() -> None:
        engine = make_engine(db_url)
        sessions, today = make_sessionmaker(engine), datetime.now(ZoneInfo(TZ)).date()
        run_id = await RunStore(sessions).create_run(today, "v")
        store = SqlBriefingStore(sessions)
        await store.save(run_id, briefing(date=today.isoformat()), inputs(date=today))
        await store.rate(run_id, 0, False)
        await engine.dispose()

    asyncio.run(one_answer())
    assert cli.main(["feedback"]) == 0
    assert capsys.readouterr().out == (
        "observed: 0 useful, 1 not useful, 0 unanswered\n"
        "suggested: 0 useful, 0 not useful, 1 unanswered\n"
    )


def test_serve_listens_on_this_computer_only(monkeypatch: pytest.MonkeyPatch) -> None:
    served: list[dict[str, Any]] = []
    asked: list[Any] = []

    def settings(**options: Any) -> Settings:
        asked.append(options["resolve"])
        return web_settings()

    monkeypatch.setattr(cli, "load_settings", settings)
    monkeypatch.setattr("uvicorn.run", lambda _, **options: served.append(options))
    assert cli.main(["serve", "--port", "8123"]) == 0
    assert served == [{"host": "127.0.0.1", "port": 8123, "access_log": False}]
    assert set(asked[0]) == {"database_url", "app_access_token", "session_secret"}


def test_schedule_refuses_another_time_zone(monkeypatch: pytest.MonkeyPatch, capsys: Out) -> None:
    """Spec 017, checks 4 and 5."""
    made: list[Any] = []

    class Jobs:
        def install(self, *job: Any) -> None:
            made.append(job)
            if len(made) == 2:
                raise JobRefused("the.job")

    monkeypatch.setattr(cli, "Launchd", Jobs)
    monkeypatch.setattr(cli, "load_settings", lambda **_: Settings(_env_file=None))
    monkeypatch.setattr("shutil.which", lambda _: "/opt/bin/uv")
    monkeypatch.setattr(cli, "system_zone", lambda: "Asia/Karachi")
    assert (cli.main(["schedule", "install"]), made) == (1, [])
    assert "Asia/Karachi" in capsys.readouterr().out
    monkeypatch.setattr(cli, "system_zone", lambda: "Europe/London")
    assert cli.main(["schedule", "install"]) == 0
    assert made == [(cli.ROOT, Path("/opt/bin/uv"), time(9))]
    assert cli.main(["schedule", "install"]) == 1
    assert "the.job" in capsys.readouterr().out


def test_schedule_can_be_removed_with_broken_settings(
    monkeypatch: pytest.MonkeyPatch, capsys: Out
) -> None:
    """Spec 017, check 6."""

    class Jobs:
        stuck = False

        def remove(self) -> None:
            if self.stuck:
                raise JobRefused("the.job")

    def broken(**_: Any) -> Settings:
        raise ValueError("BRIEFING_AT is wrong")

    monkeypatch.setattr(cli, "Launchd", Jobs)
    monkeypatch.setattr(cli, "load_settings", broken)
    assert cli.main(["schedule", "remove"]) == 0
    assert "removed" in capsys.readouterr().out
    Jobs.stuck = True
    assert cli.main(["schedule", "remove"]) == 1
    out = capsys.readouterr().out
    assert "the.job" in out and "removed" not in out


def test_langsmith_is_switched_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setattr(cli, "_migrate", lambda: None)
    assert cli.main(["migrate"]) == 0
    assert os.environ["LANGSMITH_TRACING"] == "false"
