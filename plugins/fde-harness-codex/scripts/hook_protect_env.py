#!/usr/bin/env python3
"""PreToolUse hook: keep agents away from `.env` files and the keychain (standing rule 12).

A fast, text-level check on Bash commands and on the file paths of a patch. It may over-match
(a harmless command that merely names `.env`). Accepted residuals: obfuscated names (`.e''nv`),
variables and globs (`.e*`); `op` behind wrappers that take flags (`sudo -u x op`). The
references-only `.env` is the other layer: it holds no secret to leak.
"""

from __future__ import annotations

import os
import re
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


def main(stdin: TextIO, err: TextIO) -> int:
    payload = read_payload(stdin)
    tool, command = tool_command(payload)
    blocked = False
    if tool == "Bash":
        blocked = names_env_file(command) or is_secret_store_command(command)
    elif tool == "apply_patch":
        cwd = payload_cwd(payload)
        blocked = any(
            names_env_file(p.path) or _resolves_to_env(p.path, cwd) for p in patch_paths(command)
        )
    if blocked:
        err.write(MESSAGE + "\n")
        return BLOCKED
    return ALLOWED


if __name__ == "__main__":
    sys.exit(main(sys.stdin, sys.stderr))
