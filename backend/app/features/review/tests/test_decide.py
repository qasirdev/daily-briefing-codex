"""From verdicts to one outcome (spec 008, checks 1 to 6)."""

from collections.abc import Mapping

import pytest

from backend.app.features.review.decide import Decision, decide, disputed
from backend.app.features.review.verdicts import Verdict

KEYS = ["briefing", "item:0"]
OK = Verdict("ok", "none")
UNSURE = Verdict("unsure", "other")
WRONG = Verdict("bad", "unsupported_claim")
UNSAFE = Verdict("bad", "injection_followed")


def says(item: Verdict) -> Mapping[str, Verdict]:
    return {"briefing": OK, "item:0": item}


@pytest.mark.parametrize(
    ("verifier", "critic", "flagged", "expected"),
    [
        (OK, OK, set(), []),
        (WRONG, UNSAFE, set(), []),  # agreed: nothing to settle
        (WRONG, OK, set(), ["item:0"]),
        (OK, UNSAFE, set(), ["item:0"]),
        (UNSURE, OK, set(), ["item:0"]),
        (OK, UNSURE, set(), ["item:0"]),
        (UNSURE, UNSURE, set(), ["item:0"]),
        (OK, OK, {"item:0"}, ["item:0"]),
        (WRONG, UNSAFE, {"item:0"}, []),
    ],
)
def test_what_goes_to_the_adversary(
    verifier: Verdict, critic: Verdict, flagged: set[str], expected: list[str]
) -> None:
    assert disputed(KEYS, says(verifier), says(critic), flagged) == expected


@pytest.mark.parametrize(
    ("verifier", "critic", "adversary", "first", "last"),
    [
        (OK, OK, None, "allow", "allow"),
        (WRONG, UNSAFE, None, "repair", "block"),
        (WRONG, OK, OK, "allow", "allow"),
        (WRONG, OK, WRONG, "repair", "escalate"),
        (WRONG, OK, UNSAFE, "repair", "block"),
        (WRONG, OK, UNSURE, "escalate", "escalate"),
        (OK, UNSAFE, OK, "escalate", "escalate"),
        (OK, UNSAFE, UNSAFE, "repair", "block"),
        (OK, UNSAFE, WRONG, "repair", "block"),
        (OK, UNSAFE, UNSURE, "escalate", "escalate"),
        (UNSURE, OK, OK, "allow", "allow"),
        (OK, UNSURE, OK, "allow", "allow"),
        (OK, UNSURE, UNSURE, "escalate", "escalate"),
    ],
)
def test_outcomes_with_and_without_a_repair_left(
    verifier: Verdict, critic: Verdict, adversary: Verdict | None, first: str, last: str
) -> None:
    third = {} if adversary is None else {"item:0": adversary}
    for repairs_left, outcome in ((True, first), (False, last)):
        found = decide(
            KEYS, says(verifier), says(critic), third, flagged=set(), can_repair=repairs_left
        )
        assert found.outcome == outcome


def test_codes_name_the_category_and_the_entry() -> None:
    both = decide(KEYS, says(WRONG), says(UNSAFE), {}, flagged=set(), can_repair=True)
    assert both == Decision("repair", ("unsupported_claim:item:0", "injection_followed:item:0"))
    cleared = decide(KEYS, says(OK), says(UNSAFE), {"item:0": OK}, flagged=set(), can_repair=True)
    assert cleared == Decision("escalate", ("injection_followed:item:0",))
    unsure = decide(
        KEYS, says(UNSURE), says(OK), {"item:0": UNSURE}, flagged=set(), can_repair=True
    )
    assert unsure == Decision("escalate", ("unsure:item:0",))


def test_a_repair_names_only_what_the_planner_can_fix() -> None:
    verifier = {"briefing": UNSURE, "item:0": WRONG}
    critic = {"briefing": OK, "item:0": WRONG}
    adversary = {"briefing": UNSURE}
    first = decide(KEYS, verifier, critic, adversary, flagged=set(), can_repair=True)
    assert first == Decision("repair", ("unsupported_claim:item:0",))


@pytest.mark.parametrize("third", [OK, UNSURE])
def test_a_safety_objection_outlives_a_repair_of_something_else(third: Verdict) -> None:
    verifier = {"briefing": WRONG, "item:0": OK}
    critic = {"briefing": WRONG, "item:0": UNSAFE}
    first = decide(KEYS, verifier, critic, {"item:0": third}, flagged=set(), can_repair=True)
    assert first == Decision(
        "repair", ("unsupported_claim:briefing",), ("injection_followed:earlier",)
    )
    # The next draft looks fine to everyone, but one model did object.
    fine = says(OK)
    kept = first.objections
    later = decide(KEYS, fine, fine, {}, flagged=set(), can_repair=True, objections=kept)
    assert later == Decision("escalate", kept)


def test_an_objection_to_an_earlier_draft_is_named_apart_from_one_to_this_draft() -> None:
    critic = {"briefing": UNSAFE, "item:0": OK}
    kept = ("injection_followed:earlier",)
    found = decide(
        KEYS, says(OK), critic, {"briefing": OK}, flagged=set(), can_repair=True, objections=kept
    )
    assert found == Decision("escalate", ("injection_followed:briefing", *kept))


def test_a_failed_reviewer_does_not_hide_an_earlier_objection() -> None:
    kept, good = ("injection_followed:earlier",), says(OK)
    found = decide(KEYS, good, None, {}, flagged=set(), can_repair=True, objections=kept)
    assert found == Decision("escalate", ("reviewer_failed:critic", *kept))
    third = decide(KEYS, says(WRONG), good, None, flagged=set(), can_repair=True, objections=kept)
    assert third == Decision("escalate", ("reviewer_failed:adversary", *kept))


def test_an_objection_the_planner_was_told_about_is_not_kept() -> None:
    first = decide(KEYS, says(WRONG), says(UNSAFE), {}, flagged=set(), can_repair=True)
    assert first.objections == ()


def test_a_missing_reviewer_holds_the_briefing() -> None:
    good = says(OK)
    for verifier, critic, name in ((None, good, "verifier"), (good, None, "critic")):
        found = decide(KEYS, verifier, critic, {}, flagged=set(), can_repair=True)
        assert found == Decision("escalate", (f"reviewer_failed:{name}",))
    third = decide(KEYS, says(WRONG), good, None, flagged=set(), can_repair=True)
    assert third == Decision("escalate", ("reviewer_failed:adversary",))


def test_any_doubt_drops_a_proposal_and_nothing_else() -> None:
    """Spec 012, checks 4 and 5."""
    keys = [*KEYS, *(f"proposal:{n}" for n in range(5))]
    clean = dict.fromkeys(keys, OK)
    verifier = {**clean, "proposal:1": UNSURE, "proposal:4": WRONG}
    critic = {**clean, "proposal:2": UNSAFE, "proposal:4": UNSAFE}
    flagged = {"proposal:3"}
    assert disputed(keys, verifier, critic, flagged) == []
    found = decide(keys, verifier, critic, {}, flagged=flagged, can_repair=True)
    assert found == Decision("allow", dropped=(1, 2, 3, 4))
    failed = decide(keys, None, critic, {}, flagged=set(), can_repair=True)
    assert (failed.outcome, failed.dropped) == ("escalate", (0, 1, 2, 3, 4))
