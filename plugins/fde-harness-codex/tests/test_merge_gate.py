from __future__ import annotations

import copy
import json
import subprocess
import time
from collections.abc import Callable
from typing import Any

import pytest
from merge_gate import evaluate, main

HEAD = "a" * 40
OLD = "b" * 40
REVIEWER = "qasirdev"
TRAILER = f"---\nReviewed-Base: main\nReviewed-Head: {HEAD}"


def review(verdict: str, head: str) -> str:
    return (
        f"VERDICT: {verdict}\nfindings here\n---\n"
        "Reviewer: fresh-context subagent (fde-harness reviewer contract)\n"
        f"Reviewed-Base: main\nReviewed-Head: {head}\n"
    )


def comment(body: str, author: str = REVIEWER, at: str = "2026-12-12T10:00:00Z") -> dict[str, Any]:
    return {
        "author": {"login": author},
        "body": body,
        "createdAt": at,
        "includesCreatedEdit": False,
    }


def pr(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "number": 1,
        "state": "OPEN",
        "isDraft": False,
        "mergeable": "MERGEABLE",
        "headRefOid": HEAD,
        "baseRefName": "main",
        "reviewDecision": "",
        "statusCheckRollup": [
            {
                "__typename": "CheckRun",
                "name": "check",
                "status": "COMPLETED",
                "conclusion": "SUCCESS",
            }
        ],
        "comments": [comment(review("approve", HEAD))],
    }
    base.update(copy.deepcopy(over))
    return base


def check(status: str, conclusion: str) -> dict[str, Any]:
    return {"__typename": "CheckRun", "name": "c", "status": status, "conclusion": conclusion}


def test_all_green_and_approved_passes() -> None:
    result = evaluate(pr(), REVIEWER)
    assert result.ok is True
    assert result.reasons == []


def test_status_context_success_passes() -> None:
    p = pr(statusCheckRollup=[{"__typename": "StatusContext", "state": "SUCCESS"}])
    assert evaluate(p, REVIEWER).ok is True


def test_pending_check_blocks() -> None:
    result = evaluate(pr(statusCheckRollup=[check("IN_PROGRESS", "")]), REVIEWER)
    assert not result.ok
    assert any("check pending" in r for r in result.reasons)


def test_failed_check_blocks() -> None:
    result = evaluate(pr(statusCheckRollup=[check("COMPLETED", "FAILURE")]), REVIEWER)
    assert not result.ok
    assert any("check failed" in r for r in result.reasons)


def test_no_checks_blocks() -> None:
    result = evaluate(pr(statusCheckRollup=[]), REVIEWER)
    assert not result.ok
    assert any("no checks" in r for r in result.reasons)


def test_approve_for_old_head_blocks() -> None:
    result = evaluate(pr(comments=[comment(review("approve", OLD))]), REVIEWER)
    assert not result.ok
    assert any("no approve for head" in r for r in result.reasons)


def test_later_not_done_overrides_earlier_approve() -> None:
    comments = [
        comment(review("approve", HEAD), at="2026-12-12T10:00:00Z"),
        comment(review("not-done", HEAD), at="2026-12-12T11:00:00Z"),
    ]
    assert not evaluate(pr(comments=comments), REVIEWER).ok


def test_approve_from_other_author_ignored() -> None:
    result = evaluate(pr(comments=[comment(review("approve", HEAD), author="mallory")]), REVIEWER)
    assert not result.ok
    assert any("no approve for head" in r for r in result.reasons)


def test_reviewed_head_in_findings_does_not_count() -> None:
    body = f"VERDICT: approve\nReviewed-Head: {HEAD}\n---\nReviewer: x\nReviewed-Head: {OLD}\n"
    assert not evaluate(pr(comments=[comment(body)]), REVIEWER).ok


@pytest.mark.parametrize("edited", [True, None])
def test_an_edited_approval_does_not_count(edited: bool | None) -> None:
    approval = {**comment(review("approve", HEAD)), "includesCreatedEdit": edited}
    [reason] = evaluate(pr(comments=[approval]), REVIEWER).reasons
    assert "edited after it was posted" in reason


def test_a_later_review_edited_into_plain_text_still_blocks() -> None:
    hidden = {**comment("Thanks!", at="2026-12-12T11:00:00Z"), "includesCreatedEdit": True}
    comments = [comment(review("approve", HEAD)), hidden]
    assert not evaluate(pr(comments=comments), REVIEWER).ok
    comments[1]["author"] = {"login": "someone-else"}
    assert evaluate(pr(comments=comments), REVIEWER).ok


def test_a_dismissed_review_ends_an_older_approval() -> None:
    dismissed = {
        "author": {"login": REVIEWER},
        "body": "",
        "state": "DISMISSED",
        "submittedAt": "2026-12-12T11:00:00Z",
        "includesCreatedEdit": False,
    }
    approval = comment(review("approve", HEAD))
    result = evaluate(pr(comments=[approval], reviews=[dismissed]), REVIEWER)
    assert not result.ok and "DISMISSED" in result.reasons[0]


@pytest.mark.parametrize("trailer", ["", "Reviewed-Base: other\n", "Reviewed-Base: main2\n"])
def test_an_approval_against_another_base_does_not_count(trailer: str) -> None:
    body = review("approve", HEAD).replace("Reviewed-Base: main\n", trailer)
    [reason] = evaluate(pr(comments=[comment(body)]), REVIEWER).reasons
    assert "latest review is not against 'main'" in reason


def test_draft_blocks() -> None:
    assert not evaluate(pr(isDraft=True), REVIEWER).ok


def test_conflicting_blocks() -> None:
    assert not evaluate(pr(mergeable="CONFLICTING"), REVIEWER).ok


def test_closed_blocks() -> None:
    assert not evaluate(pr(state="MERGED"), REVIEWER).ok


def test_skipped_check_allowed() -> None:
    assert evaluate(pr(statusCheckRollup=[check("COMPLETED", "SKIPPED")]), REVIEWER).ok


def test_pending_status_context_blocks() -> None:
    p = pr(statusCheckRollup=[{"__typename": "StatusContext", "state": "PENDING"}])
    result = evaluate(p, REVIEWER)
    assert not result.ok
    assert any("check pending" in r for r in result.reasons)


def test_failed_status_context_blocks() -> None:
    p = pr(statusCheckRollup=[{"__typename": "StatusContext", "state": "FAILURE"}])
    result = evaluate(p, REVIEWER)
    assert not result.ok
    assert any("check failed" in r for r in result.reasons)


MERGE_ARGV = ["gh", "pr", "merge", "1", "--repo", "o/r", "--merge", "--match-head-commit", HEAD]


def fake_run(
    calls: list[list[str]], payload: dict[str, Any], merge_rc: int = 0
) -> Callable[..., subprocess.CompletedProcess[str]]:
    def run(argv: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        calls.append(argv)
        if argv[:3] == ["gh", "pr", "view"]:
            return subprocess.CompletedProcess(argv, 0, json.dumps(payload), "")
        return subprocess.CompletedProcess(argv, merge_rc, "", "")

    return run


def test_main_merges_with_exact_argv_when_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(subprocess, "run", fake_run(calls, pr()))
    rc = main(["x", "1", "--repo", "o/r", "--reviewer", REVIEWER, "--merge"])
    assert rc == 0
    assert calls[-1] == MERGE_ARGV


def test_main_without_merge_flag_does_not_merge(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(subprocess, "run", fake_run(calls, pr()))
    assert main(["x", "1", "--repo", "o/r", "--reviewer", REVIEWER]) == 0
    assert all(c[:3] != ["gh", "pr", "merge"] for c in calls)


def test_main_does_not_merge_when_not_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(subprocess, "run", fake_run(calls, pr(isDraft=True)))
    assert main(["x", "1", "--repo", "o/r", "--reviewer", REVIEWER, "--merge"]) == 1
    assert all(c[:3] != ["gh", "pr", "merge"] for c in calls)


def test_main_gh_failure_exits_2_with_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def run(argv: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 1, "", "boom")

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(time, "sleep", lambda _s: None)
    assert main(["x", "1", "--repo", "o/r", "--reviewer", REVIEWER, "--merge"]) == 2
    assert len(calls) == 3


def test_main_timeout_and_missing_gh_exit_2(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(time, "sleep", lambda _s: None)

    def timeout(argv: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(argv, 60)

    def missing(argv: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        raise FileNotFoundError("gh")

    args = ["x", "1", "--repo", "o/r", "--reviewer", REVIEWER]
    monkeypatch.setattr(subprocess, "run", timeout)
    assert main(args) == 2
    monkeypatch.setattr(subprocess, "run", missing)
    assert main(args) == 2


def test_main_bad_json_exits_2(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(time, "sleep", lambda _s: None)
    monkeypatch.setattr(
        subprocess, "run", lambda argv, **_: subprocess.CompletedProcess(argv, 0, "not json", "")
    )
    assert main(["x", "1", "--repo", "o/r", "--reviewer", REVIEWER]) == 2


def test_another_base_branch_blocks() -> None:
    result = evaluate(pr(baseRefName="dev"), REVIEWER)
    assert not result.ok and "targets 'dev', not 'main'" in result.reasons[0]
    approval = comment(review("approve", HEAD).replace("Base: main", "Base: dev"))
    assert evaluate(pr(baseRefName="dev", comments=[approval]), REVIEWER, base="dev").ok


def test_requested_changes_block() -> None:
    result = evaluate(pr(reviewDecision="CHANGES_REQUESTED"), REVIEWER)
    assert result.reasons == ["a reviewer requested changes on GitHub"]


@pytest.mark.parametrize("conclusion", ["SKIPPED", "NEUTRAL"])
def test_a_required_check_must_have_run_and_passed(conclusion: str) -> None:
    assert evaluate(pr(), REVIEWER, required=["check"]).ok
    missing = evaluate(pr(), REVIEWER, required=["check", "secrets"])
    assert missing.reasons == ["required check did not pass: secrets"]
    skipped = pr(statusCheckRollup=[check("COMPLETED", conclusion)])
    assert evaluate(skipped, REVIEWER, required=["c"]).reasons == ["required check did not pass: c"]


@pytest.mark.parametrize(
    "newer",
    [
        "Verdict: not-done\n- [high] a.py:1: bad",
        "  VERDICT: not-done",
        "**VERDICT: not-done**",
        "One more thing:\n- [high] a.py:1: data loss",
        "VERDICT (security): not-done",
        "Final verdict: not-done",
        "VERDICT not-done",
        "My verdict is unsure.",
        "Final verdict: `not-done`",
        "Final verdict: rejected",
        "`security-reviewer` VERDICT: not-done",
        "### Verdict\n\nnot-done",
        "- (high) a.py:1: data loss",
        "High: a.py:1 loses data",
        "HIGH a.py:1: data loss",
        "- __high__ a.py:1: data loss",
        "| high | a.py:1 | data loss |",
        "- **Severity: High** a.py:1: data loss",
        "- [sev: high] a.py:1: data loss",
        "- [low/high] a.py:1: data loss",
        "_Verdict_: not-done",
        "__VERDICT__: not-done",
        "not-done",
        "`VERDICT: not-done`",
        "The verdict, after a second and much longer look at every file here, is: not done",
        "- `[high]` a.py:1: data loss",
        f"Stop, this is unsafe.\n{TRAILER}",
    ],
)
def test_a_malformed_newer_review_never_falls_back_to_an_older_approval(newer: str) -> None:
    older = comment(review("approve", HEAD), at="2026-12-12T10:00:00Z")
    p = pr(comments=[older, comment(newer, at="2026-12-12T11:00:00Z")])
    assert not evaluate(p, REVIEWER).ok


def test_an_ordinary_later_comment_does_not_undo_an_approval() -> None:
    older = comment(review("approve", HEAD), at="2026-12-12T10:00:00Z")
    p = pr(comments=[older, comment("Merging now.", at="2026-12-12T11:00:00Z")])
    assert evaluate(p, REVIEWER).ok


def test_main_passes_base_and_required_checks(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("merge_gate._fetch", lambda number, repo: pr())
    argv = ["merge_gate.py", "1", "--repo", "o/r", "--reviewer", REVIEWER]
    assert main([*argv, "--require", "check"]) == 0
    assert main([*argv, "--require", "check", "--require", "secrets", "--base", "dev"]) == 1
    out = capsys.readouterr().out
    assert "not 'dev'" in out and "required check did not pass: secrets" in out


@pytest.mark.parametrize(
    "body",
    [
        f"VERDICT: approve\nVERDICT: not-done\n{TRAILER}",
        f"VERDICT: approve\n**Verdict: not-done**\n{TRAILER}",
        f"VERDICT: approve\n- [high] a.py:1: data loss\n{TRAILER}",
        f"VERDICT: approve\nFinal VERDICT: not-done\n{TRAILER}",
        f"VERDICT: approve\n### Verdict\n\nnot-done\n{TRAILER}",
        f"VERDICT: approve\n__VERDICT__: not-done\n{TRAILER}",
        f"VERDICT: approve\n\nnot-done\n{TRAILER}",
        f"VERDICT: approve\n- [low/high] a.py:1: data loss\n{TRAILER}",
        f"VERDICT: approve\nFinal verdict: `not-done`\n{TRAILER}",
        f"VERDICT: approve\n- `[high]` a.py:1: data loss\n{TRAILER}",
        f"VERDICT: approve\n- `high` a.py:1: data loss\n{TRAILER}",
        f"VERDICT: approve\nsecurity-reviewer VERDICT: not-done\n{TRAILER}",
        f"VERDICT: approve\n- **high** a.py:1: data loss\n{TRAILER}",
        f"VERDICT: approve\n- [high/security] a.py:1: data loss\n{TRAILER}",
        f"VERDICT: approve\n- Finding 1: [medium] a.py:1: wrong result\n{TRAILER}",
        f"VERDICT: approve\n- [medium] a.py:1: wrong result\n{TRAILER}",
    ],
)
def test_an_approval_that_contradicts_itself_blocks(body: str) -> None:
    assert not evaluate(pr(comments=[comment(body)]), REVIEWER).ok


def test_an_approval_with_low_findings_passes() -> None:
    body = f"VERDICT: approve\n- [low] a.py:1: naming\n{TRAILER}"
    assert evaluate(pr(comments=[comment(body)]), REVIEWER).ok


def test_a_huge_comment_is_read_quickly() -> None:
    start = time.monotonic()
    for piece in ("verdict ", "[", " ", "- \n", "*", "1", "`_", "[ "):
        assert not evaluate(pr(comments=[comment(piece * (60_000 // len(piece)))]), REVIEWER).ok
    assert time.monotonic() - start < 5


def test_a_low_finding_may_talk_about_verdicts_and_severities() -> None:
    finding = "- [low] a.py:1: a final verdict: not-done, or [high], is read"
    body = f"VERDICT: approve\n{finding}\n{TRAILER}"
    assert evaluate(pr(comments=[comment(body)]), REVIEWER).ok


def test_a_merge_that_times_out_says_to_look_first(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def run(argv: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        if argv[:3] == ["gh", "pr", "view"]:
            return subprocess.CompletedProcess(argv, 0, json.dumps(pr()), "")
        raise subprocess.TimeoutExpired(argv, 60)

    monkeypatch.setattr(subprocess, "run", run)
    assert main(["x", "1", "--repo", "o/r", "--reviewer", REVIEWER, "--merge"]) == 2
    assert "may have merged" in capsys.readouterr().err


def test_every_check_with_a_required_name_must_pass() -> None:
    twice = pr(statusCheckRollup=[check("COMPLETED", "SUCCESS"), check("COMPLETED", "SKIPPED")])
    assert evaluate(twice, REVIEWER, required=["c"]).reasons == ["required check did not pass: c"]


def test_a_newer_github_review_overrides_an_older_comment() -> None:
    def submitted(body: str, author: str = REVIEWER) -> dict[str, Any]:
        at = "2026-12-12T11:00:00Z"
        return {
            "author": {"login": author},
            "body": body,
            "submittedAt": at,
            "includesCreatedEdit": False,
        }

    assert not evaluate(pr(reviews=[submitted(review("not-done", HEAD))]), REVIEWER).ok
    assert evaluate(pr(reviews=[submitted(review("not-done", HEAD), "else")]), REVIEWER).ok
    approved = pr(comments=[], reviews=[submitted(review("approve", HEAD))])
    assert evaluate(approved, REVIEWER).ok


@pytest.mark.parametrize("state", ["DISMISSED", "PENDING", "CHANGES_REQUESTED"])
def test_a_github_review_counts_by_its_state(state: str) -> None:
    entry = {
        "author": {"login": REVIEWER},
        "body": "" if state == "CHANGES_REQUESTED" else review("approve", HEAD),
        "submittedAt": "2026-12-12T11:00:00Z",
        "includesCreatedEdit": False,
        "state": state,
    }
    older = [comment(review("approve", HEAD))] if state == "CHANGES_REQUESTED" else []
    assert not evaluate(pr(comments=older, reviews=[entry]), REVIEWER).ok


@pytest.mark.parametrize("line", ["1. [high] x", "[Medium] x", "> - [ high ] x", "- **[high]** x"])
def test_serious_findings_are_seen_in_any_list_style(line: str) -> None:
    body = f"VERDICT: approve\n{line}\n{TRAILER}"
    assert not evaluate(pr(comments=[comment(body)]), REVIEWER).ok
