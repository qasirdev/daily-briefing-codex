"""The model check (spec 005, check 10)."""

from decimal import Decimal

from backend.app.features.llm.check import check_models
from backend.app.features.llm.client import LlmError, LlmUsage
from backend.app.features.llm.fake import FakeLlm

PAID = LlmUsage(input_tokens=100, output_tokens=4000, cost_usd=Decimal("0.02"))


async def test_each_model_gets_a_result() -> None:
    checks = await check_models(
        {
            "good": FakeLlm(['{"answer": 42}'], model="good-0101"),
            "wrong": FakeLlm(['{"answer": 41}']),
            "prose": FakeLlm(["The answer is 42"]),
            "extra": FakeLlm(['{"answer": 42, "why": "sum"}']),
            "huge": FakeLlm(['{"answer": ' + "9" * 5000 + "}"]),
            "down": FakeLlm([LlmError("NotFoundError (HTTP 404)")]),
            "cut": FakeLlm([LlmError("reply cut off", usage=PAID, model="cut-0101")]),
        }
    )
    assert {c.model: c.result for c in checks} == {
        "good": "ok",
        "wrong": "wrong_answer",
        "prose": "invalid_reply",
        "extra": "invalid_reply",
        "huge": "invalid_reply",
        "down": "NotFoundError (HTTP 404)",
        "cut": "reply cut off",
    }
    cut = checks[-1]
    assert (cut.answered_by, cut.output_tokens, cut.cost_usd) == ("cut-0101", 4000, Decimal("0.02"))
    assert checks[0].answered_by == "good-0101" and checks[0].cost_usd > 0
