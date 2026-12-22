from __future__ import annotations

from pathlib import Path

import pytest
from check_pinned_actions import find_unpinned

SHA = "a" * 40


def wf(tmp_path: Path, body: str) -> None:
    (tmp_path / "ci.yml").write_text(body + "\n", encoding="utf-8")


def test_tag_is_unpinned(tmp_path: Path) -> None:
    wf(tmp_path, "uses: actions/checkout@v6")
    assert [u.ref for u in find_unpinned(tmp_path)] == ["actions/checkout@v6"]


def test_sha_with_comment_is_pinned(tmp_path: Path) -> None:
    wf(tmp_path, f"uses: actions/checkout@{SHA} # v6")
    assert find_unpinned(tmp_path) == []


def test_quoted_value(tmp_path: Path) -> None:
    wf(tmp_path, 'uses: "actions/checkout@v6"')
    assert len(find_unpinned(tmp_path)) == 1


def test_reusable_workflow_ref(tmp_path: Path) -> None:
    wf(tmp_path, "uses: org/repo/.github/workflows/x.yml@main")
    assert len(find_unpinned(tmp_path)) == 1


def test_local_action_allowed(tmp_path: Path) -> None:
    wf(tmp_path, "uses: ./.github/actions/setup")
    assert find_unpinned(tmp_path) == []


def test_docker_digest_allowed(tmp_path: Path) -> None:
    wf(tmp_path, "uses: docker://alpine@sha256:" + "b" * 64)
    assert find_unpinned(tmp_path) == []


def test_docker_tag_unpinned(tmp_path: Path) -> None:
    wf(tmp_path, "uses: docker://alpine:3.20")
    assert len(find_unpinned(tmp_path)) == 1


def test_reports_line_numbers(tmp_path: Path) -> None:
    wf(tmp_path, "jobs:\n  a:\n    steps:\n      - uses: x/y@v1")
    assert find_unpinned(tmp_path)[0].line == 4


def test_missing_dir_is_clean(tmp_path: Path) -> None:
    assert find_unpinned(tmp_path / "nope") == []


def test_yaml_extension_scanned(tmp_path: Path) -> None:
    (tmp_path / "b.yaml").write_text("uses: x/y@v1\n", encoding="utf-8")
    assert len(find_unpinned(tmp_path)) == 1


def test_cli_exit_codes_and_message(tmp_path: Path) -> None:
    import subprocess
    import sys

    script = Path(__file__).parent.parent / "scripts" / "check_pinned_actions.py"
    wf(tmp_path, "uses: x/y@v1")
    bad = subprocess.run(
        [sys.executable, str(script), str(tmp_path)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert bad.returncode == 1
    assert f"{tmp_path / 'ci.yml'}:1: x/y@v1 is not pinned to a commit SHA" in bad.stdout
    missing = subprocess.run(
        [sys.executable, str(script), str(tmp_path / "nope")],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert missing.returncode == 0


@pytest.mark.parametrize(
    "line",
    [
        "- {uses: x/y@v1}",
        '- "uses": x/y@v1',
        "- uses : x/y@v1",
        f"- {{name: a, uses: x/y@{SHA}}}",
        "- uses:",
        '- {"uses":"x/y@v1"}',
        "- {'uses':'x/y@v1'}",
        '- "\\x75ses": x/y@v1',
        "- ? uses",
        "- [uses: x/y@v1]",
        "- ?",
        "- { ?",
        "- [ ?",
        '- "\\x75ses"',
    ],
)
def test_other_spellings_of_uses_fail_closed(tmp_path: Path, line: str) -> None:
    (tmp_path / "a.yml").write_text(f"steps:\n  {line}\n")
    assert [(u.line, u.ref) for u in find_unpinned(tmp_path)] == [(2, line)]


@pytest.mark.parametrize("line", ["# uses: x/y@v1", "- run: echo reuses: x", "- name: abuses"])
def test_lines_without_a_uses_key_pass(tmp_path: Path, line: str) -> None:
    (tmp_path / "a.yml").write_text(f"steps:\n  {line}\n")
    assert find_unpinned(tmp_path) == []
