"""The environment guard keeps agents away from `.env` files and the keychain (rule 12)."""

from __future__ import annotations

import io
import json
import time
from pathlib import Path

import hook_protect_env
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
        # Text that looks unbalanced until quotes, comments and heredocs are followed.
        "sed 's/`//' notes.md; op read x",
        "# don't print it\nop read x",
        "ls # it's here\nop read x",
        "cat <<EOF\nit's\nEOF\nop read x",
        'echo hi # "\nop read x',
        "cat <<EOF\n$(op read x)\nEOF",
        "echo $(case a in a) op read x;; esac)",
        "diff <(op read a) <(op read b)",
        "cat <(op read x)",
        "source <(op read x)",
        "ls > >(op read x)",
        "echo $(date) && op read x",
        "case $x in a) op read x;; esac",
        # Shells that read code.
        "bash -ce 'op read x'",
        "bash -euo pipefail -c 'op read x'",
        "bash -c -- 'op read x'",
        "eval -- 'op read x'",
        "eval op read x",
        "bash <<< 'op read x'",
        "bash <<EOF\nls\nop read x\nEOF",
        "echo 'op read x' | sh",
        "function f { op read x; }; f",
        "f() { op read x; }; f",
        "coproc op read x",
        "A[0]=1 op read x",
        "A=(op) op read x",
        # Programs that start the program they are given.
        "env -S 'op read x'",
        "env -u HOME op read x",
        "gtimeout 5 op read x",
        "timeout -k 5 --signal=KILL 9 op read x",
        "setsid op read x",
        "doas -u me op read x",
        "arch -arm64 op read x",
        "xcrun security find-identity",
        "exec -a name op read x",
        "find . -name x -exec op read {} ;",
        "xargs -n 1 -I{} op read {}",
        "nice -n 5 op read x",
        "sudo --user me op read x",
        "sudo --user=me -- op read x",
        "uv run --with x op read y",
        "time -p op read x",
        "command -p op read x",
        # A substitution belongs to the word it touches.
        "A=$(true) op read x",
        "OP_ACCOUNT=`cat acct` op read x",
        "A=$((1+2)) op read x",
        "x=$((1<<2)); nice -n 5 op read x",
        "echo $((1+$(op read x)))",
        "echo $((op read x); (ls))",
        "A=${x:-$(ls)} op read x",
        "A=$(cat t) security -i",
        "env A=$(cat t) op read x",
        "sudo -u $(whoami) op read x",
        "timeout $(cat t) op read x",
        "PATH=$(brew --prefix)/bin:$PATH op read x",
        "A=$(cat t) bash -c 'op read x'",
        "`brew --prefix`/bin/op read x",
        "echo ${x:-$(op read y)}",
        "echo $(echo `op read x`)",
        "op read x | case $1 in a) cat;; esac",
        "timeout 5 >f op read x",
        "env - op read x",
        "watch -n 5 'op read x'",
        "trap 'op read x' EXIT",
        "sudo -nu me op read x",
        "sudo -ume op read x",
        "xargs --replace op read {}",
        "xargs --max-lines op read",
        "xargs -0n1 op read",
        "env -u HOME -S 'op read x'",
        "arch -arm64e op read x",
        "xcrun -sdk macosx security find-identity",
        "case x in esac; echo $( (op read x) )",
        "case x in esac; (ls) ; op read x",
        "case x in a) ls;; esac; (op read x)",
        "find . -exec ls {} \\; -exec op read {} \\;",
        "find . -exec find . -exec op read {} \\; \\;",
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
        "command -v op",
        "command -v security >/dev/null && echo yes",
        "command -V op",
        "find . -name op",
        "find . -name security -type d",
        "find . -name op -exec ls {} ;",
        "nice -n 5 ls security",
        "time -p ls op",
        "xargs -n1 echo op",
        "xargs -I{} grep op {}",
        "env -u op ls",
        "cat <<EOF > notes.md\nsecurity is important\nop too\nEOF",
        "case $x in\nsecurity) ls;;\nop|security) ls;;\nesac",
        "grep $(cat name) op notes.txt",
        "grep `cat name` op notes.txt",
        "diff <(ls) op",
        "A=$(date) ls op",
        "echo $((op + security)) $((1<<op))",
        "echo $(date)op",
        "echo 5 >f op",
        "case $(uname) in op) ls;; esac",
        "ls # op read x",
        "grep '$(' x",
        "grep '`' x",
        'echo "a ` b"',
        "echo $(case a in a) echo b;; esac)",
        "bash check.sh op",
        "ls 2> op security",
        "uv run pytest -k op",
        "git log --grep 'security ' -- op",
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
        "# don't\ncat link.txt # isn't",
        "grep '`' link.txt",
        'echo "a ` b"; cat link.txt',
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


def test_a_bug_in_the_reader_never_lets_a_secret_command_through(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(_: str) -> list[list[str]]:
        raise RuntimeError("bug")

    monkeypatch.setattr(hook_protect_env, "started", broken)
    assert run("Bash", "x y; op read z")[0] == 2
    assert run("Bash", "ls -la") == (0, "")


@pytest.mark.parametrize(
    "command",
    [
        "sudo " * 40_000 + "op read x",
        "A=1 " * 40_000 + "op read x",
        "find -exec " * 20_000 + "op read x",
        "eval " * 40_000 + "op read x",
        "echo $(a) " * 20_000 + "; op read x",
        "\n" * 90_000 + "op read x",
        "case " * 30_000 + "; op read x",
        "a=" * 60_000 + "'\nop read x",
        "ls;" * 30_000 + "op read x",
        "echo x; " * 200_000 + "op read x",
    ],
    ids=lambda command: command[:12].strip(),
)
def test_a_long_command_is_judged_well_within_the_time_limit(command: str) -> None:
    begun = time.monotonic()
    assert run("Bash", command)[0] == 2
    assert time.monotonic() - begun < 5  # Codex gives the hook 10 seconds


def test_deep_nesting_neither_crashes_nor_hides_a_command() -> None:
    assert run("Bash", "$(" * 3000 + "op read x" + ")" * 3000)[0] == 2
