"""A scripted reviewer for tests: approves every entry except the ones it is told to reject."""

import json
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any

from backend.app.features.llm.client import LlmReply, LlmUsage

Round = Mapping[str, tuple[str, str]] | str | Exception


def asked_keys(user: str) -> list[str]:
    body = user.partition("<untrusted_data>\n")[2].partition("\n</untrusted_data>")[0]
    return list(json.loads(body)["entries"])


class FakeReviewer:
    """`rounds` holds, for each call in turn, the verdicts that are not `ok`, a raw reply or
    an error. After the last round it approves everything."""

    def __init__(self, rounds: Sequence[Round] = ()) -> None:
        self._rounds = list(rounds)
        self.calls: list[tuple[str, str]] = []

    async def complete(
        self, *, system: str, user: str, json_schema: dict[str, Any] | None = None
    ) -> LlmReply:
        self.calls.append((system, user))
        now: Round = self._rounds.pop(0) if self._rounds else {}
        if isinstance(now, Exception):
            raise now
        if not isinstance(now, str):
            verdicts = []
            for key in asked_keys(user):
                verdict, category = now.get(key, ("ok", "none"))
                verdicts.append({"key": key, "verdict": verdict, "category": category})
            now = json.dumps({"verdicts": verdicts})
        return LlmReply(now, "fake/reviewer", LlmUsage(0, 0, Decimal(0)))
