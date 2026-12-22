#!/usr/bin/env python3
"""Check that AGENTS.md files stay within their line budgets and Codex's byte limit.

Codex joins every AGENTS.md from the repo root down to the working folder and stops at
`project_doc_max_bytes` (32 KiB by default), so rules past that point are silently lost.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

NAME = "AGENTS.md"
SKIP_PARTS = {".git", "node_modules", ".venv"}
ROOT_LINES = 80
NESTED_LINES = 60
CHAIN_BYTES = 32 * 1024


@dataclass(frozen=True)
class Violation:
    path: Path
    size: int
    limit: int
    reason: str


def _skipped(rel: Path) -> bool:
    return bool(SKIP_PARTS & set(rel.parts)) or rel.parts[:2] == ("docs", "assets")


def _chain_bytes(path: Path, root: Path) -> int:
    folders = [path.parent, *path.parent.parents]
    folders = folders[: folders.index(root) + 1]
    files = [folder / NAME for folder in folders]
    return sum(file.stat().st_size for file in files if file.is_file())


def find_violations(root: Path) -> list[Violation]:
    violations: list[Violation] = []
    for path in sorted(root.rglob(NAME)):
        rel = path.relative_to(root)
        if not path.is_file() or _skipped(rel):
            continue
        lines = len(path.read_text(encoding="utf-8", errors="replace").splitlines())
        is_root = len(rel.parts) == 1
        limit = ROOT_LINES if is_root else NESTED_LINES
        if lines > limit:
            where = "the root" if is_root else "a nested"
            violations.append(Violation(path, lines, limit, f"lines in {where} {NAME}"))
        chain = _chain_bytes(path, root)
        if chain > CHAIN_BYTES:
            violations.append(Violation(path, chain, CHAIN_BYTES, f"bytes in the {NAME} chain"))
    return violations


def main(argv: list[str]) -> int:
    root = Path(argv[1]) if len(argv) > 1 else Path.cwd()
    violations = find_violations(root)
    for v in violations:
        print(f"{v.path}: {v.size} > {v.limit} ({v.reason})")
    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
