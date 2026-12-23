"""Shared helpers for fde-harness hook scripts (stdlib only)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO

CONFIG_FILE = Path(".codex") / "fde-harness.json"
INVALID_CONFIG = "fde-harness: invalid .codex/fde-harness.json"

# Hooks run outside Codex's sandbox, while the files they would start can be edited from inside
# it. So a hook starts the repo's own code only when the person asked for that outside the repo.
REPO_CODE_SWITCH = "FDE_HARNESS_RUN_REPO_CODE"

Runner = Callable[[Sequence[str], Path, float], "subprocess.CompletedProcess[str]"]


PATCH_HEADERS = {
    "*** Add File: ": "add",
    "*** Update File: ": "update",
    "*** Delete File: ": "delete",
    "*** Move to: ": "move",
}


@dataclass(frozen=True)
class PatchPath:
    path: str
    kind: str  # add, update, delete or move (the new name of a renamed file)


def patch_paths(patch: str) -> list[PatchPath]:
    """Every path named by the headers of an `apply_patch` command, in order.

    Added and removed lines start with `+` or `-`, so they never look like headers. Header
    lines are trimmed first, as Codex trims them; an unchanged context line that spells out a
    whole header would therefore count too, which only makes the guards stricter.
    """
    found: list[PatchPath] = []
    for line in patch.splitlines():
        text = line.strip()
        for prefix, kind in PATCH_HEADERS.items():
            if text.startswith(prefix):
                found.append(PatchPath(text[len(prefix) :].strip(), kind))
    return found


def _inside(path: Path, folder: Path) -> bool:
    return path == folder or folder in path.parents


def _in_a_repo(path: Path, cwd: Path) -> bool:
    """Is `path` in the repo of `cwd`, or in the one this session works in?

    The outermost `.git` counts: an agent can create one in a folder further down.
    """
    for here in (cwd.resolve(), Path.cwd().resolve()):
        repos = [p for p in (here, *here.parents) if (p / ".git").exists()]
        if _inside(path.resolve(), repos[-1] if repos else here):
            return True
    return False


def _path_outside(cwd: Path) -> str:
    """PATH without the folders inside a repo, such as an active `.venv/bin`."""
    entries = os.environ.get("PATH", os.defpath).split(os.pathsep)
    return os.pathsep.join(e for e in entries if os.path.isabs(e) and not _in_a_repo(Path(e), cwd))


def default_runner(
    argv: Sequence[str], cwd: Path, timeout: float
) -> subprocess.CompletedProcess[str]:
    path = os.environ.get("PATH", os.defpath) if may_run_repo_code() else _path_outside(cwd)
    return subprocess.run(
        list(argv),
        cwd=cwd,
        env={**os.environ, "PATH": path},
        capture_output=True,
        encoding="utf-8",
        errors="replace",  # a tool may print anything
        timeout=timeout,
        check=False,
    )


def may_run_repo_code() -> bool:
    return os.environ.get(REPO_CODE_SWITCH, "").strip() == "1"


def read_payload(stream: TextIO) -> dict[str, Any]:
    try:
        data = json.load(stream)
    except (json.JSONDecodeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def payload_cwd(payload: dict[str, Any]) -> Path:
    cwd = payload.get("cwd")
    return Path(cwd) if isinstance(cwd, str) and cwd else Path.cwd()


def resolve_tool(name: str, cwd: Path, *, allow_local: bool = True) -> str | None:
    """Find an executable. With allow_local=False, one inside the folder `cwd` never counts."""
    if allow_local:
        for rel in (Path(".venv") / "bin" / name, Path("node_modules") / ".bin" / name):
            candidate = cwd / rel
            if candidate.is_file():
                return str(candidate)
        return shutil.which(name)
    found = shutil.which(name, path=_path_outside(cwd))
    return None if found and _in_a_repo(Path(found), cwd) else found


class InvalidConfig(ValueError):
    """`.codex/fde-harness.json` exists but is not a readable JSON object."""

    def __init__(self) -> None:
        super().__init__(INVALID_CONFIG)


def load_config(root: Path) -> dict[str, Any]:
    """The repo's `.codex/fde-harness.json` as a dict; {} only when the file is absent.

    The file is owned by the human; every key is optional and read with a default. A file
    that is present but unreadable, not JSON or not an object raises InvalidConfig, so a typo
    is reported instead of being read as an absent file.
    """
    path = root / CONFIG_FILE
    try:
        text = path.read_text()
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError) as exc:  # unreadable, or not UTF-8
        raise InvalidConfig from exc
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise InvalidConfig from exc
    if not isinstance(data, dict):
        raise InvalidConfig
    return data


def tool_command(payload: dict[str, Any]) -> tuple[str, str]:
    """(tool name, `tool_input.command`) of a tool event; empty strings when absent.

    Codex sends the shell command for `Bash` and the whole patch for `apply_patch`.
    """
    tool = payload.get("tool_name")
    tool_input = payload.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    return (
        tool if isinstance(tool, str) else "",
        command if isinstance(command, str) else "",
    )
