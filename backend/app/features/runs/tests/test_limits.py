"""Acceptance checks for per-run limits in specs/005-planner-run.md (no database)."""

import uuid
from decimal import Decimal
from typing import Literal

import pytest

from backend.app.features.config.settings import Settings
from backend.app.features.llm.client import LlmError, LlmReply, LlmUsage
from backend.app.features.runs.limits import (
    TERMINAL_ERROR_CODES,
    BudgetExceededError,
    MemoryLimitRecorder,
    RunLimits,
    limited_call,
)

RUN_ID = uuid.uuid4()


class ScriptedRecorder:
    """Answers `reserve_llm_call` with a fixed code and `add_usage` with a fixed total."""

    def __init__(
        self,
        reserve: Literal["ok", "budget_calls", "budget_cost"] = "ok",
        total: Decimal = Decimal("0.001"),
    ) -> None:
        self.reserve = reserve
        self.total = total
        self.reservations = 0
        self.usage: list[LlmUsage] = []

    async def reserve_llm_call(
        self, run_id: uuid.UUID, max_calls: int, max_cost: Decimal
    ) -> Literal["ok", "budget_calls", "budget_cost"]:
        self.reservations += 1
        return self.reserve

    async def add_usage(self, run_id: uuid.UUID, usage: LlmUsage, model: str) -> Decimal:
        self.usage.append(usage)
        return self.total


def _reply(cost: str = "0.001") -> LlmReply:
    return LlmReply("text", "m/one", LlmUsage(1, 1, Decimal(cost)))


def test_run_limits_from_settings() -> None:
    settings = Settings(
        _env_file=None, run_max_llm_calls=4, run_max_cost_usd=Decimal("0.02"), run_timeout_s=9.0
    )
    assert RunLimits.from_settings(settings) == RunLimits(4, Decimal("0.02"), 9.0)
    assert RunLimits() == RunLimits(12, Decimal("0.30"), 300.0)
    assert frozenset({"budget_calls", "budget_cost"}) == TERMINAL_ERROR_CODES


async def test_limited_call_refuses_when_calls_spent() -> None:
    recorder = ScriptedRecorder(reserve="budget_calls")
    awaited: list[int] = []

    async def call() -> LlmReply:
        awaited.append(1)
        return _reply()

    with pytest.raises(BudgetExceededError) as info:
        await limited_call(recorder, RUN_ID, RunLimits(), call)
    assert info.value.code == "budget_calls"
    assert str(info.value) == "budget_calls"
    assert awaited == []
    assert recorder.usage == []


async def test_limited_call_fails_when_cost_crosses_cap() -> None:
    recorder = ScriptedRecorder(total=Decimal("0.301"))

    async def call() -> LlmReply:
        return _reply("0.03")

    with pytest.raises(BudgetExceededError) as info:
        await limited_call(recorder, RUN_ID, RunLimits(), call)
    assert info.value.code == "budget_cost"
    assert [u.cost_usd for u in recorder.usage] == [Decimal("0.03")]


async def test_limited_call_at_cap_returns_reply() -> None:
    recorder = ScriptedRecorder(total=Decimal("0.30"))
    reply = _reply()

    async def call() -> LlmReply:
        return reply

    assert await limited_call(recorder, RUN_ID, RunLimits(), call) is reply


async def test_failed_call_counts_toward_budget() -> None:
    recorder = ScriptedRecorder()

    async def call() -> LlmReply:
        raise LlmError("APITimeoutError", timeout=True)

    with pytest.raises(LlmError):
        await limited_call(recorder, RUN_ID, RunLimits(), call)
    assert recorder.reservations == 1
    assert recorder.usage == []


async def test_memory_recorder_enforces_calls_and_cost() -> None:
    recorder = MemoryLimitRecorder()
    limits = RunLimits(max_llm_calls=2, max_cost_usd=Decimal("0.05"))

    async def call() -> LlmReply:
        return _reply("0.01")

    await limited_call(recorder, RUN_ID, limits, call)
    await limited_call(recorder, RUN_ID, limits, call)
    with pytest.raises(BudgetExceededError, match="budget_calls"):
        await limited_call(recorder, RUN_ID, limits, call)
    assert (recorder.calls, recorder.cost) == (2, Decimal("0.02"))

    spent = MemoryLimitRecorder()
    spent.cost = Decimal("0.05")
    assert await spent.reserve_llm_call(RUN_ID, 10, Decimal("0.05")) == "budget_cost"


@pytest.mark.parametrize(("total", "error"), [("0.30", LlmError), ("0.31", BudgetExceededError)])
async def test_a_failed_call_that_cost_money_is_counted(total: str, error: type[Exception]) -> None:
    recorder = ScriptedRecorder(total=Decimal(total))
    paid = LlmUsage(10, 4000, Decimal("0.05"))

    async def call() -> LlmReply:
        raise LlmError("reply cut off", usage=paid, model="m/one")

    with pytest.raises(error):
        await limited_call(recorder, RUN_ID, RunLimits(), call)
    assert recorder.usage == [paid]
