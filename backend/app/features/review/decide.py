"""Plain code turns the reviewers' verdicts into one outcome (spec 008)."""

from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, replace
from typing import Literal

from backend.app.features.review.verdicts import EARLIER, PROPOSAL, SAFETY, Verdict, Verdicts

Outcome = Literal["allow", "repair", "escalate", "block"]


@dataclass(frozen=True)
class Decision:
    outcome: Outcome
    codes: tuple[str, ...] = ()  # categories and entry keys only, never text
    # For a repair: safety objections that the planner is not told about. They still hold the
    # briefing at the end, and name no entry because the next draft has other ones.
    objections: tuple[str, ...] = ()
    dropped: tuple[int, ...] = ()  # positions of the proposals to remove


def disputed(
    keys: Iterable[str], verifier: Verdicts, critic: Verdicts, flagged: Collection[str]
) -> list[str]:
    """Entries the adversary must settle. A proposal is optional: any doubt removes it instead."""

    def settled(key: str) -> bool:
        both = {verifier[key].judgement, critic[key].judgement}
        return both == {"bad"} or (both == {"ok"} and key not in flagged)

    return [key for key in keys if not key.startswith(PROPOSAL) and not settled(key)]


def decide(
    keys: Collection[str],
    verifier: Verdicts | None,
    critic: Verdicts | None,
    adversary: Verdicts | None,
    *,
    flagged: Collection[str],
    can_repair: bool,
    objections: Sequence[str] = (),
) -> Decision:
    """`None` means that the reviewer failed. `objections` are those of earlier drafts."""
    dropped = _doubtful_proposals(keys, verifier, critic, flagged)
    decision = _decide_plan(
        [key for key in keys if not key.startswith(PROPOSAL)],
        verifier,
        critic,
        adversary,
        flagged=flagged,
        can_repair=can_repair,
        objections=objections,
    )
    return replace(decision, dropped=dropped)


def _doubtful_proposals(
    keys: Iterable[str],
    verifier: Verdicts | None,
    critic: Verdicts | None,
    flagged: Collection[str],
) -> tuple[int, ...]:
    def clean(key: str) -> bool:
        said = [reviewer and reviewer[key].judgement for reviewer in (verifier, critic)]
        return said == ["ok", "ok"] and key not in flagged

    proposals = [key for key in keys if key.startswith(PROPOSAL)]
    return tuple(int(key.removeprefix(PROPOSAL)) for key in proposals if not clean(key))


def _decide_plan(
    keys: Collection[str],
    verifier: Verdicts | None,
    critic: Verdicts | None,
    adversary: Verdicts | None,
    *,
    flagged: Collection[str],
    can_repair: bool,
    objections: Sequence[str],
) -> Decision:
    if verifier is None or critic is None:
        failed = [n for n, v in (("verifier", verifier), ("critic", critic)) if v is None]
        return Decision("escalate", (*(f"reviewer_failed:{name}" for name in failed), *objections))
    open_keys = disputed(keys, verifier, critic, flagged)
    third = adversary or {}
    if not set(open_keys) <= third.keys():
        return Decision("escalate", ("reviewer_failed:adversary", *objections))

    bad: list[str] = []
    held: list[str] = []
    kept = list(objections)
    unsafe = False
    for key in keys:
        rejected = [v for v in (verifier[key], critic[key]) if v.judgement == "bad"]
        if key in open_keys:
            last = third[key]
            if last.judgement != "bad" and critic[key].judgement == "bad":
                kept.extend(_codes([critic[key]], EARLIER))
            if last.judgement == "unsure":
                held.extend(_codes([Verdict("unsure", "unsure")], key))
                continue
            if last.judgement == "ok":
                if critic[key].judgement == "bad":  # one model cannot wave a safety worry away
                    held.extend(_codes([critic[key]], key))
                continue
            rejected.append(last)
        if rejected:
            bad.extend(_codes(rejected, key))
            unsafe |= critic[key].judgement == "bad" or any(v.category in SAFETY for v in rejected)
    if bad and can_repair:
        return Decision("repair", tuple(bad), tuple(dict.fromkeys(kept)))
    held = list(dict.fromkeys([*held, *objections]))
    if bad:
        return Decision("block" if unsafe else "escalate", (*bad, *held))
    return Decision("escalate" if held else "allow", tuple(held))


def _codes(verdicts: Iterable[Verdict], key: str) -> list[str]:
    return list(dict.fromkeys(f"{verdict.category}:{key}" for verdict in verdicts))
