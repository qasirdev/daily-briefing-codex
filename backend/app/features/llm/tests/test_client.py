"""Acceptance checks for spec 003 (OpenRouter client)."""

import json
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import httpx2
import pytest
from pydantic import SecretStr

from backend.app.features.config.settings import Settings
from backend.app.features.llm import client as client_module
from backend.app.features.llm.client import LlmError, LlmUsage, OpenRouterClient, client_for
from backend.app.features.llm.fake import FakeLlm

CHAIN = ["openai/gpt-oss-120b", "openai/gpt-4o-mini"]
Handler = Callable[[httpx2.Request], httpx2.Response]


def _ok(model: str = "openai/gpt-oss-120b", cost: float | None = 0.00042) -> httpx2.Response:
    usage: dict[str, Any] = {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
    if cost is not None:
        usage["cost"] = cost
    return httpx2.Response(
        200,
        json={
            "id": "gen-1",
            "object": "chat.completion",
            "created": 1,
            "model": model,
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "stop",
                    "message": {"role": "assistant", "content": "hello"},
                }
            ],
            "usage": usage,
        },
    )


def _client(
    handler: Handler,
    *,
    max_retries: int = 0,
    max_output_tokens: int | None = None,
) -> OpenRouterClient:
    return OpenRouterClient(
        SecretStr("sk-or-test"),
        "https://openrouter.test/api/v1",
        CHAIN,
        5.0,
        max_retries=max_retries,
        max_output_tokens=max_output_tokens,
        backoff_s=(0.0, 0.0),
        http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
    )


def _recording(
    bodies: list[dict[str, Any]], response: Callable[[], httpx2.Response] = _ok
) -> Handler:
    def handler(request: httpx2.Request) -> httpx2.Response:
        bodies.append(json.loads(request.content))
        return response()

    return handler


async def test_sends_chain_and_usage_flags() -> None:
    bodies: list[dict[str, Any]] = []
    await _client(_recording(bodies)).complete(system="s", user="u")
    body = bodies[0]
    assert body["models"] == CHAIN
    assert body["model"] == CHAIN[0]
    assert body["usage"]["include"] is True
    assert body["messages"] == [
        {"role": "system", "content": "s"},
        {"role": "user", "content": "u"},
    ]
    assert "response_format" not in body


async def test_json_schema_response_format_sent() -> None:
    bodies: list[dict[str, Any]] = []
    schema = {"type": "object", "properties": {"a": {"type": "string"}}}
    await _client(_recording(bodies)).complete(system="s", user="u", json_schema=schema)
    assert bodies[0]["response_format"] == {
        "type": "json_schema",
        "json_schema": {"name": "reply", "schema": schema, "strict": False},
    }


async def test_400_retries_once_without_response_format() -> None:
    bodies: list[dict[str, Any]] = []
    responses = [httpx2.Response(400, json={"error": "unsupported"}), _ok()]

    reply = await _client(_recording(bodies, lambda: responses.pop(0))).complete(
        system="s", user="u", json_schema={"type": "object"}
    )
    assert reply.text == "hello"
    assert len(bodies) == 2
    assert "response_format" in bodies[0]
    assert "response_format" not in bodies[1]


async def test_second_400_raises_llm_error() -> None:
    bodies: list[dict[str, Any]] = []
    client = _client(_recording(bodies, lambda: httpx2.Response(400, json={"error": "x"})))
    with pytest.raises(LlmError, match="BadRequestError"):
        await client.complete(system="s", user="u", json_schema={"type": "object"})
    assert len(bodies) == 2


async def test_data_collection_deny_sent_by_default() -> None:
    bodies: list[dict[str, Any]] = []
    await _client(_recording(bodies)).complete(system="s", user="u")
    assert bodies[0]["provider"]["data_collection"] == "deny"


async def test_reports_served_model_and_cost() -> None:
    bodies: list[dict[str, Any]] = []
    client = _client(_recording(bodies, lambda: _ok("openai/gpt-4o-mini", 0.00042)))
    reply = await client.complete(system="s", user="u")
    assert reply.model == "openai/gpt-4o-mini"
    assert reply.usage.cost_usd == Decimal("0.00042")
    assert (reply.usage.input_tokens, reply.usage.output_tokens) == (10, 5)


async def test_missing_cost_is_zero() -> None:
    bodies: list[dict[str, Any]] = []
    reply = await _client(_recording(bodies, lambda: _ok(cost=None))).complete(system="s", user="u")
    assert reply.usage.cost_usd == Decimal("0")


async def test_error_has_no_prompt_text() -> None:
    client = _client(lambda request: httpx2.Response(503, text="secret meeting echoed"))
    with pytest.raises(LlmError) as info:
        await client.complete(system="s", user="secret meeting")
    assert "secret meeting" not in str(info.value)
    assert "sk-or-test" not in str(info.value)
    assert "503" in str(info.value)


async def test_retries_then_succeeds_on_503() -> None:
    responses = [httpx2.Response(503, headers={"retry-after-ms": "1"}), _ok()]
    client = _client(lambda request: responses.pop(0), max_retries=1)
    assert (await client.complete(system="s", user="u")).text == "hello"


async def test_max_tokens_sent() -> None:
    bodies: list[dict[str, Any]] = []
    await _client(_recording(bodies), max_output_tokens=1500).complete(system="s", user="u")
    assert bodies[0]["max_tokens"] == 1500


async def test_client_for_uses_the_agents_models_and_limits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bodies: list[dict[str, Any]] = []
    transport = httpx2.MockTransport(_recording(bodies))

    def with_mock_transport(*args: Any, **kwargs: Any) -> OpenRouterClient:
        http = httpx2.AsyncClient(transport=transport)
        return OpenRouterClient(*args, **kwargs, http_client=http)

    monkeypatch.setattr(client_module, "OpenRouterClient", with_mock_transport)
    settings = Settings(_env_file=None, openrouter_api_key=SecretStr("k"))
    await client_for(settings, "critic").complete(system="s", user="u")
    assert bodies[0]["models"] == settings.models_for("critic")
    assert bodies[0]["max_tokens"] == 4000


async def test_timeout_error_marks_llm_error_timeout() -> None:
    calls: list[int] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        calls.append(1)
        raise httpx2.ReadTimeout("timed out", request=request)

    with pytest.raises(LlmError) as info:
        await _client(handler, max_retries=2).complete(system="s", user="secret meeting")
    assert info.value.timeout is True
    assert info.value.attempts == 3
    assert len(calls) == 3
    assert "secret meeting" not in str(info.value)


async def test_reply_reports_attempts() -> None:
    responses = [httpx2.Response(503), httpx2.Response(503), _ok()]
    client = _client(lambda request: responses.pop(0), max_retries=2)
    assert (await client.complete(system="s", user="u")).attempts == 3


async def test_a_reply_cut_off_by_the_token_limit_is_an_error() -> None:
    def cut_off(request: httpx2.Request) -> httpx2.Response:
        body = _ok().json()
        body["choices"][0]["finish_reason"] = "length"
        return httpx2.Response(200, json=body)

    with pytest.raises(LlmError, match="cut off") as info:
        await _client(cut_off, max_retries=2).complete(system="s", user="u")
    assert info.value.attempts == 1
    assert "hello" not in str(info.value)


@pytest.mark.parametrize("change", [{"finish_reason": "length"}, {"message": {"content": ""}}])
async def test_an_unusable_reply_still_reports_its_cost(change: dict[str, Any]) -> None:
    def unusable(request: httpx2.Request) -> httpx2.Response:
        body = json.loads(_ok().content)
        body["choices"][0].update(change)
        return httpx2.Response(200, json=body)

    with pytest.raises(LlmError) as info:
        await _client(unusable).complete(system="s", user="u")
    assert info.value.usage == LlmUsage(10, 5, Decimal("0.00042"))
    assert info.value.model == "openai/gpt-oss-120b"


async def test_non_retryable_error_not_retried() -> None:
    calls: list[int] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        calls.append(1)
        return httpx2.Response(401, json={"error": "x"})

    with pytest.raises(LlmError) as info:
        await _client(handler, max_retries=2).complete(system="s", user="u")
    assert len(calls) == 1
    assert info.value.attempts == 1
    assert info.value.timeout is False


def test_client_for_requires_a_key() -> None:
    with pytest.raises(LlmError, match="OPENROUTER_API_KEY is not set"):
        client_for(Settings(_env_file=None, openrouter_api_key=None), "planner")


async def test_fake_llm_replays_in_order_and_runs_out() -> None:
    fake = FakeLlm(["one", RuntimeError("boom")])
    assert (await fake.complete(system="s", user="u")).text == "one"
    with pytest.raises(RuntimeError):
        await fake.complete(system="s2", user="u2")
    with pytest.raises(AssertionError, match="no more replies"):
        await fake.complete(system="s", user="u")
    assert fake.calls == [("s", "u"), ("s2", "u2"), ("s", "u")]


def _changed(**choice: Any) -> httpx2.Response:
    body = _ok().json()
    body["choices"][0].update(choice)
    return httpx2.Response(200, json=body)


@pytest.mark.parametrize(
    "broken",
    [
        httpx2.Response(200, text="<html>secret meeting</html>"),
        httpx2.Response(200, text='{"choices": [{"secret meeting'),
        httpx2.Response(200, headers={"content-type": "application/json"}, text='{"secret'),
        httpx2.Response(200, text=""),
        httpx2.Response(200, json=[1]),
        httpx2.Response(200, json={"error": {"code": 502, "message": "secret meeting"}}),
        _changed(finish_reason="error"),
    ],
)
async def test_a_broken_reply_is_retried_and_then_an_llm_error(broken: httpx2.Response) -> None:
    replies = [broken, _ok()]
    assert (
        await _client(lambda _: replies.pop(0), max_retries=1).complete(system="s", user="u")
    ).attempts == 2
    with pytest.raises(LlmError) as info:
        await _client(lambda _: broken).complete(system="s", user="u")
    assert "secret meeting" not in str(info.value)
    assert info.value.__cause__ is None


async def test_a_refusal_inside_a_reply_is_not_retried() -> None:
    bodies: list[dict[str, Any]] = []
    refused = httpx2.Response(200, json={"error": {"code": 402, "message": "no credit"}})
    client = _client(_recording(bodies, lambda: refused), max_retries=2)
    with pytest.raises(LlmError, match="402"):
        await client.complete(system="s", user="u")
    assert len(bodies) == 1
