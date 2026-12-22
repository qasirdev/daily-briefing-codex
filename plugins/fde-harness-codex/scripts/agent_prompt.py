#!/usr/bin/env python3
"""Print the instructions of a Codex agent, so any other tool can run the same agent.

agent_prompt.py NAME (--ref REF | --work-tree) [--root DIR]

For a review, pass the base branch as --ref. The agent is then read from that commit, so the
change under review cannot rewrite its own reviewer. --work-tree is for trying out an edit.
Needs Python 3.11 or later (`tomllib`); a person or an agent runs it, never a hook.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:
    sys.exit("agent_prompt.py needs Python 3.11 or later; try `uv run python`")

AGENTS = ".codex/agents"
GIT_TIMEOUT = 30


class Unusable(ValueError):
    """The agent files cannot be read, or do not say clearly which agent is meant."""


def _git(root: Path, *args: str) -> str:
    try:
        done = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            encoding="utf-8",
            timeout=GIT_TIMEOUT,
            check=False,
        )
    except (subprocess.TimeoutExpired, OSError, UnicodeDecodeError) as exc:
        raise Unusable(f"git {' '.join(args)}: {type(exc).__name__}") from exc
    if done.returncode != 0:
        raise Unusable(f"git {' '.join(args)}: {done.stderr.strip() or 'failed'}")
    return done.stdout


def agent_files(root: Path, ref: str | None) -> dict[str, str]:
    """Agent file texts by path, from the work tree or from the commit `ref`."""
    if ref is None:
        paths = sorted((root / AGENTS).glob("*.toml"))
        try:
            return {str(p): p.read_text(encoding="utf-8") for p in paths}
        except (OSError, UnicodeDecodeError) as exc:
            raise Unusable(f"an agent file cannot be read: {type(exc).__name__}") from exc
    commit = _git(root, "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}").strip()
    names = _git(root, "ls-tree", "--name-only", "--full-tree", commit, f"{AGENTS}/").splitlines()
    return {n: _git(root, "show", f"{commit}:{n}") for n in names if n.endswith(".toml")}


def prompts(files: dict[str, str]) -> dict[str, str]:
    found: dict[str, str] = {}
    for path, text in files.items():
        try:
            data = tomllib.loads(text)
            name, instructions = data["name"], data["developer_instructions"]
        except (tomllib.TOMLDecodeError, KeyError) as exc:
            raise Unusable(f"{path} is not a valid agent file") from exc
        if not (isinstance(name, str) and isinstance(instructions, str) and instructions.strip()):
            raise Unusable(f"{path} is not a valid agent file")
        if name in found:
            raise Unusable(f"two agents are named {name!r}")
        found[name] = instructions
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--ref", help="read the agent from this commit, such as origin/main")
    source.add_argument("--work-tree", action="store_true", help="read the local files")
    args = parser.parse_args(argv)
    try:
        known = prompts(agent_files(args.root, args.ref))
        if args.name not in known:
            names = ", ".join(known) or "none"
            raise Unusable(f"no agent named {args.name!r}; known agents: {names}")
    except Unusable as exc:
        print(exc, file=sys.stderr)
        return 1
    print(known[args.name].strip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
