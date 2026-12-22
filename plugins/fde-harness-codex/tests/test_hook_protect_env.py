"""The environment guard keeps agents away from `.env` files and the keychain (rule 12)."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from hook_protect_env import is_secret_store_command, main, names_env_file


def run(tool: str, command: object, cwd: Path | None = None) -> tuple[int, str]:
    payload = {"tool_name": tool, "tool_input": {"command": command}, "cwd": str(cwd or "/repo")}
    err = io.StringIO()
    return main(io.StringIO(json.dumps(payload)), err), err.getvalue()


def patch(*lines: str) -> str:
    return "\n".join(["*** Begin Patch", *lines, "*** End Patch"])


@pytest.mark.parametrize(
    "command",
    [
        "cat .env",
        "cat ./.env",
        "cat .Env.local",
        "grep KEY .env.local",
        "source .env && make",
        "cp .env /tmp/x",
        "python3 -c \"open('.env')\"",
        "security find-generic-password -s x -w",
        "security dump-keychain",
        "security export -k x",
        "security find-key x",
        "op read op://v/i/f",
        "ls && op item list",
        "ls\nop read x",
        "FOO=1 op read x",
        "sudo op read x",
        "/opt/homebrew/bin/op read x",
        "x | xargs op",
        "echo $(op read x)",
        "sudo -u me op read x",
        "env -i A=1 op read x",
        "timeout 5 op read x",
        "if op whoami; then ls; fi",
        "{ op read x; }",
        "! op read x",
        '"op" read x',
        "o\\p read x",
        "sh -c 'op read x'",
        "bash -lc 'ls; op read x'",
        "eval 'op read x'",
        'echo "key: `op read x`"',
        'echo "$(echo "$(op read x)")"',
        "> out op read x",
        "ls 2>/dev/null; op read x",
        "op read 'unclosed",
        "security -q find-generic-password -s x",
        "security -i",
        "'security' find-generic-password -s x",
        "security find-identity",
    ],
)
def test_bash_secret_access_is_blocked(command: str) -> None:
    assert run("Bash", command)[0] == 2


@pytest.mark.parametrize(
    "command",
    [
        "ls -la",
        "cat .env.example",
        "cat .ENV.EXAMPLE",
        "echo $HOME/.environment",
        "cat .envoy",
        "grep -r ENV_VAR .",
        "echo op",
        "grep -c op notes.txt",
        "grep -rn 'security op' docs",
        "ls security",
        "git commit -m 'security: rotate op tokens'",
        "npm run security",
        "security help",
        "for op in add sub; do echo $op; done",
        "ls > op",
        "cat op.txt",
        "make check",
    ],
)
def test_other_bash_is_allowed(command: str) -> None:
    assert run("Bash", command) == (0, "")


@pytest.mark.parametrize(
    "lines",
    [
        ["*** Add File: .env", "+A=1"],
        ["*** Update File: a/.envrc", "@@", "-a", "+b"],
        ["*** Delete File: .env.production"],
        ["*** Add File: .ENV", "+A=1"],
        ["*** Update File: ok.txt", "*** Move to: .env", "@@", "-a", "+b"],
        ["*** Add File: ok.py", "+x = 1", "*** Add File: deep/.env.local", "+A=1"],
    ],
)
def test_patch_touching_env_is_blocked(lines: list[str]) -> None:
    assert run("apply_patch", patch(*lines))[0] == 2


@pytest.mark.parametrize(
    "lines",
    [
        ["*** Update File: .env.example", "@@", "-A=", "+B="],
        ["*** Add File: docs/setup.md", "+Copy the example to .env, then run op."],
        ["*** Add File: src/env.py", "+x = 1"],
    ],
)
def test_patch_elsewhere_is_allowed(lines: list[str]) -> None:
    assert run("apply_patch", patch(*lines)) == (0, "")


def test_patch_through_a_symlink_to_env_is_blocked(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("")
    (tmp_path / "config").symlink_to(tmp_path / ".env")
    lines = ["*** Update File: config", "@@", "-a", "+b"]
    assert run("apply_patch", patch(*lines), tmp_path)[0] == 2


def test_message_cites_the_rule_and_the_way_forward() -> None:
    _, err = run("Bash", "cat .env")
    assert err.startswith("Blocked by standing rule 12:") and ".env.example" in err


@pytest.mark.parametrize("stdin", ["not json", "{}", '{"tool_name": "Bash"}'])
def test_malformed_events_are_ignored(stdin: str) -> None:
    assert main(io.StringIO(stdin), io.StringIO()) == 0


def test_non_text_command_is_ignored() -> None:
    assert run("Bash", 5)[0] == 0


def test_helpers() -> None:
    assert names_env_file("x/.env") and not names_env_file(".env.example")
    assert is_secret_store_command("op read x") and not is_secret_store_command("echo op")


@pytest.mark.parametrize(
    "command",
    [
        "cat link.txt",
        "cat < link.txt",
        "cat <link.txt",
        'cat "link.txt" | head',
        "grep --file=link.txt x",
        "cat sub/../link.txt; ls",
        "cat link.txt # it's here",
    ],
)
def test_bash_symlink_to_env_is_blocked(tmp_path: Path, command: str) -> None:
    # The target never exists: only its name matters, and nothing is opened.
    (tmp_path / "link.txt").symlink_to(tmp_path / ".env")
    (tmp_path / "sub").mkdir()
    assert run("Bash", command, tmp_path)[0] == 2


def test_other_symlinks_and_odd_words_are_allowed(tmp_path: Path) -> None:
    (tmp_path / "link.txt").symlink_to(tmp_path / ".env.example")
    assert run("Bash", "cat link.txt " + "x" * 5000 + " 'a\nb'", tmp_path) == (0, "")
