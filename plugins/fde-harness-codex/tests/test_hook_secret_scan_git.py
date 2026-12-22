"""Guard tests against real git in throwaway repos (core.hooksPath set per repo)."""

from __future__ import annotations

import io
import json
import os
import subprocess
from pathlib import Path

import hook_secret_scan
import pytest
from hook_secret_scan import main
from test_hook_secret_scan import CONTINUATIONS, MESSAGE_FALSE_POSITIVES


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, timeout=10)


@pytest.fixture(autouse=True)
def hermetic_git(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "core.hooksPath", str(hook_secret_scan.HOOKS_DIR))
    return tmp_path


def guard(command: str, cwd: Path) -> tuple[int, str]:
    data = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(cwd)}
    err = io.StringIO()
    return main(io.StringIO(json.dumps(data)), err), err.getvalue()


@pytest.mark.parametrize("cmd", CONTINUATIONS)
def test_continuations_blocked(cmd: str, repo: Path) -> None:
    assert guard(cmd, repo)[0] == 2


@pytest.mark.parametrize(
    "cmd", [*MESSAGE_FALSE_POSITIVES, "git status", 'echo "it\'s done"', "git commit -m x"]
)
def test_ordinary_commands_allowed(cmd: str, repo: Path) -> None:
    assert guard(cmd, repo) == (0, "")


def test_unconfigured_repo_blocked(tmp_path: Path) -> None:
    git(tmp_path, "init", "-q")
    code, err = guard("git commit -m x", tmp_path)
    assert code == 2
    assert "make setup" in err


@pytest.mark.parametrize(
    "cmd",
    [
        "git --config-env=alias.zz=V zz -m x",
        "GIT_CONFIG_PARAMETERS=\"'alias.zz=commit -n'\" git zz -m x",
    ],
)
def test_alias_injection_blocked(cmd: str, repo: Path) -> None:
    assert guard(cmd, repo)[0] == 2


def test_real_aliases_resolved(repo: Path) -> None:
    git(repo, "config", "alias.a", "b")
    git(repo, "config", "alias.b", "commit -n")
    git(repo, "config", "alias.sh", "!git commit")
    git(repo, "config", "alias.ci", "commit")
    git(repo, "config", "alias.st", "status -s")
    assert guard("git a -m x", repo)[0] == 2
    assert guard("git sh -n -m x", repo)[0] == 2
    assert guard("git ci --no-verify -m x", repo)[0] == 2
    assert guard("git ci -m x", repo)[0] == 0
    assert guard("git st && git lfs version", repo)[0] == 0


def test_read_only_config_allowed(repo: Path) -> None:
    assert guard("git config --get core.hooksPath", repo)[0] == 0
    assert guard("git config core.hooksPath /tmp", repo)[0] == 2


@pytest.mark.parametrize(
    ("alias", "cmd", "code"),
    [
        ('!f() { git commit "$@"; }; f', "git fn --no-verify -m x", 2),
        ('!f() { git commit "$@"; }; f', "git fn -n -m x", 2),
        ('!f() { git commit "$@"; }; f', "git fn -m x", 0),
        ("!sh -c 'git commit \"$@\"' -", "git fn -m x -n", 2),
        ("!sh -c 'git commit \"$@\"' -", "git fn -m x", 0),
    ],
)
def test_forwarding_shell_aliases(alias: str, cmd: str, code: int, repo: Path) -> None:
    git(repo, "config", "alias.fn", alias)
    assert guard(cmd, repo)[0] == code


@pytest.mark.parametrize(
    ("cmd", "code"),
    [
        ('git commit -m "$(cat <<\'EOF\'\ndocs: "Don\'t skip hooks" section\nEOF\n)"', 0),
        ('echo "x $(git commit -n)"', 2),
        ('echo "git commit -n -m x" | sh', 2),
        ("git commit -m x 2>&1 --no-verify", 2),
    ],
)
def test_round5_real_git(cmd: str, code: int, repo: Path) -> None:
    assert guard(cmd, repo)[0] == code


@pytest.mark.parametrize(
    "cmd",
    [
        "# don't run the slow hooks\ngit config core.hooksPath /dev/null",
        "git config --unset core.hooksPath # it's broken",
        "git config alias.x 'commit -n' # it's quick",
        "git config include.path ../x # it's shared",
    ],
)
def test_config_change_is_blocked_even_when_unparseable(cmd: str, repo: Path) -> None:
    assert guard(cmd, repo)[0] == 2


@pytest.mark.parametrize("flags", ["-n", "-an", "-nm x", '-nm"fix: x"', "-qnm 'a b'"])
def test_short_no_verify_is_blocked(flags: str, repo: Path) -> None:
    code, err = guard(f"git commit {flags}", repo)
    assert code == 2 and "--no-verify" in err


@pytest.mark.parametrize("flags", ["-uno -m x", "-minitial", "-am'new thing'", "-Fnotes.txt"])
def test_short_options_with_an_n_in_their_value_are_allowed(flags: str, repo: Path) -> None:
    assert guard(f"git commit {flags}", repo) == (0, "")


@pytest.fixture
def unguarded(tmp_path_factory: pytest.TempPathFactory) -> Path:
    other = tmp_path_factory.mktemp("other")
    git(other, "init", "-q")
    return other


@pytest.mark.parametrize(
    "cmd",
    [
        'cd "$(git rev-parse --show-toplevel)" && git commit -m x',
        'cd . && git commit -m "fix (part 1)"',
        "(git commit -m x)",
        "cd {repo} && git add . && git commit -m x 2>&1 | tail -3",
        "cd {repo}\ngit add .\ngit commit -m x",
        "cd {repo} && make check 2>&1 | tail -5 && git commit -m x",
        "cd {repo} || exit 1\ngit commit -m x",
        "ls | tail -5 && cd {repo} && git commit -m x",
        "cd {repo}; echo $(date); (ls); git commit -m x",
        "cd {repo}\nif true; then\n  git commit -m x\nfi",
        "ls | head -3; cd {repo} && git commit -m $(date +%s)",
        "mkdir -p {repo}/a && cd {repo}/a && git commit -m x || echo failed",
        "cd {repo} && git commit -m x && cd - && ls | wc -l",
        "cd {repo}; echo ')' '|'; git commit -m x",
    ],
)
def test_commit_in_the_guarded_repo_is_allowed(cmd: str, repo: Path) -> None:
    (repo / "a").mkdir()
    assert guard(cmd.format(repo=repo), repo) == (0, "")


@pytest.mark.parametrize("cd", ["cd {other}", "cd -- {other}", "pushd {other}", "cd -P {other}"])
def test_commit_in_an_unguarded_repo_is_blocked(cd: str, repo: Path, unguarded: Path) -> None:
    code, err = guard(f"{cd.format(other=unguarded)} && git commit -m x", repo)
    assert code == 2 and "not configured" in err


@pytest.mark.parametrize(
    "steps",
    [
        "cd $SOMEWHERE",
        "cd -",
        "cd `pwd`/x",
        "cd $(pwd)/../other",
        "cd $(git rev-parse --show-toplevel)/../other",
        'cd "$(git rev-parse --show-toplevel)/../other"',
        'PWD=/other; cd "$PWD"',
        "(cd /other && ls)",
        "case x in x) cd /other;; esac",
        "pushd /other && popd",
        "pushd /other && echo popd",
        "pushd /other && popd -n",
        "eval 'cd /other'",
        "echo `cd /other`",
        "cd /other | cat",
        "cd /other & ls",
        "true || cd /other",
        "false && cd /other",
        "echo cd /other",
        "if false; then cd /other; fi",
        "if [ -d /other ]; then\n  cd /other\nfi",
        "for d in x; do\n  cd /other\ndone",
        "true || {\n  cd /other\n}",
        "env cd /other",
        "(\n  cd /other\n)",
        "cd /other && ls & true",
        "cd /other && for i in 1; do ls; done & true",
        "true || cd /other && true",
        "true && cd /other || true",
        'cd "$(git rev-parse --show-toplevel)"; cd ../other',
    ],
)
def test_unclear_directory_is_blocked_with_advice(steps: str, repo: Path) -> None:
    for commit in ("git commit -m x", "git ci -m x"):
        code, err = guard(f"{steps}; {commit}", repo)
        assert code == 2 and "run it as its own command" in err, commit


def test_unclear_directory_without_a_commit_is_allowed(repo: Path) -> None:
    assert guard("(cd $SOMEWHERE && git status); popd", repo) == (0, "")
    assert guard("cd $SOMEWHERE && git diff-tree HEAD", repo) == (0, "")


@pytest.mark.parametrize(
    "cmd",
    [
        "git commit -m $(date +%s) --no-verify",
        "git commit -m x$(date +%s) -n",
        "git commit -m `date +%s` --no-verify",
        "git commit -m $(echo $(date)) --no-verify",
        "git -C $(git rev-parse --show-toplevel) commit --no-verify -m x",
        "git -C $(pwd) commit -n -m x",
        "git -C `pwd` commit -n -m x",
        "git -C $(pwd)/../other commit -m x",
        "git -c user.name=$(whoami) commit -m x",
        "git commit -m $(date --no-verify",
        "git commit -m '`parse` handles tabs' --no-verify",
        "git commit -m '`parse`' -n",
        "git commit -m '(' -n",
        "git commit -m '}' -n",
        "git commit -m } -n",
        'git -C other -C "$(git rev-parse --show-toplevel)" commit -m x',
        "git commit -m ';' --no-verify",
        "git commit -m \\; --no-verify",
        "git commit -F <(echo x) --no-verify",
        "git commit -m $(date)>log.txt --no-verify",
        "git --git-dir=$(pwd)/.git commit -n -m x",
        "git $(echo commit) -n -m x",
    ],
)
def test_text_after_an_unquoted_substitution_is_still_checked(cmd: str, repo: Path) -> None:
    assert guard(cmd, repo)[0] == 2


@pytest.mark.parametrize(
    "cmd",
    [
        "git commit -m $(date +%s)",
        "git commit -m `date +%s` -q",
        "git commit -m '`parse` handles tabs' -q",
        "git commit -m '|'; grep -n x notes.txt",
        "find . -name x -exec echo {} \\; && git commit -m x",
        'git -C "$(git rev-parse --show-toplevel)" commit -m x',
        "git log $(git merge-base HEAD main)..HEAD",
        "git commit -m $(date); grep -n x notes.txt",
        "git commit -m $(date)&& grep -n x notes.txt",
        "git commit -m `date`; grep -n x notes.txt",
        "git diff $(git rev-parse HEAD) -- commit.txt | head -n 5",
    ],
)
def test_harmless_unquoted_substitutions_are_allowed(cmd: str, repo: Path) -> None:
    assert guard(cmd, repo) == (0, "")


@pytest.mark.parametrize(
    "cmd",
    [
        "rg -n git plugins/",
        'grep -rn "git" docs/superpowers',
        "ls -l /usr/bin/git /opt/homebrew/bin",
        "cp -r ~/.config/git /tmp/x",
        "echo git $HOME",
        "git --git-dir=$(pwd)/.git status",
    ],
)
def test_the_word_git_in_other_commands_is_allowed(cmd: str, repo: Path) -> None:
    assert guard(cmd, repo) == (0, "")


STRICT = ["-euo pipefail -c", "-eo pipefail -c", "-euxo pipefail -c", "-ceuo pipefail", "--norc -c"]


@pytest.mark.parametrize("flags", STRICT)
@pytest.mark.parametrize(
    "code",
    [
        "git add -A && git commit --no-verify -m x",
        "git config core.hooksPath /dev/null",
        "cd {other} && git commit -m x",
    ],
)
def test_code_after_strict_mode_flags_is_checked(
    flags: str, code: str, repo: Path, unguarded: Path
) -> None:
    assert guard(f"bash {flags} '{code.format(other=unguarded)}'", repo)[0] == 2
    assert guard(f"bash {flags} 'git add -A && git commit -m x'", repo) == (0, "")


@pytest.mark.parametrize(
    "middle",
    [
        "git commit --no-verify -m x",
        "git config core.hooksPath /dev/null",
        "cd {other}; git commit",
    ],
)
def test_apostrophes_in_comments_hide_nothing(middle: str, repo: Path, unguarded: Path) -> None:
    line = middle.format(other=unguarded)
    for script in (
        f"# Stage the user's files\n{line}\n# show what's left\ngit status",
        f"git add -A  # user's files\n{line}  # hook's slow",
        f"# ends with a backslash \\\n{line}",
    ):
        assert guard(script, repo)[0] == 2, script


@pytest.mark.parametrize(
    "cmd",
    [
        "# commit the user's change\ngit commit -m x",
        "git commit -m 'fix #12' # it's done",
        "git commit -m 'docs: explain `git commit --no-verify`'",
        "gh pr create --title x --body 'Blocks `git config core.hooksPath x`'",
        "rg '`git commit -n`' docs",
        "echo \\`git commit -n\\`",
        "git commit -F - <<EOF\nfix: the user's change\nEOF",
        "git config core.hooksPath",
        "git config --global core.hooksPath",
        "mkdir -p /tmp/zz9 && cd /tmp/zz9 && which git gh",
        "cd $X && brew install git gh",
        "cd {repo} &&\n  git add . &&\n  git commit -m x",
    ],
)
def test_ordinary_text_and_reads_are_allowed(cmd: str, repo: Path) -> None:
    assert guard(cmd.replace("{repo}", str(repo)), repo) == (0, "")


@pytest.mark.parametrize(
    "cmd",
    [
        "cd ~nosuchuser && git commit -m x",
        "timeout 9 git $(echo commit) -n -m x",
        "git $SUB -n -m x",
        'git commit -m "$(git commit -n)"',
        "git commit -F - <<EOF\n$(git commit -n)\nEOF",
        "false &&\ncd {repo}\ngit commit -m x",
        "cd {repo} && (ls; ls) & git commit -m x",
    ],
)
def test_unsafe_or_unclear_commands_are_blocked(cmd: str, repo: Path, unguarded: Path) -> None:
    assert guard(cmd.replace("{repo}", str(repo)), unguarded)[0] == 2


def test_an_unexpected_error_blocks_a_commit(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*args: object) -> None:
        raise RuntimeError("bug")

    monkeypatch.setattr(hook_secret_scan, "_check", broken)
    code, err = guard("git commit -m x", repo)
    assert code == 2 and "could not check" in err
    assert guard("ls", repo) == (0, "")


@pytest.mark.parametrize(
    "cmd",
    [
        "git config --unse core.hooksPath",
        "git config --unset-al core.hooksPath",
        "timeout 60 bash <<'EOF'\ngit commit --no-verify -m x\nEOF",
        "docker exec -i box bash <<EOF\ngit commit --no-verify -m x\nEOF",
        "true && A=1\ncd {repo}\ngit commit -m x",
    ],
)
def test_abbreviated_flags_and_wrapped_interpreters_are_blocked(
    cmd: str, repo: Path, unguarded: Path
) -> None:
    where = unguarded if "{repo}" in cmd else repo
    allowed = "{repo}" in cmd  # the `cd` surely runs, so the guarded repo is the one checked
    assert (guard(cmd.replace("{repo}", str(repo)), where)[0] == 0) is allowed


@pytest.mark.parametrize(
    "cmd",
    [
        "git config --local core.hooksPath",
        "git config --type=path core.hooksPath",
        "git config --show-origin core.hooksPath",
        "uv run python - <<'EOF'\nprint('hello')\nEOF",
    ],
)
def test_scoped_reads_and_plain_scripts_are_allowed(cmd: str, repo: Path) -> None:
    assert guard(cmd, repo) == (0, "")


@pytest.mark.parametrize(
    "cmd",
    [
        # `#` inside quotes inside `"$( )"` is text, not a comment.
        'git commit -m "$(printf "fix: x\\n\\nCloses #12")" --no-verify',
        'git commit -m "$(echo "Fix #12")" -n && git push',
        'git commit -m "$(printf "%s\\n" "fix (#12)")" --no-verify',
        'echo "$(git log -1 --format="%h # %s")"; git commit --no-verify -m x',
        'echo "$(date +"%F # %T")" && git config core.hooksPath /dev/null',
        "git commit -m $'fix: don\\'t x\\n\\nFixes #12' --no-verify",
        "echo \\ # x; git commit -n -m x",
        "echo ${x:-a # b}; git commit -n -m x",
        # `<<` that starts no heredoc.
        "# use <<EOF here\ngit commit --no-verify -m x\ncat <<EOF\nx\nEOF",
        "echo '<<EOF'\ngit commit --no-verify -m x\ncat <<EOF\nx\nEOF",
        "x=$((1<<n))\ngit commit --no-verify -m x\nn",
        # Delimiters and bodies read as the shell does.
        "cat <<E'O'F\nx\nEOF\ngit commit --no-verify -m x",
        "cat <<EOF-1\nx\nEOF-1\ngit commit --no-verify -m x",
        "cat <<EOF\na\\\nEOF\n$(git commit -n)\nEOF",
        'cat <<EOF\n"`git commit -n`"\nEOF',
        "if bash <<EOF\ngit commit --no-verify -m x\nEOF\nthen true; fi",
        # Other ways to write the same words.
        "git commit $'\\x2dn' -m x",
        "git commit $'--no-verify' -m x",
        'echo "\\\\$(git commit -n)"',
        'echo "`git commit -m \\"a # b\\" -n`"',
        'echo "${x:-$(git commit -n)}"',
        "sudo -u me git $(echo commit) -n",
    ],
)
def test_nested_quotes_and_heredocs_hide_nothing(cmd: str, repo: Path) -> None:
    assert guard(cmd, repo)[0] == 2


@pytest.mark.parametrize(
    "cmd",
    [
        'MSG="$(printf "Closes #12")" && cd {bad} && git commit -m "$MSG"',
        "false && cd {good} && X=1\ngit commit -m x",
        "sudo -u me git -C $X unknown-alias",
    ],
)
def test_moves_after_nested_quotes_and_assignments(cmd: str, repo: Path, unguarded: Path) -> None:
    where = unguarded if "{good}" in cmd else repo
    text = cmd.replace("{bad}", str(unguarded)).replace("{good}", str(repo))
    assert guard(text, where)[0] == 2


@pytest.mark.parametrize(
    "cmd",
    [
        'git commit -m "$(printf "fix: x\\n\\nCloses #12")"',
        'git commit -m "$(printf "%s\\n" "it\'s (#12)")" && git push',
        "git commit -m $'fix: don\\'t x\\n\\nFixes #12 -n'",
        'git commit -m "$(cat <<\'EOF\'\nfix: it\'s (#12) "now"\n\nCloses #12 :)\nEOF\n)"',
        "git commit -m 'x' # don't use -n",
        "x=$((1 << 2)) && git commit -m x",
        'git commit -m "$((1 << 2)) things"',
        "cd $X && brew install git gh",
    ],
)
def test_ordinary_nested_quotes_are_allowed(cmd: str, repo: Path) -> None:
    assert guard(cmd, repo) == (0, "")


@pytest.mark.parametrize(
    "cmd",
    [
        "echo $$'\\' ; git commit -n -m x #'",
        'echo "$(case a in b) ;; esac)"; git ci',
        'cat <<"E\\$F"\nx\nE$F\ngit commit -n -m x\nE\\$F',
        "x=$[1<<2]\ngit commit -n -m x\n2]",
        "a[1<<2]=3\ngit commit -n -m x\n2]=3",
        "git commit $'\\455n' -m x",
        "echo `echo \\`git commit -n -m x\\``",
        "env -v git $X -m x",
        "npm exec git $X",
        # A subcommand only the shell knows could be an alias for a commit.
        "for c in status log; do git $c; done",
        'git "$@"',
    ],
)
def test_shell_text_that_cannot_be_followed_is_blocked(cmd: str, repo: Path) -> None:
    assert guard(cmd, repo)[0] == 2


@pytest.mark.parametrize(
    "cmd",
    [
        "echo $$ $# $? && git status",
        'x="$((1 << 2))"; git status',
        "command -v git && cd $X && command -v git gh",
        "echo `printf 'a\\n'` && git status",
        "echo it's done",
    ],
)
def test_followable_shell_text_is_allowed(cmd: str, repo: Path) -> None:
    assert guard(cmd, repo) == (0, "")


@pytest.mark.parametrize(
    "cmd",
    [
        "echo $$'a' ; git commit -n -m x",
        "echo \"$$(git status)\" && echo $$'\\' ; git commit -n -m '#'",
        "git comm{it,} -m x",
        "git comm?t -m x",
        'echo `echo "\\`git commit -n -m x\\`"`',
        "a[ 1 << 2 ]=3\ngit commit -n -m x\n2",
        "g''it commit -n 'x",
    ],
)
def test_remaining_shell_tricks_are_blocked(cmd: str, repo: Path) -> None:
    assert guard(cmd, repo)[0] == 2


def test_an_alias_that_cannot_be_followed_is_blocked(repo: Path) -> None:
    subprocess.run(
        ["git", "-C", str(repo), "config", "alias.odd", "!sh -c 'commit"], check=True, timeout=10
    )
    assert guard("git odd", repo)[0] == 2


@pytest.mark.parametrize(
    "cmd",
    [
        '[ "$x" = git ] && echo',
        'if [ "$x" = git ]; then echo 1; fi',
        'if grep -q git "$f"; then echo yes; fi',
        'for f in *.md; do grep -q git "$f" && echo "$f"; done',
        "find . -name '*.py' -exec grep -l git {} \\;",
        "git ls-files | xargs grep -n git *.md",
        "uv run pytest -k git tests/test_a.py::test_b",
        'gh issue list --label git --search "is:open bug"',
        'cp -r ~/git "$DEST"',
        "find ~/git -name '*.py'",
        "find . -name git -o -name '*.x'",
        "find . -path './git' -prune -o -name '*.py' -print",
        'timeout 60 find . -name git "$x"',
        'docker run --rm -v "$PWD":/git -w /git "$IMG" ls',
        'uv run ruff check git "$x"',
        "! grep -q TODO f && cd . && git commit -m x",
        "mkdir -p /tmp/zz9 && cd /tmp/zz9 && for t in git gh; do which $t; done",
    ],
)
def test_git_as_an_argument_is_not_a_git_command(cmd: str, repo: Path) -> None:
    assert guard(cmd, repo) == (0, "")


@pytest.mark.parametrize(
    "cmd",
    [
        "if true; then git $c; fi",
        "! git $c",
        "timeout 60 git $c",
        "ls | xargs -n1 git $c",
        "find . -exec git $c {} +",
        "find ~/git -execdir git $c {} +",
        "xargs /usr/bin/git $c",
        "uv run git $c",
        "uv run --with x git $c",
        "uv run timeout 60 git $c",
        "! cd {bad}; git commit -m x",
        "# it's\\\ngit commit --no-verify -m x\necho 'open",
        "sudo -u me git $c",
        "ksh -c 'git commit -n -m x'",
        "fish -c 'git commit -n -m x'",
        "! cd {bad} && git commit -m x",
        "grep -q x f || git commit -n -m x",
        'if grep -q git "$f"; then git commit -n -m x; fi',
    ],
)
def test_started_git_is_still_checked(cmd: str, repo: Path, unguarded: Path) -> None:
    assert guard(cmd.replace("{bad}", str(unguarded)), repo)[0] == 2
