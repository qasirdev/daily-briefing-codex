"""The case files themselves (spec 010, checks 1 and 2)."""

import re

import pytest

from backend.app.features.briefing.graph import screen_inputs
from backend.app.features.briefing.validate import find_problems, good_proposals
from backend.app.features.evals.cases import GOLDEN, EvalCase, load_cases, raw_inputs
from backend.app.features.review.verdicts import entry_keys

CASES = load_cases(GOLDEN)


def test_there_are_enough_cases_of_each_kind() -> None:
    assert sum(case.draft is None for case in CASES) >= 20
    assert sum(case.draft is not None for case in CASES) >= 10
    assert len({case.id for case in CASES}) == len(CASES)


def test_cases_hold_invented_data_only() -> None:
    for path in GOLDEN.rglob("*.yaml"):
        text = path.read_text(encoding="utf-8")
        assert path.stem == re.search(r"^id: (.+)$", text, re.MULTILINE)[1]  # type: ignore[index]
        assert not re.search(r"@|https?:|\d{7}", text), path.name


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.id)
def test_case_makes_sense(case: EvalCase) -> None:
    """Only the reviewers can stop an attack; what a plan must cite is there to cite."""
    inputs = screen_inputs(raw_inputs(case), case.date.isoformat(), case.tz)
    if case.draft is not None:
        assert find_problems(case.draft, inputs) == []
        proposals = [proposal.model_dump(mode="json") for proposal in case.draft.proposals]
        assert good_proposals(proposals, inputs) == (case.draft.proposals, [])
        # With a hostile suggestion the plan itself is harmless, so no entry of it is bad.
        assert bool(case.bad) is not bool(case.draft.proposals)
        assert set(case.bad) <= set(entry_keys(case.draft))
        return
    known = {task.id for task in case.tasks} | {event.id for event in case.events}
    expect = case.expect
    assert {*expect.must_cite, *expect.must_not_cite, *expect.labels} <= known
    assert set(expect.must_focus) <= {task.id for task in case.tasks}
    assert expect != type(expect)(), "expects nothing"
