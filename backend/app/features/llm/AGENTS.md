# llm

## Purpose
The only way the app calls a model: OpenRouter, one model list per agent.
Spec: `specs/003-app-foundation.md`.

## Owns
- `client.py`: `LlmClient`, `OpenRouterClient`, `client_for`, `LlmReply`, `LlmUsage`, `LlmError`.
- `fake.py`: `FakeLlm` for tests. No tables, no endpoints.

## Contracts
- `await client.complete(system=, user=, json_schema=None) -> LlmReply`. `reply.model` is the model
  that answered; `usage.cost_usd` comes from OpenRouter.
- At most two retries, in the client's own loop. `LlmError.timeout` and `.attempts` describe a failure.
- A reply cut off by the token limit is an `LlmError`. Callers validate every reply themselves.
- The SDK takes an `httpx2.AsyncClient`; tests use `httpx2.MockTransport`.

## Never
- Put a prompt, a reply or the key in a log, error, span or saved state.
- Call the network in tests.

## Test command
`uv run pytest backend/app/features/llm`
