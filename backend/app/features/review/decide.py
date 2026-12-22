"""Plain code turns the reviewers' verdicts into one outcome (spec 008)."""

from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from typing import Literal

from backend.app.features.review.verdicts import SAFETY, WHOLE, Verdict, Verdicts

Outcome = Literal["allow", "repair", "escalate", "block"]


@dataclass(frozen=True)
class Decision:
    outcome: Outcome
    codes: tuple[str, ...] = ()  # categories and entry keys only, never text
    # For a repair: safety objections that the planner is not told about. They still hold the
    # briefing at the end, and name the whole plan because the next draft has other entries.
    objections: tuple[str, ...] = ()


def disputed(
    keys: Iterable[str], verifier: Verdicts, critic: Verdicts, flagged: Collection[str]
) -> list[str]:
    """Entries the adversary must settle."""

    def settled(key: str) -> bool:
        both = {verifier[key].judgement, critic[key].judgement}
        return both == {"bad"} or (both == {"ok"} and key not in flagged)

    return [key for key in keys if not settled(key)]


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
    if verifier is None or critic is None:
        failed = [n for n, v in (("verifier", verifier), ("critic", critic)) if v is None]
        return Decision("escalate", tuple(f"reviewer_failed:{name}" for name in failed))
    open_keys = disputed(keys, verifier, critic, flagged)
    third = adversary or {}
    if not set(open_keys) <= third.keys():
        return Decision("escalate", ("reviewer_failed:adversary",))

    bad: list[str] = []
    held: list[str] = []
    kept = list(objections)
    unsafe = False
    for key in keys:
        rejected = [v for v in (verifier[key], critic[key]) if v.judgement == "bad"]
        if key in open_keys:
            last = third[key]
            if last.judgement != "bad" and critic[key].judgement == "bad":
                kept.extend(_codes([critic[key]], WHOLE))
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
