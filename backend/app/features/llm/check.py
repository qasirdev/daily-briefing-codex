"""One small structured call per model, to prove a configuration works before relying on it."""

import asyncio
import json
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from backend.app.features.llm.client import LlmClient, LlmError, LlmUsage


class _Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: int


SYSTEM = 'Reply with JSON only, in this shape: {"answer": <integer>}'
USER = "What is 17 + 25?"
EXPECTED = 42


@dataclass(frozen=True)
class ModelCheck:
    model: str
    result: str  # "ok", or a code
    answered_by: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: Decimal = Decimal(0)


async def _check(model: str, client: LlmClient) -> ModelCheck:
    try:
        reply = await client.complete(
            system=SYSTEM, user=USER, json_schema=_Answer.model_json_schema()
        )
    except LlmError as exc:  # holds a class name and a status only
        paid = exc.usage or LlmUsage(0, 0, Decimal(0))
        return ModelCheck(
            model, str(exc), exc.model, paid.input_tokens, paid.output_tokens, paid.cost_usd
        )
    try:
        answer = _Answer.model_validate(json.loads(reply.text)).answer
        result = "ok" if answer == EXPECTED else "wrong_answer"
    except ValueError:
        result = "invalid_reply"
    usage = reply.usage
    return ModelCheck(
        model, result, reply.model, usage.input_tokens, usage.output_tokens, usage.cost_usd
    )


async def check_models(clients: Mapping[str, LlmClient]) -> list[ModelCheck]:
    return list(await asyncio.gather(*(_check(m, c) for m, c in clients.items())))
