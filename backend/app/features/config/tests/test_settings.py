from datetime import time
from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.app.features.config.keychain import DictResolver, SecretNotFoundError
from backend.app.features.config.settings import (
    Settings,
    load_database_url,
    load_settings,
)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)


EXAMPLE = Path(__file__).resolve().parents[5] / ".env.example"


def test_defaults_match_the_example_file() -> None:
    s = Settings(_env_file=None)
    lines = [x for x in EXAMPLE.read_text().splitlines() if x and not x.startswith("#")]
    example = dict(line.split("=", 1) for line in lines)
    assert set(example) >= {"OPENROUTER_API_KEY", "LLM_PLANNER_MODELS", "RUN_MAX_COST_USD"}
    for name, value in example.items():
        if value.startswith("keychain:"):
            continue
        actual = getattr(s, name.lower())
        shown = ",".join(actual) if isinstance(actual, list) else actual
        assert type(shown)(value) == shown, name


def test_each_agent_has_its_own_models(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_CRITIC_MODELS", "a/x, b/y ,c/z")
    s = Settings(_env_file=None)
    assert s.models_for("critic") == ["a/x", "b/y", "c/z"]
    assert s.models_for("planner") == ["openai/gpt-6.2-sol", "openai/gpt-6.1-sol"]


@pytest.mark.parametrize("value", ["", " , ", "a/a,b/b,c/c,d/secretish"])
def test_model_count_is_checked(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("LLM_PLANNER_MODELS", value)
    with pytest.raises(ValidationError, match="list 1 to 3 models") as err:
        Settings(_env_file=None)
    assert "secretish" not in str(err.value)


def test_the_judge_must_be_independent(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_ADVERSARY_MODELS", "anthropic/claude-haiku-5.5:free")
    with pytest.raises(ValidationError, match="LLM_ADVERSARY_MODELS"):
        Settings(_env_file=None)


def test_schedule_defaults() -> None:
    s = Settings(_env_file=None)
    assert (s.briefing_at, s.briefing_tz) == (time(9, 0), "Europe/London")


def test_allowed_hosts_csv_parsed(monkeypatch: pytest.MonkeyPatch) -> None:
    assert Settings(_env_file=None).allowed_hosts == ["127.0.0.1", "localhost"]
    monkeypatch.setenv("ALLOWED_HOSTS", "a.test, b.test ,")
    assert Settings(_env_file=None).allowed_hosts == ["a.test", "b.test"]


def test_keychain_refs_resolved(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "keychain:k1")
    s = load_settings(DictResolver({"k1": "sk-test"}), _env_file=None)
    assert s.openrouter_api_key is not None
    assert s.openrouter_api_key.get_secret_value() == "sk-test"


def test_plain_values_untouched(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-plain")
    monkeypatch.setenv("CALENDAR_ID", "me@example.com")
    s = load_settings(DictResolver({}), _env_file=None)
    assert s.openrouter_api_key is not None
    assert s.openrouter_api_key.get_secret_value() == "sk-plain"
    assert s.calendar_id == "me@example.com"


def test_repr_hides_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "keychain:k1")
    monkeypatch.setenv("DATABASE_URL", "keychain:db")
    values = {"k1": "sk-test", "db": "postgresql+psycopg://me:hush@h/d"}
    s = load_settings(DictResolver(values), _env_file=None)
    for shown in (repr(s), str(s)):
        assert "sk-test" not in shown and "hush" not in shown


def test_missing_ref_names_the_field(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "keychain:absent")
    with pytest.raises(SecretNotFoundError) as err:
        load_settings(DictResolver({"other": "sk-test"}), _env_file=None)
    assert "openrouter_api_key" in str(err.value)
    assert "absent" in str(err.value)
    assert "sk-test" not in str(err.value)


def test_plain_str_field_resolved_via_ref(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "keychain:db")
    s = load_settings(DictResolver({"db": "postgresql://x"}), _env_file=None)
    assert s.database_url == "postgresql://x"


class LoggingResolver(DictResolver):
    def __init__(self, values: dict[str, str]) -> None:
        super().__init__(values)
        self.calls: list[str] = []

    def resolve(self, service: str) -> str:
        self.calls.append(service)
        return super().resolve(service)


def test_resolve_subset_looks_up_only_requested_services() -> None:
    resolver = LoggingResolver({"svc-secret": "s3cret"})
    refs = {
        "google_client_secret": "keychain:svc-secret",
        "google_refresh_token": "keychain:svc-refresh",
        "openrouter_api_key": "keychain:svc-or",
        "app_access_token": "keychain:svc-app",
    }
    s = load_settings(resolver, resolve=["google_client_secret"], _env_file=None, **refs)
    assert resolver.calls == ["svc-secret"]
    assert s.google_client_secret is not None
    assert s.google_client_secret.get_secret_value() == "s3cret"
    # Unrequested secret refs are never usable: the raw reference does not survive.
    assert s.google_refresh_token is None
    assert s.openrouter_api_key is None
    assert s.app_access_token is None


def test_resolve_none_resolves_everything() -> None:
    resolver = LoggingResolver({"a": "1", "b": "2"})
    refs = {"google_client_secret": "keychain:a", "google_refresh_token": "keychain:b"}
    s = load_settings(resolver, _env_file=None, **refs)
    assert sorted(resolver.calls) == ["a", "b"]
    assert s.google_refresh_token is not None


def test_unknown_resolve_name_is_refused() -> None:
    with pytest.raises(ValueError, match="google_client_secrt"):
        load_settings(LoggingResolver({}), resolve=["google_client_secrt"], _env_file=None)


def test_resolve_may_depend_on_the_built_settings() -> None:
    resolver = LoggingResolver({"a": "1"})
    refs = {"openrouter_api_key": "keychain:a", "google_client_secret": "keychain:b"}
    load_settings(
        resolver,
        resolve=lambda s: ["openrouter_api_key"] if s.calendar_source == "fixture" else [],
        _env_file=None,
        **refs,
    )
    assert resolver.calls == ["a"]


def test_load_database_url_resolves_only_the_database() -> None:
    resolver = LoggingResolver({"db": "postgresql+psycopg://u:p@h/d"})
    refs = {"database_url": "keychain:db", "openrouter_api_key": "keychain:or"}
    assert load_database_url(resolver, _env_file=None, **refs) == "postgresql+psycopg://u:p@h/d"
    assert resolver.calls == ["db"]
