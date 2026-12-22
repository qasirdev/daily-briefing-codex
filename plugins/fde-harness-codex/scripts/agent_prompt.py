#!/usr/bin/env python3
"""Print the instructions of a Codex agent, so any other tool can run the same agent.

agent_prompt.py NAME [--root DIR]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import tomllib


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    args = parser.parse_args(argv)
    prompts: dict[str, str] = {}
    for path in sorted((args.root / ".codex" / "agents").glob("*.toml")):
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        prompts[data["name"]] = data["developer_instructions"]
    if args.name not in prompts:
        known = ", ".join(prompts) or "none"
        print(f"no agent named {args.name!r}; known agents: {known}", file=sys.stderr)
        return 1
    print(prompts[args.name].strip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
