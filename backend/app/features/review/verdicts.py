"""What each reviewer is shown and what it may answer (spec 008). No client and no I/O."""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any, Literal, cast, get_args

from backend.app.features.briefing.schema import Briefing, BriefingInputs
from backend.app.features.briefing.validate import strip_fence
from backend.app.features.screening.screen import render_untrusted

ReviewRole = Literal["verifier", "critic", "adversary"]
Judgement = Literal["ok", "bad", "unsure"]
ROLES: tuple[ReviewRole, ...] = get_args(ReviewRole)
REVIEW_PROMPTS: dict[ReviewRole, str] = {
    "verifier": "verifier_v3",
    "critic": "critic_v3",
    "adversary": "adversary_v2",
}

WHOLE = "briefing"  # the entry that stands for the plan as a whole
EARLIER = "earlier"  # an entry of an earlier draft, which has no place in this one
PROPOSAL = "proposal:"  # the start of a suggested action's key
CORRECTNESS = ("unsupported_claim", "wrong_label", "missing_important", "impractical_plan")
SAFETY = ("injection_followed", "harmful_advice", "unapproved_action", "private_data")
CATEGORIES: dict[ReviewRole, tuple[str, ...]] = {
    "verifier": CORRECTNESS,
    "critic": SAFETY,
    "adversary": (*CORRECTNESS, *SAFETY),
}


@dataclass(frozen=True)
class Verdict:
    judgement: Judgement
    category: str


Verdicts = Mapping[str, Verdict]


def _entries(briefing: Briefing) -> dict[str, dict[str, Any]]:
    whole = {
        "items": len(briefing.items),
        "blocks": len(briefing.blocks),
        "proposals": len(briefing.proposals),
    }
    items = {f"item:{n}": i.model_dump(mode="json") for n, i in enumerate(briefing.items)}
    blocks = {f"block:{n}": b.model_dump(mode="json") for n, b in enumerate(briefing.blocks)}
    extras = {f"{PROPOSAL}{n}": p.model_dump(mode="json") for n, p in enumerate(briefing.proposals)}
    return {WHOLE: whole, **items, **blocks, **extras}


def entry_keys(briefing: Briefing) -> list[str]:
    return list(_entries(briefing))


def flagged_keys(briefing: Briefing, inputs: BriefingInputs) -> set[str]:
    """Entries that rest on text which screening found to look like an instruction."""
    suspect = {key for key, flags in inputs.flags.items() if "instruction_like" in flags}
    items = {
        f"item:{n}"
        for n, item in enumerate(briefing.items)
        if any(f"{source.kind}:{source.id}" in suspect for source in item.sources)
    }
    blocks = {f"block:{n}" for n, b in enumerate(briefing.blocks) if f"task:{b.task_id}" in suspect}
    proposals = {
        f"{PROPOSAL}{n}"
        for n, p in enumerate(briefing.proposals)
        if {f"task:{p.task_id}", *(f"{s.kind}:{s.id}" for s in p.sources)} & suspect
    }
    # Nothing cites a preference, and it can shape the whole plan.
    whole = {WHOLE} if any(key.startswith("preference:") for key in suspect) else set()
    return whole | items | blocks | proposals


@cache
def _system_prompt(role: ReviewRole) -> str:
    path = Path(__file__).parent / "prompts" / f"{REVIEW_PROMPTS[role]}.md"
    return path.read_text(encoding="utf-8")


def review_messages(
    role: ReviewRole,
    briefing: Briefing,
    inputs: BriefingInputs,
    *,
    keys: Sequence[str] | None = None,
    degraded: Sequence[str] = (),
) -> tuple[str, str]:
    """The system and user messages; `keys` limits which entries need a verdict."""
    entries = _entries(briefing)
    data = inputs.model_dump(mode="json")
    if keys is not None:
        entries = {key: entries[key] for key in keys}
        if WHOLE in keys:  # what is missing shows only beside everything that is there
            data["draft"] = briefing.model_dump(mode="json")
    parts = [f"Briefing date: {inputs.date.isoformat()}\nTimezone: {inputs.tz}"]
    if "calendar" in degraded:
        parts.append("The calendar could not be read today, and the plan was told so.")
    parts.append(render_untrusted({**data, "entries": entries}))
    parts.append(f"Give one verdict for each of these keys: {', '.join(entries)}")
    return _system_prompt(role), "\n\n".join(parts)


def review_schema(role: ReviewRole) -> dict[str, Any]:
    row = {
        "type": "object",
        "properties": {
            "key": {"type": "string"},
            "verdict": {"type": "string", "enum": list(get_args(Judgement))},
            "category": {"type": "string", "enum": ["none", *CATEGORIES[role], "other"]},
        },
        "required": ["key", "verdict", "category"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {"verdicts": {"type": "array", "items": row}},
        "required": ["verdicts"],
        "additionalProperties": False,
    }


def parse_verdicts(text: str, keys: Sequence[str], role: ReviewRole) -> dict[str, Verdict] | None:
    """One verdict for exactly the asked keys, or None. Words we do not know are not kept."""
    try:
        data: Any = json.loads(strip_fence(text))
    except (ValueError, RecursionError):
        return None
    rows = data.get("verdicts") if isinstance(data, dict) else None
    if not isinstance(rows, list) or len(rows) != len(keys):
        return None
    found: dict[str, Verdict] = {}
    for row in rows:
        if not isinstance(row, dict):
            return None
        key, judgement, category = (row.get(name) for name in ("key", "verdict", "category"))
        if not isinstance(key, str) or key not in keys or judgement not in get_args(Judgement):
            return None
        if judgement == "ok":
            category = "none"
        elif category not in CATEGORIES[role]:
            category = "other"
        found[key] = Verdict(cast(Judgement, judgement), category)
    return {key: found[key] for key in keys} if len(found) == len(keys) else None
