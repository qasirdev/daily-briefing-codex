"""Typed app settings. Secrets arrive as `keychain:<service>` references (rule 12)."""

from collections.abc import Callable, Collection
from datetime import time
from decimal import Decimal
from typing import Annotated, Any, Literal, get_args

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from backend.app.features.config.keychain import (
    REF_PREFIX,
    KeychainResolver,
    SecretNotFoundError,
    SecretResolver,
    is_ref,
)

MAX_MODELS = 3
AgentRole = Literal["planner", "verifier", "critic", "adversary"]
AGENT_ROLES: tuple[AgentRole, ...] = get_args(AgentRole)
MODEL_FIELDS = tuple(f"llm_{role}_models" for role in AGENT_ROLES)
ModelList = Annotated[list[str], NoDecode]


def same_model(a: str, b: str) -> bool:
    """Compare two model ids, ignoring a `:free` suffix on either side."""
    return a.removesuffix(":free") == b.removesuffix(":free")


class Settings(BaseSettings):
    # Errors never echo an input value: a misconfigured secret must not reach a log (rule 12).
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    # A plain string for the libraries that take it, but it can hold a password.
    database_url: str = Field(
        default="postgresql+psycopg://briefing:briefing@localhost:54330/briefing", repr=False
    )

    openrouter_api_key: SecretStr | None = None
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_data_collection: Literal["allow", "deny"] = "deny"

    # One list per agent: the first is primary, the rest are fallbacks.
    llm_planner_models: ModelList = ["openai/gpt-6.2-sol", "openai/gpt-6.1-sol"]
    llm_verifier_models: ModelList = ["openai/gpt-6.1-terra", "openai/gpt-6-luna"]
    llm_critic_models: ModelList = ["openai/gpt-6.1-terra", "openai/gpt-6-luna"]
    llm_adversary_models: ModelList = ["openai/gpt-6.2-sol", "openai/gpt-6.1-sol"]
    llm_judge_model: str = "anthropic/claude-haiku-5.5"  # evals only
    llm_timeout_s: float = Field(default=60.0, gt=0)
    llm_max_output_tokens: int = Field(default=4000, ge=1)

    # Per-run limits: a run that hits one stops.
    run_max_llm_calls: int = Field(default=12, ge=1)
    run_max_cost_usd: Decimal = Field(default=Decimal("0.30"), gt=0)
    run_timeout_s: float = Field(default=300.0, gt=0)

    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None
    google_refresh_token: SecretStr | None = None
    calendar_id: str = "primary"
    calendar_source: Literal["google", "fixture"] = "fixture"
    calendar_fixture_path: str = "backend/app/features/calendar/fixtures/demo.yaml"

    briefing_tz: str = "Europe/London"
    briefing_at: time = time(9, 0)

    otlp_traces_url: str | None = None  # an OpenTelemetry collector (spec 019); off by default

    # Off unless a channel is listed (spec 016).
    delivery_channels: Annotated[list[Literal["email", "slack"]], NoDecode] = []
    smtp_host: str | None = None
    smtp_port: Literal[465, 587] = 465
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    delivery_email_from: str | None = None
    delivery_email_to: str | None = None
    slack_webhook_url: SecretStr | None = None

    app_access_token: SecretStr | None = None
    session_secret: SecretStr | None = None
    allowed_hosts: Annotated[list[str], NoDecode] = ["127.0.0.1", "localhost"]
    # Other addresses that may change data, such as `next dev`; none by default.
    dev_origins: Annotated[list[str], NoDecode] = []

    @field_validator(
        *MODEL_FIELDS, "allowed_hosts", "dev_origins", "delivery_channels", mode="before"
    )
    @classmethod
    def _split_csv(cls, value: Any) -> Any:
        if isinstance(value, str):
            value = [part.strip() for part in value.split(",") if part.strip()]
        return value

    @field_validator("smtp_port", mode="before")
    @classmethod
    def _port_number(cls, value: Any) -> Any:
        return int(value) if isinstance(value, str) and value.isdecimal() else value

    @field_validator(*MODEL_FIELDS)
    @classmethod
    def _model_count(cls, value: list[str]) -> list[str]:
        if not 1 <= len(value) <= MAX_MODELS:
            raise ValueError(f"list 1 to {MAX_MODELS} models")
        return value

    @model_validator(mode="after")
    def _judge_is_independent(self) -> "Settings":
        for role in AGENT_ROLES:
            if any(same_model(self.llm_judge_model, m) for m in self.models_for(role)):
                raise ValueError(f"LLM_JUDGE_MODEL must not be one of LLM_{role.upper()}_MODELS")
        return self

    def models_for(self, role: AgentRole) -> list[str]:
        models: list[str] = getattr(self, f"llm_{role}_models")
        return list(models)


def _nullable(name: str) -> bool:
    return type(None) in get_args(Settings.model_fields[name].annotation)


def load_settings(
    resolver: SecretResolver | None = None,
    resolve: Collection[str] | Callable[[Settings], Collection[str]] | None = None,
    **overrides: Any,
) -> Settings:
    """Build Settings, then replace `keychain:` references with their secrets.

    With `resolve` (field names), only those references are looked up (least privilege,
    rule 12). Any other reference is dropped to None when the field allows it, so it
    cannot be used by mistake; a non-nullable field keeps its raw reference string, so the
    command must not use it. `resolve` may be a function of the built (unresolved) settings.
    An unknown field name raises ValueError.
    """
    active = resolver if resolver is not None else KeychainResolver()
    settings = Settings(**overrides)
    wanted = resolve(settings) if callable(resolve) else resolve
    if wanted is not None:
        unknown = sorted(set(wanted) - set(Settings.model_fields))
        if unknown:
            raise ValueError(f"unknown settings in resolve: {', '.join(unknown)}")
    for name in Settings.model_fields:
        value = getattr(settings, name)
        is_secret = isinstance(value, SecretStr)
        raw = value.get_secret_value() if isinstance(value, SecretStr) else value
        if not (isinstance(raw, str) and is_ref(raw)):
            continue
        if wanted is not None and name not in wanted:
            if _nullable(name):
                setattr(settings, name, None)
            continue
        service = raw[len(REF_PREFIX) :]
        try:
            resolved = active.resolve(service)
        except (ValueError, SecretNotFoundError) as exc:
            raise SecretNotFoundError(
                f"cannot resolve setting {name} from keychain service {service!r}"
            ) from exc
        setattr(settings, name, SecretStr(resolved) if is_secret else resolved)
    return settings


def load_database_url(resolver: SecretResolver | None = None, **overrides: Any) -> str:
    """Only the database URL, for migrations (no other secret is looked up)."""
    return load_settings(resolver, resolve=["database_url"], **overrides).database_url
