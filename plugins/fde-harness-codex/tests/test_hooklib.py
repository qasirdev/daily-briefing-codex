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
