#!/usr/bin/env python3
"""PreToolUse hook: keep agents away from `.env` files and the keychain (standing rule 12).

A fast, text-level check on Bash commands and on the file paths of a patch. It may over-match
(a harmless command that merely names `.env`). A word that is a symlink to such a file, seen
from the session's folder, counts too. Accepted residuals: obfuscated names (`.e''nv`), variables
and globs (`.e*`); a symlink reached after a `cd`; `op` behind wrappers that take flags
(`sudo -u x op`). The
references-only `.env` is the other layer: it holds no secret to leak.
"""

from __future__ import annotations

import os
import re
import shlex
import sys
from pathlib import Path
from typing import TextIO

sys.path.insert(0, str(Path(__file__).resolve().parent))

from hooklib import patch_paths, payload_cwd, read_payload, tool_command  # noqa: E402

BLOCKED = 2
ALLOWED = 0
ENV_TOKEN = re.compile(r"(?<![\w.])\.env(?:rc)?(?:\.[\w-]+)?(?![\w])", re.IGNORECASE)
SECRET_STORE = re.compile(
    r"\bsecurity\s+(?:find-generic-password|find-internet-password|dump-keychain"
    r"|export|find-key|find-certificate)\b"
    r"|(?:^|[;&|(`\n]|\$\()\s*(?:(?:\w+=\S*|sudo|env|command|nohup|xargs|exec|time)\s+)*"
    r"(?:\S*/)?op(?:\s|$)",
    re.MULTILINE,
)
MESSAGE = (
    "Blocked by standing rule 12: secrets live in the macOS Keychain and `.env` holds only "
    "references; agents never read `.env`/`.envrc` or query the keychain. "
    "See `.env.example` for variable names."
)


def names_env_file(text: str) -> bool:
    """True if text has a `.env`, `.envrc` or `.env.<suffix>` token other than `.env.example`."""
    return any(m.group(0).lower() != ".env.example" for m in ENV_TOKEN.finditer(text))


def is_secret_store_command(command: str) -> bool:
    """True for keychain reads (`security ...`) or any `op` invocation."""
    return SECRET_STORE.search(command) is not None


def _resolves_to_env(path: str, cwd: Path) -> bool:
    """Check the name behind any symlink, without opening the file."""
    try:
        return names_env_file(os.path.basename(os.path.realpath(cwd / path)))
    except (OSError, ValueError):
        return False


def _words(command: str) -> list[str]:
    """The words of a shell command, also split at `=` so `--file=x` yields `x`."""
    lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        words = list(lexer)
    except ValueError:  # unbalanced quotes
        words = re.split(r"[\s;|&<>()\"'`]+", command)
    return [part for word in words for part in (word, *word.split("=")[1:]) if part]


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
