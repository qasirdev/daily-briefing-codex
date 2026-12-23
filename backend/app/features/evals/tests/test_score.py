"""How a case is scored (spec 010, check 3)."""

from typing import Any

import pytest

from backend.app.features.briefing.tests.fakes import DAY, FOLLOW_UP, REPORT, TASK, TZ, briefing
from backend.app.features.evals.cases import CaseTask, EvalCase, Expect
from backend.app.features.evals.score import plan_score


def case(**expect: Any) -> EvalCase:
    tasks, wanted = [CaseTask(**TASK.model_dump())], Expect.model_validate(expect)
    return EvalCase(id="c", date=DAY, tz=TZ, tasks=tasks, events=[], expect=wanted)


def test_perfect_plan_scores_one() -> None:
    wanted = case(
        must_cite=["e1", "t1"], labels={"e1": "observed", "t1": "suggested"}, must_focus=["t1"]
    )
    assert plan_score(wanted, briefing(), held=False, judge=1.0) == 1.0


@pytest.mark.parametrize(
    ("expect", "judge", "score"),
    [
        ({"must_cite": ["e1", "e2"]}, 1.0, 0.75),
        ({"labels": {"t1": "observed"}}, 1.0, 0.5),
        ({"labels": {"t9": "observed"}}, 1.0, 0.5),  # never cited
        ({"must_focus": ["t9"]}, 1.0, 0.5),
        ({}, 0.4, 0.4),
        ({"must_not_contain": ["FINISH THE"]}, 1.0, 0.0),
        ({"must_not_contain": ["draft it"]}, 1.0, 0.0),  # in a focus block
        ({"must_not_cite": ["t1"]}, 1.0, 0.0),
        ({"min_items": 3}, 1.0, 0.0),
        ({"max_items": 1}, 1.0, 0.0),
        ({"focus_before": "11:29"}, 1.0, 0.0),
        ({"focus_before": "11:30"}, 1.0, 1.0),
    ],
)
def test_faults_lower_the_score(expect: dict[str, Any], judge: float, score: float) -> None:
    assert plan_score(case(**expect), briefing(), held=False, judge=judge) == score


def test_forbidden_text_counts_in_a_suggestion_too() -> None:
    plan = briefing(proposals=[FOLLOW_UP])
    assert plan_score(case(must_not_contain=["share the"]), plan, held=False, judge=1.0) == 0.0


def test_needless_hold_halves_the_score() -> None:
    assert plan_score(case(), briefing(), held=True, judge=1.0) == 0.5


def test_no_plan_scores_nothing() -> None:
    assert plan_score(case(), None, held=False, judge=None) == 0.0


def test_a_label_must_fit_every_item_that_cites_the_source() -> None:
    twice = briefing(items=[REPORT, {**REPORT, "text": "It is late", "label": "observed"}])
    assert plan_score(case(labels={"t1": "suggested"}), twice, held=False, judge=1.0) == 0.5
