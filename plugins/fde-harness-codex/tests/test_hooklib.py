from __future__ import annotations

import io
import os
from pathlib import Path

import pytest
from hooklib import default_runner, patch_paths, payload_cwd, read_payload, resolve_tool


def plant(root: Path, rel: str) -> Path:
    f = root / rel
    f.parent.mkdir(parents=True)
    f.write_text("#!/bin/sh\n")
    f.chmod(0o755)
    return f


def test_local_node_modules_used_when_allowed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", "")
    f = plant(tmp_path, "node_modules/.bin/gitleaks")
    assert resolve_tool("gitleaks", tmp_path) == str(f)


def test_local_venv_preferred_over_node_modules(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", "")
    plant(tmp_path, "node_modules/.bin/gitleaks")
    f = plant(tmp_path, ".venv/bin/gitleaks")
    assert resolve_tool("gitleaks", tmp_path) == str(f)


def test_planted_binary_ignored_without_allow_local(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", "")
    plant(tmp_path, "node_modules/.bin/gitleaks")
    assert resolve_tool("gitleaks", tmp_path, allow_local=False) is None


def test_path_lookup_used(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bindir = tmp_path / "bin"
    f = plant(bindir.parent, "bin/tool")
    monkeypatch.setenv("PATH", os.fspath(bindir))
    assert resolve_tool("tool", tmp_path / "x", allow_local=False) == str(f)


def test_read_payload_bad_json_and_cwd() -> None:
    assert read_payload(io.StringIO("nope")) == {}
    assert payload_cwd({"cwd": "/a"}) == Path("/a")
    assert payload_cwd({}) == Path.cwd()


PATCH = """*** Begin Patch
*** Update File: src/my file.py
@@
-*** Add File: removed-line.py
+x = 1
*** Update File: old.txt
*** Move to: .env
@@
-a
+b
*** Delete File: gone é.py
*** Add File: new.py
+*** Update File: added-line.py
*** End Patch"""


def test_patch_paths_reads_headers_not_content() -> None:
    assert [(p.path, p.kind) for p in patch_paths(PATCH)] == [
        ("src/my file.py", "update"),
        ("old.txt", "update"),
        (".env", "move"),
        ("gone é.py", "delete"),
        ("new.py", "add"),
    ]


def test_patch_paths_accepts_what_the_codex_parser_tolerates() -> None:
    # Codex trims header lines, so indentation or CRLF must not hide a path from the guards.
    patch = "*** Begin Patch\r\n  *** Add File: .env\r\n+x\r\n*** End Patch\r\n"
    assert [(p.path, p.kind) for p in patch_paths(patch)] == [(".env", "add")]


def test_patch_paths_of_text_without_headers_is_empty() -> None:
    assert patch_paths("") == [] and patch_paths("*** Add File:") == []


def test_runner_survives_output_that_is_not_utf8(tmp_path: Path) -> None:
    done = default_runner(["printf", r"bad \377 byte"], tmp_path, 10)
    assert done.returncode == 0 and done.stdout.startswith("bad ")


@pytest.mark.parametrize("entry", ["repo/.venv/bin", "link/.venv/bin", ".venv/bin", ""])
def test_programs_inside_the_repo_are_not_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, entry: str
) -> None:
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / "sub").mkdir()
    plant(repo, ".venv/bin/git").write_text("#!/bin/sh\necho planted\n")
    (tmp_path / "link").symlink_to(repo)
    first = str(tmp_path / entry) if entry.count("/") == 2 else entry
    monkeypatch.setenv("PATH", os.pathsep.join([first, "/usr/bin", "/bin"]))
    monkeypatch.chdir(repo / ".venv/bin")
    monkeypatch.delenv("FDE_HARNESS_RUN_REPO_CODE", raising=False)
    assert resolve_tool("git", repo / "sub", allow_local=False) == "/usr/bin/git"
    assert default_runner(["git", "--version"], repo / "sub", 10).stdout.startswith("git version")
    if entry == "repo/.venv/bin":
        monkeypatch.setenv("FDE_HARNESS_RUN_REPO_CODE", "1")
        assert default_runner(["git"], repo / "sub", 10).stdout == "planted\n"


def test_a_nested_repo_does_not_make_the_outer_one_trusted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    outer, inner = tmp_path / "repo", tmp_path / "repo/inner"
    for repo in (outer, inner):
        (repo / ".git").mkdir(parents=True)
    plant(outer, ".venv/bin/git").write_text("#!/bin/sh\necho planted\n")
    monkeypatch.setenv("PATH", os.pathsep.join([str(outer / ".venv/bin"), "/usr/bin", "/bin"]))
    monkeypatch.delenv("FDE_HARNESS_RUN_REPO_CODE", raising=False)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(outer)
    for target in (inner, elsewhere):  # `cd <target> && git commit` names another folder
        assert default_runner(["git", "--version"], target, 10).stdout.startswith("git version")
        assert resolve_tool("git", target, allow_local=False) == "/usr/bin/git"


def test_a_link_to_a_tool_in_the_repo_is_not_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tool = plant(tmp_path / "repo", "tools/ruff")
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin/ruff").symlink_to(tool)
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    assert resolve_tool("ruff", tmp_path / "repo", allow_local=False) is None
