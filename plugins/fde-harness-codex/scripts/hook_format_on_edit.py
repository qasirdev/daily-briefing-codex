#!/usr/bin/env python3
"""PostToolUse hook: format and lint the files a patch just changed.

Python goes through `ruff format` then `ruff check --fix`; web files go through prettier. Each
tool runs once for all its files. Exit 2 (stderr goes back to the agent) only when ruff leaves
errors it could not fix. The repo's own copies of these tools, and prettier (whose settings can hold
code), run only with `FDE_HARNESS_RUN_REPO_CODE=1`: a hook runs outside Codex's sandbox. Tooling
failures never block: they leave a note and exit 0.
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import TextIO

sys.path.insert(0, str(Path(__file__).resolve().parent))

from hooklib import (  # noqa: E402
    Runner,
    default_runner,
    may_run_repo_code,
    patch_paths,
    payload_cwd,
    read_payload,
    resolve_tool,
    tool_command,
)

TIMEOUT = 20
LINT_ERRORS = 1  # ruff exits 2 for its own failures
GIT_TIMEOUT = 5
PRETTIER_SUFFIXES = {".ts", ".tsx", ".js", ".jsx", ".json", ".css"}


def commands_for(paths: Iterable[Path], root: Path) -> list[list[str]]:
    """Formatter commands for `paths` in the repo at `root`."""
    trusted = may_run_repo_code()
    files = list(paths)
    python = [str(p) for p in files if p.suffix.lower() == ".py"]
    web = [str(p) for p in files if p.suffix.lower() in PRETTIER_SUFFIXES]
    commands: list[list[str]] = []
    ruff = resolve_tool("ruff", root, allow_local=trusted) if python else None
    if ruff:
        commands += [[ruff, "format", *python], [ruff, "check", "--fix", *python]]
    prettier = resolve_tool("prettier", root) if web and trusted else None
    if prettier:
        commands.append([prettier, "--write", *web])
    return commands


def repo_root(cwd: Path, runner: Runner) -> Path:
    """Git top-level for cwd, or cwd itself when git cannot say."""
    try:
        top = runner(["git", "rev-parse", "--show-toplevel"], cwd, GIT_TIMEOUT)
    except (subprocess.TimeoutExpired, OSError):
        return cwd
    line = (top.stdout or "").strip()
    return Path(line) if top.returncode == 0 and line else cwd


def changed_files(patch: str, cwd: Path, root: Path) -> list[Path]:
    """Files the patch left behind, resolved, limited to real files inside the repo."""
    inside = root.resolve()
    resolved = [(cwd / p.path).resolve() for p in patch_paths(patch) if p.kind != "delete"]
    return [p for p in dict.fromkeys(resolved) if p.is_file() and inside in p.parents]


def main(stdin: TextIO, err: TextIO, runner: Runner = default_runner) -> int:
    payload = read_payload(stdin)
    tool, patch = tool_command(payload)
    if tool != "apply_patch" or not patch:
        return 0
    cwd = payload_cwd(payload)
    root = repo_root(cwd, runner)
    status = 0
    for argv in commands_for(changed_files(patch, cwd, root), root):
        label = f"{Path(argv[0]).name} {argv[1]}"
        try:
            result = runner(argv, root, TIMEOUT)
        except subprocess.TimeoutExpired:
            err.write(f"format-on-edit: `{label}` timed out after {TIMEOUT}s; skipped.\n")
            continue
        except OSError as exc:
            err.write(f"format-on-edit: `{label}` could not run ({exc}); skipped.\n")
            continue
        if result.returncode == 0:
            continue
        report = (result.stdout or "") + (result.stderr or "")
        if argv[1] == "check" and result.returncode == LINT_ERRORS:
            err.write(report or "format-on-edit: ruff check failed.\n")
            status = 2
        else:
            err.write(f"format-on-edit: `{label}` exited {result.returncode}.\n{report}")
    return status


if __name__ == "__main__":
    sys.exit(main(sys.stdin, sys.stderr))
