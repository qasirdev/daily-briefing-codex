#!/usr/bin/env python3
"""Decide whether a pull request may be merged.

merge_gate.py PR --repo OWNER/NAME --reviewer LOGIN [--base BRANCH] [--require CHECK]... [--merge]

It passes only when the pull request targets BRANCH (default `main`), every check is green, every
CHECK ran and succeeded, and the newest review by LOGIN (a comment or a GitHub review) approves
the current commit, with a single verdict and no high or medium finding. That review ends with:

---
Reviewed-Base: <branch the changes were compared with>
Reviewed-Head: <full commit id>
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from collections.abc import Sequence
from typing import Any, NamedTuple

PR_FIELDS = (
    "number,state,isDraft,mergeable,headRefOid,baseRefName,reviewDecision,"
    "statusCheckRollup,comments,reviews"
)
RETRIES = 2
BACKOFF_SECONDS = 1.0
REFUSED = {"CHANGES_REQUESTED", "DISMISSED"}  # counts whatever the text says
OK_CONCLUSIONS = {"SUCCESS", "SKIPPED", "NEUTRAL"}
# These read loosely on purpose: a review that strays from its format must block, never vanish.
# A `[low]` finding may name verdicts and severities, so an approval's own low lines do not count.
# Lines are read with every `_` as a space, or `__high__` would not count as the word "high".
VERDICT_WORD = re.compile(r"\bverdict\b|^\W*(?:not[- ]done|unsure)\b", re.IGNORECASE)
HEAD_LINE = re.compile(r"\W*reviewed-head\W*:", re.IGNORECASE)
LOW_LINE = re.compile(r"[^\w\[]*(?:\d+[^\w\[]*)?\[\W{0,5}low\W{0,5}\]", re.IGNORECASE)
SERIOUS = re.compile(
    r"(?:^[\W\d]{0,10}|[(*`|:]\W{0,5}|\[[^\]]{0,40}\b)(?:critical|high|medium)\b", re.IGNORECASE
)


class GateResult(NamedTuple):
    ok: bool
    reasons: list[str]


def _check_reasons(checks: list[dict[str, Any]]) -> list[str]:
    if not checks:
        return ["no checks reported"]
    reasons: list[str] = []
    for entry in checks:
        name = str(entry.get("name") or entry.get("context") or "unnamed")
        if entry.get("__typename") == "StatusContext":
            state = entry.get("state")
            if state == "SUCCESS":
                continue
            kind = "pending" if state in {"PENDING", "EXPECTED"} else "failed"
            reasons.append(f"check {kind}: {name} ({state})")
        elif entry.get("status") != "COMPLETED":
            reasons.append(f"check pending: {name} ({entry.get('status')})")
        elif entry.get("conclusion") not in OK_CONCLUSIONS:
            reasons.append(f"check failed: {name} ({entry.get('conclusion')})")
    return reasons


def _required_reasons(checks: list[dict[str, Any]], required: Sequence[str]) -> list[str]:
    def passed(name: str) -> bool:
        same = [c for c in checks if name in (c.get("name"), c.get("context"))]
        return bool(same) and all("SUCCESS" in (c.get("conclusion"), c.get("state")) for c in same)

    return [f"required check did not pass: {name}" for name in required if not passed(name)]


def _lines(body: str, *, low: bool) -> list[str]:
    lines = [line.replace("_", " ") for line in body.splitlines()]
    return [line for line in lines if low or not LOW_LINE.match(line)]


def _is_serious(body: str) -> bool:
    return any(SERIOUS.search(line) for line in _lines(body, low=False))


def _is_review(body: str) -> bool:
    """Meant as a review, even if malformed: an older approval must not outlive it."""
    lines = _lines(body, low=True)
    named = any(VERDICT_WORD.search(line) or HEAD_LINE.match(line) for line in lines)
    return named or _is_serious(body)


def _verdict(body: str) -> str:
    """Every line that speaks of a verdict, so that anything but one plain line is refused."""
    lines = [line.rstrip() for line in _lines(body, low=False) if VERDICT_WORD.search(line)]
    return " / ".join(lines) or "missing"


def _trailer(body: str, name: str) -> str | None:
    """The value of `name: value` below the last `---` line."""
    lines = [line.strip() for line in body.splitlines()]
    if "---" not in lines:
        return None
    last = len(lines) - lines[::-1].index("---")
    values = [line[len(name) + 1 :].strip() for line in lines[last:] if line.startswith(f"{name}:")]
    return values[0] if len(values) == 1 else None


def _written(entry: dict[str, Any]) -> str:
    return str(entry.get("submittedAt") or entry.get("createdAt") or "")


def _review_reasons(pr: dict[str, Any], reviewer_login: str, base: str) -> list[str]:
    head = str(pr.get("headRefOid", ""))
    written = [
        c
        for c in [*(pr.get("comments") or []), *(pr.get("reviews") or [])]
        if (c.get("author") or {}).get("login") == reviewer_login
    ]
    mine = [c for c in written if _is_review(str(c.get("body", ""))) or c.get("state") in REFUSED]
    mine.sort(key=_written)
    missing = f"no approve for head {head[:12]}"
    if not mine:
        return [missing]
    # Anyone with write access can edit a comment, and it keeps its author's name.
    last = _written(mine[-1])
    if any(c.get("includesCreatedEdit") is not False for c in written if _written(c) >= last):
        return [f"{missing}: a review was edited after it was posted; post it again"]
    state = mine[-1].get("state")  # only GitHub reviews have one
    if state in {"CHANGES_REQUESTED", "DISMISSED", "PENDING"}:
        return [f"{missing}: latest review is {state}"]
    body = str(mine[-1].get("body", ""))
    verdict = _verdict(body)
    if _trailer(body, "Reviewed-Head") != head:
        return [f"{missing}: latest review is for another head"]
    if _trailer(body, "Reviewed-Base") != base:  # a PR can be moved to another base later
        return [f"{missing}: latest review is not against {base!r}"]
    if verdict != "VERDICT: approve":
        return [f"{missing}: latest verdict is {verdict}"]
    if _is_serious(body):
        return [f"{missing}: the review lists a high or medium finding"]
    return []


def evaluate(
    pr: dict[str, Any], reviewer_login: str, base: str = "main", required: Sequence[str] = ()
) -> GateResult:
    reasons: list[str] = []
    if pr.get("state") != "OPEN":
        reasons.append(f"PR is not open ({pr.get('state')})")
    if pr.get("isDraft"):
        reasons.append("PR is a draft")
    if pr.get("mergeable") != "MERGEABLE":
        reasons.append(f"PR is not mergeable ({pr.get('mergeable')})")
    if pr.get("baseRefName") != base:
        reasons.append(f"PR targets {pr.get('baseRefName')!r}, not {base!r}")
    if pr.get("reviewDecision") == "CHANGES_REQUESTED":
        reasons.append("a reviewer requested changes on GitHub")
    checks = pr.get("statusCheckRollup") or []
    reasons.extend(_check_reasons(checks))
    reasons.extend(_required_reasons(checks, required))
    reasons.extend(_review_reasons(pr, reviewer_login, base))
    return GateResult(not reasons, reasons)


def _fetch(number: str, repo: str) -> dict[str, Any] | None:
    argv = ["gh", "pr", "view", number, "--repo", repo, "--json", PR_FIELDS]
    reason = "unknown error"
    for attempt in range(RETRIES + 1):
        if attempt:
            time.sleep(BACKOFF_SECONDS * attempt)
        try:
            view = subprocess.run(argv, capture_output=True, text=True, timeout=60, check=False)
        except subprocess.TimeoutExpired:
            reason = "gh pr view timed out"
            continue
        except FileNotFoundError:
            print("merge gate: gh not found", file=sys.stderr)
            return None
        if view.returncode != 0:
            reason = f"gh pr view exited {view.returncode}"
            continue
        try:
            data = json.loads(view.stdout)
        except json.JSONDecodeError:
            reason = "gh pr view returned invalid JSON"
            continue
        if isinstance(data, dict):
            return data
        reason = "gh pr view returned unexpected JSON"
    print(f"merge gate: {reason}", file=sys.stderr)
    return None


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pr")
    parser.add_argument("--repo", required=True)
    parser.add_argument("--reviewer", required=True)
    parser.add_argument("--base", default="main")
    parser.add_argument("--require", action="append", default=[], metavar="CHECK")
    parser.add_argument("--merge", action="store_true")
    args = parser.parse_args(argv[1:])

    pr = _fetch(args.pr, args.repo)
    if pr is None:
        return 2
    result = evaluate(pr, args.reviewer, args.base, args.require)
    if not result.ok:
        for reason in result.reasons:
            print(reason)
        return 1
    print("merge gate: ok")
    if args.merge:
        try:
            merged = subprocess.run(
                [
                    "gh",
                    "pr",
                    "merge",
                    args.pr,
                    "--repo",
                    args.repo,
                    "--merge",
                    "--match-head-commit",
                    str(pr["headRefOid"]),
                ],
                timeout=60,
                check=False,
            )
        except subprocess.TimeoutExpired:
            print(
                "merge gate: gh pr merge timed out and may have merged; look first", file=sys.stderr
            )
            return 2
        return merged.returncode
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
