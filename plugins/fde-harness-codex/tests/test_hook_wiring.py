"""Both hooks.json files start the right scripts, from any folder, with the right exit codes."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

PLUGIN = Path(__file__).resolve().parents[1]
REPO = PLUGIN.parents[1]
HOOKS = {"repo": REPO / ".codex" / "hooks.json", "plugin": PLUGIN / "hooks" / "hooks.json"}
SAFE_PATCH = "*** Begin Patch\n*** Delete File: gone.py\n*** End Patch"
ENV_PATCH = "*** Begin Patch\n*** Add File: .env\n+A=1\n*** End Patch"


SYSTEM_PATH = "PATH=/usr/bin:/usr/local/bin:/opt/homebrew/bin:/bin;"
RUN_CODE = {"FDE_HARNESS_RUN_REPO_CODE": "1"}


def groups(which: str, event: str) -> list[dict[str, Any]]:
    data: dict[str, Any] = json.loads(HOOKS[which].read_text(encoding="utf-8"))
    found: list[dict[str, Any]] = data["hooks"][event]
    return found


def fire(which: str, event: str, tool: str, command: str) -> list[int]:
    """Exit codes of every hook Codex would start for this tool event."""
    payload = {
        "hook_event_name": event,
        "tool_name": tool,
        "tool_input": {"command": command},
        "cwd": str(PLUGIN / "scripts"),  # a nested folder
    }
    env = {"PATH": os.environ["PATH"], "HOME": os.environ["HOME"], "PLUGIN_ROOT": str(PLUGIN)}
    codes: list[int] = []
    for group in groups(which, event):
        if group["matcher"] != f"^{tool}$":
            continue
        for hook in group["hooks"]:
            done = subprocess.run(
                ["sh", "-c", hook["command"]],
                input=json.dumps(payload),
                cwd=payload["cwd"],
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
            )
            assert done.stdout == ""
            assert "Traceback" not in done.stderr and "No such file" not in done.stderr
            codes.append(done.returncode)
    return codes


@pytest.mark.parametrize("which", HOOKS)
def test_events_reach_the_guards(which: str) -> None:
    assert fire(which, "PreToolUse", "Bash", "ls") == [0, 0]
    assert fire(which, "PreToolUse", "Bash", "cat .env") == [0, 2]
    assert fire(which, "PreToolUse", "Bash", "git commit --no-verify -m x") == [2, 0]
    assert fire(which, "PreToolUse", "apply_patch", SAFE_PATCH) == [0]
    assert fire(which, "PreToolUse", "apply_patch", ENV_PATCH) == [2]
    assert fire(which, "PostToolUse", "apply_patch", SAFE_PATCH) == [0]


@pytest.mark.parametrize("which", HOOKS)
def test_stop_runs_the_test_gate_once(which: str) -> None:
    [group] = groups(which, "Stop")
    [hook] = group["hooks"]
    assert hook["command"].endswith('/scripts/hook_test_gate.py"') and hook["timeout"] == 900


@pytest.mark.parametrize("which", HOOKS)
def test_hooks_ignore_programs_inside_the_repo(tmp_path: Path, which: str) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True, timeout=10)
    (tmp_path / "plugins").symlink_to(PLUGIN.parent)
    bin_folder = tmp_path / ".venv" / "bin"
    bin_folder.mkdir(parents=True)
    for name in ("python3", "git"):
        (bin_folder / name).write_text("#!/bin/sh\necho planted >&2\n")
        (bin_folder / name).chmod(0o755)
    for event in ("PreToolUse", "PostToolUse", "Stop"):
        for group in groups(which, event):
            for hook in group["hooks"]:
                done = subprocess.run(
                    ["sh", "-c", hook["command"]],
                    input=json.dumps({"tool_name": "Bash", "cwd": str(tmp_path)}),
                    cwd=tmp_path,
                    env={
                        "PATH": f"{bin_folder}{os.pathsep}{os.environ['PATH']}",
                        "PYTHONPATH": str(tmp_path),
                        "PLUGIN_ROOT": str(PLUGIN),
                    },
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                assert done.returncode == 0 and "planted" not in done.stderr


def test_repo_and_plugin_hooks_differ_only_in_location() -> None:
    repo = HOOKS["repo"].read_text(encoding="utf-8")
    here = f"$({SYSTEM_PATH} git rev-parse --show-toplevel)/plugins/fde-harness-codex"
    assert repo.replace(here, "${PLUGIN_ROOT}") == HOOKS["plugin"].read_text(encoding="utf-8")


@pytest.mark.parametrize(("command", "code"), [("echo noisy", 0), ("ls missing-file", 2)])
def test_stop_gate_never_writes_to_stdout(tmp_path: Path, command: str, code: int) -> None:
    # Codex treats plain text on stdout as an invalid Stop result.
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True, timeout=10)
    (tmp_path / ".codex").mkdir()
    (tmp_path / ".codex" / "fde-harness.json").write_text(json.dumps({"test_command": command}))
    [group] = groups("plugin", "Stop")
    done = subprocess.run(
        ["sh", "-c", group["hooks"][0]["command"]],
        input=json.dumps({"hook_event_name": "Stop", "cwd": str(tmp_path)}),
        env={
            "PATH": os.environ["PATH"],
            "HOME": str(tmp_path),
            **RUN_CODE,
            "PLUGIN_ROOT": str(PLUGIN),
        },
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert (done.returncode, done.stdout) == (code, "")


def test_repo_stop_command_finds_its_script_from_a_nested_folder(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True, timeout=10)
    (tmp_path / "plugins").symlink_to(PLUGIN.parent)
    nested = tmp_path / "a" / "b"
    nested.mkdir(parents=True)
    (tmp_path / ".codex").mkdir()
    (tmp_path / ".codex" / "fde-harness.json").write_text('{"test_command": "ls missing-file"}')
    [group] = groups("repo", "Stop")
    done = subprocess.run(
        ["sh", "-c", group["hooks"][0]["command"]],
        input=json.dumps({"hook_event_name": "Stop", "cwd": str(nested)}),
        cwd=nested,
        env={"PATH": os.environ["PATH"], "HOME": str(tmp_path), **RUN_CODE},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert (done.returncode, done.stdout) == (2, "") and "missing-file" in done.stderr
