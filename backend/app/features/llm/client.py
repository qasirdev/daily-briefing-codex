"""OpenRouter chat client: a model list per agent, retries, and the cost of each call."""

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, Any, Literal, Protocol

import openai
from openai import AsyncOpenAI
from openai.types.chat import ChatCompletion
from pydantic import SecretStr

from backend.app.features.config.settings import AgentRole, Settings

if TYPE_CHECKING:
    import httpx2

logger = logging.getLogger(__name__)

RETRY_BACKOFF_S = (0.5, 1.0)  # before the first and second retry


@dataclass(frozen=True)
class LlmUsage:
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal


@dataclass(frozen=True)
class LlmReply:
    text: str
    model: str
    usage: LlmUsage
    attempts: int = 1  # HTTP attempts behind this reply


class LlmError(Exception):
    """Carries an exception class name and HTTP status only; never prompt or reply text.

    `timeout` is True when the last failure was a request timeout; `attempts` counts the
    HTTP attempts made. `usage` and `model` are set when the failed reply was paid for.
    """

    def __init__(
        self,
        message: str,
        *,
        timeout: bool = False,
        attempts: int = 1,
        usage: LlmUsage | None = None,
        model: str = "",
    ) -> None:
        super().__init__(message)
        self.timeout = timeout
        self.attempts = attempts
        self.usage = usage
        self.model = model


class LlmClient(Protocol):
    async def complete(
        self, *, system: str, user: str, json_schema: dict[str, Any] | None = None
    ) -> LlmReply: ...


def _describe(exc: Exception) -> str:
    status = getattr(exc, "status_code", None)
    name = type(exc).__name__
    return f"{name} (HTTP {status})" if status is not None else name


def _retryable(exc: openai.APIError) -> bool:
    if isinstance(exc, openai.APIConnectionError | openai.RateLimitError):
        return True  # APITimeoutError is an APIConnectionError
    return isinstance(exc, openai.APIStatusError) and exc.status_code >= 500


class _CallFailedError(Exception):
    """Internal: one HTTP attempt failed (carries no prompt or reply text)."""

    def __init__(self, message: str, *, retryable: bool, timeout: bool) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.timeout = timeout


def _check(response: object) -> None:
    """OpenRouter can answer 200 with a web page, half a body, or an error of its own inside."""
    if not isinstance(response, ChatCompletion):
        raise _CallFailedError("unreadable reply", retryable=True, timeout=False)
    error = (response.model_extra or {}).get("error")
    if error is not None:
        code = error.get("code") if isinstance(error, dict) else None
        status = code if isinstance(code, int) else 500
        raise _CallFailedError(
            f"error in reply (HTTP {status})",
            retryable=status == 429 or status >= 500,
            timeout=False,
        )
    if response.choices and str(response.choices[0].finish_reason) == "error":
        raise _CallFailedError("reply ended in an error", retryable=True, timeout=False)


def _cost(usage: Any) -> Decimal:
    extra = getattr(usage, "model_extra", None) or {}
    raw = extra.get("cost")
    if raw is None:
        return Decimal("0")
    try:
        return Decimal(str(raw))
    except InvalidOperation:
        return Decimal("0")


class OpenRouterClient:
    def __init__(
        self,
        api_key: SecretStr,
        base_url: str,
        models: list[str],
        timeout_s: float,
        *,
        data_collection: Literal["allow", "deny"] = "deny",
        max_retries: int = 2,
        max_output_tokens: int | None = None,
        backoff_s: Sequence[float] = RETRY_BACKOFF_S,
        http_client: "httpx2.AsyncClient | None" = None,
    ) -> None:
        self._models = list(models)
        self._data_collection = data_collection
        self._max_retries = max_retries
        self._max_output_tokens = max_output_tokens
        self._backoff_s = tuple(backoff_s) or (0.0,)
        # The SDK does not retry: the loop in `complete` counts attempts.
        self._client = AsyncOpenAI(
            api_key=api_key.get_secret_value(),
            base_url=base_url,
            timeout=timeout_s,
            max_retries=0,
            http_client=http_client,
        )

    async def complete(
        self, *, system: str, user: str, json_schema: dict[str, Any] | None = None
    ) -> LlmReply:
        """Up to `max_retries` retries on connection errors, timeouts, 429, 5xx, broken replies."""
        attempt = 0
        while True:
            attempt += 1
            try:
                reply = await self._call(system, user, json_schema)
            except LlmError as exc:  # a reply came, and was paid for: no retry
                exc.attempts = attempt
                raise
            except _CallFailedError as exc:
                if not exc.retryable or attempt > self._max_retries:
                    raise LlmError(str(exc), timeout=exc.timeout, attempts=attempt) from None
                delay = self._backoff_s[min(attempt, len(self._backoff_s)) - 1]
                logger.warning("openrouter attempt %d failed (%s), retrying", attempt, exc)
                await asyncio.sleep(delay)
                continue
            return LlmReply(reply.text, reply.model, reply.usage, attempts=attempt)

    async def _call(self, system: str, user: str, json_schema: dict[str, Any] | None) -> LlmReply:
        extra_body = {
            "models": self._models,  # OpenRouter tries them in order
            "usage": {"include": True},
            "provider": {"data_collection": self._data_collection},
        }
        model = self._models[0]
        messages: Any = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        max_tokens: Any = (
            self._max_output_tokens if self._max_output_tokens is not None else openai.NOT_GIVEN
        )
        response_format: Any = (
            {
                "type": "json_schema",
                "json_schema": {"name": "reply", "schema": json_schema, "strict": False},
            }
            if json_schema is not None
            else openai.NOT_GIVEN
        )
        try:
            try:
                response = await self._client.chat.completions.create(
                    model=model,
                    messages=messages,
                    response_format=response_format,
                    max_tokens=max_tokens,
                    extra_body=extra_body,
                )
            except openai.BadRequestError:
                if json_schema is None:
                    raise
                response = await self._client.chat.completions.create(
                    model=model, messages=messages, max_tokens=max_tokens, extra_body=extra_body
                )
        except openai.APIError as exc:
            raise _CallFailedError(
                _describe(exc),
                retryable=_retryable(exc),
                timeout=isinstance(exc, openai.APITimeoutError),
            ) from None
        except Exception as exc:  # the SDK lets errors about the body's shape through as they are
            raise _CallFailedError(
                f"unreadable reply ({type(exc).__name__})", retryable=True, timeout=False
            ) from None
        _check(response)
        tokens = response.usage
        usage = LlmUsage(
            input_tokens=tokens.prompt_tokens if tokens else 0,
            output_tokens=tokens.completion_tokens if tokens else 0,
            cost_usd=_cost(tokens),
        )
        choice = response.choices[0] if response.choices else None
        if choice is not None and choice.finish_reason == "length":
            raise LlmError("reply cut off", usage=usage, model=response.model)
        text = choice.message.content if choice is not None else None
        if not text:
            raise LlmError("empty reply", usage=usage, model=response.model)
        return LlmReply(text=text, model=response.model, usage=usage)


def client_for(settings: Settings, role: AgentRole) -> OpenRouterClient:
    """The client for one agent, with that agent's models."""
    return _client(settings, settings.models_for(role))


def client_for_model(settings: Settings, model: str) -> OpenRouterClient:
    """A client for one model, with no fallback."""
    return _client(settings, [model])


def _client(settings: Settings, models: list[str]) -> OpenRouterClient:
    if settings.openrouter_api_key is None:
        raise LlmError("OPENROUTER_API_KEY is not set")
    return OpenRouterClient(
        settings.openrouter_api_key,
        settings.openrouter_base_url,
        models,
        settings.llm_timeout_s,
        data_collection=settings.openrouter_data_collection,
        max_output_tokens=settings.llm_max_output_tokens,
    )
