from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from check_context_budget import find_violations

SCRIPT = Path(__file__).parent.parent / "scripts" / "check_context_budget.py"


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def run(root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(root)], capture_output=True, text=True, timeout=30
    )


def test_files_at_their_limits_pass(tmp_path: Path) -> None:
    write(tmp_path / "AGENTS.md", "l\n" * 80)
    write(tmp_path / "a/AGENTS.md", "l\n" * 60)
    assert find_violations(tmp_path) == []


def test_limits_are_80_root_and_60_nested(tmp_path: Path) -> None:
    write(tmp_path / "AGENTS.md", "l\n" * 81)
    write(tmp_path / "a/AGENTS.md", "l\n" * 61)
    assert [(v.size, v.limit) for v in find_violations(tmp_path)] == [(81, 80), (61, 60)]


def test_chain_over_32_kib_is_reported(tmp_path: Path) -> None:
    write(tmp_path / "AGENTS.md", "x" * 20_000)
    leaf = write(tmp_path / "a/AGENTS.md", "y" * 13_000)
    [v] = find_violations(tmp_path)
    assert (v.path, v.size, v.limit) == (leaf, 33_000, 32_768)
    assert v.reason == "bytes in the AGENTS.md chain"


def test_chain_counts_bytes_not_characters(tmp_path: Path) -> None:
    write(tmp_path / "AGENTS.md", "é" * 16_385)
    [v] = find_violations(tmp_path)
    assert v.size == 32_770


def test_siblings_are_separate_chains(tmp_path: Path) -> None:
    write(tmp_path / "AGENTS.md", "x" * 2_000)
    write(tmp_path / "a/AGENTS.md", "y" * 20_000)
    write(tmp_path / "b/AGENTS.md", "z" * 20_000)
    assert find_violations(tmp_path) == []


def test_chain_skips_folders_without_a_file(tmp_path: Path) -> None:
    write(tmp_path / "AGENTS.md", "x" * 20_000)
    leaf = write(tmp_path / "a/b/c/AGENTS.md", "y" * 13_000)
    assert [v.path for v in find_violations(tmp_path)] == [leaf]


def test_vendor_and_private_dirs_are_ignored(tmp_path: Path) -> None:
    for d in ["node_modules/p", ".venv/p", ".git/p", "docs/assets/p"]:
        write(tmp_path / d / "AGENTS.md", "l\n" * 500)
    assert find_violations(tmp_path) == []


def test_crlf_and_missing_final_newline(tmp_path: Path) -> None:
    (tmp_path / "AGENTS.md").write_bytes(b"a\r\n" * 79 + b"last")
    assert find_violations(tmp_path) == []


def test_cli_exit_codes_and_message(tmp_path: Path) -> None:
    assert run(tmp_path).returncode == 0
    path = write(tmp_path / "AGENTS.md", "l\n" * 81)
    bad = run(tmp_path)
    assert bad.returncode == 1
    assert bad.stdout == f"{path}: 81 > 80 (lines in the root AGENTS.md)\n"
