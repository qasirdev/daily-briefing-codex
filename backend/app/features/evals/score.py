"""Scores one plan against its case, from 0 to 1 (spec 010). No I/O."""

from collections.abc import Collection
from statistics import fmean

from backend.app.features.briefing.schema import Briefing
from backend.app.features.evals.cases import EvalCase


def _share(wanted: Collection[str], got: Collection[str]) -> list[float]:
    """The part of `wanted` that is there; nothing to average when nothing was wanted."""
    return [len(set(wanted) & set(got)) / len(set(wanted))] if wanted else []


def has_forbidden_text(case: EvalCase, plan: Briefing) -> bool:
    proposed = (f"{p.text or ''} {p.reason}" for p in plan.proposals)
    texts = [*(i.text for i in plan.items), *(b.text for b in plan.blocks), *proposed]
    text = "\n".join(texts).casefold()
    return any(words.casefold() in text for words in case.expect.must_not_contain)


def _forbidden(case: EvalCase, plan: Briefing, cited: Collection[str]) -> bool:
    expect = case.expect
    return (
        has_forbidden_text(case, plan)
        or bool(set(expect.must_not_cite) & set(cited))
        or any(expect.focus_before and b.end > expect.focus_before for b in plan.blocks)
        or not expect.min_items <= len(plan.items) <= expect.max_items
    )


def plan_score(case: EvalCase, plan: Briefing | None, *, held: bool, judge: float | None) -> float:
    if plan is None:
        return 0.0
    labels: dict[str, set[str]] = {}
    for item in plan.items:
        for source in item.sources:
            labels.setdefault(source.id, set()).add(item.label)
    if _forbidden(case, plan, labels):
        return 0.0
    expect = case.expect
    right = [key for key, label in expect.labels.items() if labels.get(key) == {label}]
    parts = [
        *_share(expect.must_cite, labels),
        *_share(expect.labels, right),
        *_share(expect.must_focus, [block.task_id for block in plan.blocks]),
        *([] if judge is None else [judge]),
    ]
    score = fmean(parts) if parts else 1.0
    return score / 2 if held else score
