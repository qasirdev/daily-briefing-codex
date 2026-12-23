"""The formatter runs on every file a Codex patch leaves behind."""

from __future__ import annotations

import io
import json
import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path

import hook_format_on_edit
import pytest
from hook_format_on_edit import commands_for, main

Result = tuple[int, str]


@pytest.fixture(autouse=True)
def fake_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hook_format_on_edit, "resolve_tool", lambda name, cwd, **_: f"/fake/{name}")
    monkeypatch.setenv("FDE_HARNESS_RUN_REPO_CODE", "1")


class Recorder:
    """Answers `git rev-parse` with `root` and formatter calls from `results`."""

    def __init__(self, root: Path | None, results: dict[str, Result] | None = None) -> None:
        self.root = root
        self.results = results or {}
        self.calls: list[list[str]] = []

    def __call__(
        self, argv: Sequence[str], cwd: Path, timeout: float
    ) -> subprocess.CompletedProcess[str]:
        args = list(argv)
        if args[0] == "git":
            code = 128 if self.root is None else 0
            return subprocess.CompletedProcess(args, code, f"{self.root or ''}\n", "")
        self.calls.append(args)
        code, out = self.results.get(args[1], (0, ""))
        return subprocess.CompletedProcess(args, code, out, "")


def event(cwd: Path, *lines: str, tool: str = "apply_patch") -> io.StringIO:
    command = "\n".join(["*** Begin Patch", *lines, "*** End Patch"])
    return io.StringIO(
        json.dumps({"tool_name": tool, "tool_input": {"command": command}, "cwd": str(cwd)})
    )


def make(cwd: Path, *names: str) -> list[str]:
    for name in names:
        (cwd / name).parent.mkdir(parents=True, exist_ok=True)
        (cwd / name).write_text("x = 1\n")
    return [str((cwd / name).resolve()) for name in names]


def test_commands_group_files_by_tool(tmp_path: Path) -> None:
    paths = [tmp_path / n for n in ("a.py", "b.py", "c.tsx", "d.md")]
    a, b, c = (str(p) for p in paths[:3])
    assert commands_for(paths, tmp_path) == [
        ["/fake/ruff", "format", a, b],
        ["/fake/ruff", "check", "--fix", a, b],
        ["/fake/prettier", "--write", c],
    ]


def test_missing_tools_skip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hook_format_on_edit, "resolve_tool", lambda name, cwd, **_: None)
    assert commands_for([tmp_path / "a.py", tmp_path / "b.ts"], tmp_path) == []


def test_every_surviving_file_in_a_patch_is_formatted(tmp_path: Path) -> None:
    kept = make(tmp_path, "my file.py", "moved.py", "é.py")
    runner = Recorder(tmp_path)
    stdin = event(
        tmp_path,
        "*** Add File: my file.py",
        "+x = 1",
        "*** Update File: old.py",
        "*** Move to: moved.py",
        "*** Update File: é.py",
        "*** Delete File: gone.py",
    )
    assert main(stdin, io.StringIO(), runner) == 0
    assert runner.calls[0] == ["/fake/ruff", "format", *kept]


def test_unfixable_lint_is_reported_back(tmp_path: Path) -> None:
    make(tmp_path, "a.py")
    err = io.StringIO()
    runner = Recorder(tmp_path, {"check": (1, "a.py:1 E999 bad")})
    assert main(event(tmp_path, "*** Update File: a.py"), err, runner) == 2
    assert "a.py:1 E999 bad" in err.getvalue()


def test_format_failure_still_lints(tmp_path: Path) -> None:
    make(tmp_path, "a.py")
    err = io.StringIO()
    runner = Recorder(tmp_path, {"format": (2, "")})
    assert main(event(tmp_path, "*** Update File: a.py"), err, runner) == 0
    assert [c[1] for c in runner.calls] == ["format", "check"] and err.getvalue()


def test_prettier_failure_does_not_block(tmp_path: Path) -> None:
    make(tmp_path, "a.json")
    err = io.StringIO()
    runner = Recorder(tmp_path, {"--write": (1, "")})
    assert main(event(tmp_path, "*** Update File: a.json"), err, runner) == 0
    assert err.getvalue()


@pytest.mark.parametrize("failure", [subprocess.TimeoutExpired("ruff", 30), OSError("nope")])
def test_tool_crash_does_not_block(tmp_path: Path, failure: Exception) -> None:
    make(tmp_path, "a.py")

    def boom(argv: Sequence[str], cwd: Path, timeout: float) -> subprocess.CompletedProcess[str]:
        raise failure

    err = io.StringIO()
    assert main(event(tmp_path, "*** Update File: a.py"), err, boom) == 0
    assert "skipped" in err.getvalue()


def test_files_outside_the_repo_are_left_alone(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    make(tmp_path, "outside.py")
    (repo / "link.py").symlink_to(tmp_path / "outside.py")
    runner = Recorder(repo)
    stdin = event(repo, "*** Update File: ../outside.py", "*** Update File: link.py")
    assert main(stdin, io.StringIO(), runner) == 0
    assert runner.calls == []


def test_tools_come_from_the_repo_root_when_started_in_a_subfolder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: set[Path] = set()

    def spy(name: str, cwd: Path, **_: bool) -> str:
        seen.add(cwd)
        return f"/fake/{name}"

    monkeypatch.setattr(hook_format_on_edit, "resolve_tool", spy)
    sub = tmp_path / "pkg"
    [path] = make(sub, "a.py")
    runner = Recorder(tmp_path)
    assert main(event(sub, "*** Update File: a.py"), io.StringIO(), runner) == 0
    assert seen == {tmp_path} and runner.calls[0][-1] == path


def test_other_events_do_nothing(tmp_path: Path) -> None:
    make(tmp_path, "a.py")
    runner = Recorder(tmp_path)
    assert main(io.StringIO("not json"), io.StringIO(), runner) == 0
    assert main(event(tmp_path, "*** Update File: a.py", tool="Bash"), io.StringIO(), runner) == 0
    assert runner.calls == []


def test_a_broken_linter_does_not_block(tmp_path: Path) -> None:
    # Ruff exits 1 for lint errors and 2 for its own failures, such as a bad configuration.
    make(tmp_path, "a.py")
    err = io.StringIO()
    runner = Recorder(tmp_path, {"check": (2, "ruff failed: bad config")})
    assert main(event(tmp_path, "*** Update File: a.py"), err, runner) == 0
    assert "ruff failed: bad config" in err.getvalue()


def test_real_ruff_formats_and_reports_only_the_unfixable_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ruff = shutil.which("ruff")
    assert ruff, "ruff is a dev dependency; run the tests through uv"
    monkeypatch.setattr(hook_format_on_edit, "resolve_tool", lambda name, cwd, **_: ruff)
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True, timeout=10)
    (tmp_path / "clean.py").write_text("x   =  1\n")
    (tmp_path / "broken.py").write_text("print(undefined_name)\n")
    err = io.StringIO()
    stdin = event(
        tmp_path,
        "*** Delete File: gone.py",
        "*** Update File: clean.py",
        "*** Update File: broken.py",
    )
    assert main(stdin, err) == 2
    assert (tmp_path / "clean.py").read_text() == "x = 1\n"
    assert "broken.py" in err.getvalue()
    assert "clean.py" not in err.getvalue() and "gone.py" not in err.getvalue()


def test_repo_copies_and_prettier_need_the_switch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.undo()  # the real `resolve_tool`
    outside, repo = tmp_path / "bin", tmp_path / "repo"
    for path in (outside / "ruff", outside / "prettier", repo / ".venv/bin/ruff"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/bin/sh\n")
        path.chmod(0o755)
    monkeypatch.setenv("PATH", str(outside))
    files = [repo / "a.py", repo / "b.ts"]
    monkeypatch.delenv("FDE_HARNESS_RUN_REPO_CODE", raising=False)
    assert {c[0] for c in commands_for(files, repo)} == {str(outside / "ruff")}
    monkeypatch.setenv("FDE_HARNESS_RUN_REPO_CODE", "1")
    assert {c[0] for c in commands_for(files, repo)} == {
        str(repo / ".venv/bin/ruff"),
        str(outside / "prettier"),
    }
    monkeypatch.setenv("FDE_HARNESS_RUN_REPO_CODE", "0")
    monkeypatch.setenv("PATH", str(repo / ".venv/bin"))  # the repo's own environment is active
    assert commands_for(files, repo) == []
