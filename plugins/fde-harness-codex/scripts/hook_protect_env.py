#!/usr/bin/env python3
"""PreToolUse hook: keep agents away from `.env` files and the keychain (standing rule 12).

A fast, text-level check on Bash commands and on the file paths of a patch. It may over-match
(a harmless command that merely names `.env`). A word that is a symlink to such a file, seen
from the session's folder, counts too. Accepted residuals: obfuscated names (`.e''nv`), variables
and globs (`.e*`); a symlink reached after a `cd`; `op` started by a script or another program. The
references-only `.env` is the other layer: it holds no secret to leak.
"""

from __future__ import annotations

import os
import re
import shlex
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import TextIO

sys.path.insert(0, str(Path(__file__).resolve().parent))

from hook_secret_scan import KEYWORDS, LAUNCHERS, SHELLS, WRAPPERS  # noqa: E402
from hooklib import patch_paths, payload_cwd, read_payload, tool_command  # noqa: E402
from shell_reader import substitution_bodies  # noqa: E402

PASS_ON = {*KEYWORDS, *WRAPPERS, *LAUNCHERS, "{"}  # what follows may be the program

BLOCKED = 2
ALLOWED = 0
ENV_TOKEN = re.compile(r"(?<![\w.])\.env(?:rc)?(?:\.[\w-]+)?(?![\w])", re.IGNORECASE)
KEYCHAIN_READ = re.compile(  # even where it does not look like a command
    r"\bsecurity\s+(?:find-generic-password|find-internet-password|dump-keychain"
    r"|export|find-key|find-certificate)\b"
)
SECRET_PROGRAMS = {"op", "security"}
PUNCTUATION = set("();<>|&")
ASSIGNMENT = re.compile(r"^\w+\+?=")
DURATION = re.compile(r"^[\d.]+[smhd]?$")
MAX_DEPTH = 5
MESSAGE = (
    "Blocked by standing rule 12: secrets live in the macOS Keychain and `.env` holds only "
    "references; agents never read `.env`/`.envrc` or query the keychain. "
    "See `.env.example` for variable names."
)


def names_env_file(text: str) -> bool:
    """True if text has a `.env`, `.envrc` or `.env.<suffix>` token other than `.env.example`."""
    return any(m.group(0).lower() != ".env.example" for m in ENV_TOKEN.finditer(text))


def _programs(command: str, depth: int = 0) -> Iterator[tuple[str, str]]:
    """Every program the command may start, with the word after it."""
    if depth > MAX_DEPTH:
        return
    for body in substitution_bodies(command):
        yield from _programs(body, depth + 1)
    words = [*_split(command.replace("\\\n", "").replace("\n", " ; ")), ""]
    ready, after_flag, after_redirect, in_shell = True, False, False, False
    for i, word in enumerate(words[:-1]):
        if set(word) <= PUNCTUATION:
            after_redirect = "<" in word or ">" in word
            if not after_redirect:
                ready, after_flag, in_shell = True, False, False
            continue
        if after_redirect:
            after_redirect = False
            continue
        base, following = os.path.basename(word), words[i + 1]
        in_shell = in_shell or base in SHELLS
        if base == "eval" or (in_shell and word[:1] == "-" and word[-1:] == "c"):
            yield from _programs(following, depth + 1)
        if not ready:
            continue
        if word[:1] == "-":
            after_flag = True
        elif not (ASSIGNMENT.match(word) or DURATION.match(word) or base in PASS_ON):
            yield base, following
            # A word after a flag may be the flag's value, as in `sudo -u me op`.
            ready, after_flag = after_flag, False


def is_secret_store_command(command: str) -> bool:
    """True for the macOS `security` tool (except its help) and for any `op` invocation."""
    return KEYCHAIN_READ.search(command) is not None or any(
        program in SECRET_PROGRAMS and (program, following) != ("security", "help")
        for program, following in _programs(command)
    )


def _resolves_to_env(path: str, cwd: Path) -> bool:
    """Check the name behind any symlink, without opening the file."""
    try:
        return names_env_file(os.path.basename(os.path.realpath(cwd / path)))
    except (OSError, ValueError):
        return False


def _split(command: str) -> list[str]:
    lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        return list(lexer)
    except ValueError:  # unbalanced quotes
        return re.split(r"[\s;|&<>()\"'`]+", command)


def _words(command: str) -> list[str]:
    """The words of a shell command, also split at `=` so `--file=x` yields `x`."""
    return [part for word in _split(command) for part in (word, *word.split("=")[1:]) if part]


def main(stdin: TextIO, err: TextIO) -> int:
    payload = read_payload(stdin)
    tool, command = tool_command(payload)
    blocked = False
    cwd = payload_cwd(payload)
    if tool == "Bash":
        blocked = (
            names_env_file(command)
            or is_secret_store_command(command)
            or any(_resolves_to_env(word, cwd) for word in _words(command))
        )
    elif tool == "apply_patch":
        blocked = any(
            names_env_file(p.path) or _resolves_to_env(p.path, cwd) for p in patch_paths(command)
        )
    if blocked:
        err.write(MESSAGE + "\n")
        return BLOCKED
    return ALLOWED


if __name__ == "__main__":
    sys.exit(main(sys.stdin, sys.stderr))
