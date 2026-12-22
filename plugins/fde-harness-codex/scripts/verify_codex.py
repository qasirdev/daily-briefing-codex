#!/usr/bin/env python3
"""Drive the real Codex CLI, logged out, to prove that it loads this repo's harness.

verify_codex.py --codex PATH [--root DIR]

Everything runs against a temporary copy of the repo and a new, empty home, so the developer's
own Codex setup is neither read nor changed. No login, API key or model call is involved.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterator
from functools import partial
from pathlib import Path
from typing import Any

import tomllib

TIMEOUT = 60
MARKETPLACE = Path(".agents") / "plugins" / "marketplace.json"
MANUAL_ONLY = "allow_implicit_invocation: false"
RULES_FILE = Path(".codex") / "rules" / "default.rules"
# Sample commands and the decision `default.rules` must give. None: no rule matches.
RULES: list[tuple[list[str], str | None]] = [
    (["gh", "pr", "view", "7"], "prompt"),
    (["gh", "pr", "view", "https://example.com/a/b/pull/1"], "prompt"),
    (["gh", "pr", "checks", "7"], "prompt"),
    (["gh", "run", "view", "7"], "prompt"),
    (["gh", "run", "list"], "prompt"),
    (["git", "push"], "prompt"),
    (["gh", "pr", "create"], "prompt"),
    (["gh", "pr", "merge", "7"], "prompt"),
    (["uv", "add", "httpx"], "prompt"),
    (["git", "push", "--force"], "forbidden"),
    (["git", "push", "-f"], "forbidden"),
    (["git", "commit", "--no-verify"], "forbidden"),
    (["git", "config", "core.hooksPath", "x"], "forbidden"),
    (["gh", "release", "create", "v1"], "forbidden"),
    (["gh", "secret", "set", "X"], "forbidden"),
    (["gh", "repo", "edit"], "forbidden"),
    (["security", "find-generic-password"], "forbidden"),
    (["security", "find-internet-password"], "forbidden"),
    (["security", "dump-keychain"], "forbidden"),
    (["op", "read", "x"], "forbidden"),
    (["ls"], None),
    (["make", "check"], None),
]

Check = tuple[str, Callable[[], str | None]]  # name, and a problem or None


class CodexFailed(RuntimeError):
    """The CLI exited with an error or printed something unexpected."""


def isolated_env(home: Path) -> dict[str, str]:
    """Only PATH survives from the caller: no keys, no user config, no real home."""
    codex_home = home / ".codex"
    codex_home.mkdir(parents=True, exist_ok=True)
    return {
        "PATH": os.environ.get("PATH", os.defpath),
        "HOME": str(home),
        "CODEX_HOME": str(codex_home),
        "TMPDIR": str(home),
    }


def copy_repo(root: Path, target: Path) -> None:
    """Copy what git tracks or would track, and make the copy a repo of its own."""
    listed = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-coz", "--exclude-standard"],
        capture_output=True,
        text=True,
        timeout=TIMEOUT,
        check=True,
    )
    for name in filter(None, listed.stdout.split("\0")):
        source = root / name
        if source.is_file() and not source.is_symlink():
            (target / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target / name)
    subprocess.run(["git", "init", "-q", str(target)], timeout=TIMEOUT, check=True)


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


class Verifier:
    def __init__(self, codex: Path, repo: Path, home: Path) -> None:
        self.codex, self.repo, self.home = codex, repo, home
        self.env = isolated_env(home)
        trust = f'[projects.{json.dumps(str(repo))}]\ntrust_level = "trusted"\n'
        (home / ".codex" / "config.toml").write_text(trust, encoding="utf-8")
        self._prompts: dict[Path, str] = {}

    def run(self, *args: str, cwd: Path | None = None) -> Any:
        try:
            return json.loads(self.output(*args, cwd=cwd))
        except ValueError as exc:
            raise CodexFailed("did not print JSON") from exc

    def output(self, *args: str, cwd: Path | None = None) -> str:
        try:
            done = subprocess.run(
                [str(self.codex), *args],
                cwd=cwd or self.repo,
                env=self.env,
                capture_output=True,
                text=True,
                timeout=TIMEOUT,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise CodexFailed(f"timed out after {TIMEOUT}s") from exc
        if done.returncode != 0:
            detail = (done.stderr.strip().splitlines() or ["no error output"])[0]
            raise CodexFailed(f"exit {done.returncode}: {detail}")
        return done.stdout

    def prompt(self, folder: Path) -> str:
        """Everything a model would be shown for a session started in `folder`."""
        if folder not in self._prompts:
            shown = self.run("debug", "prompt-input", "hello", cwd=folder)
            self._prompts[folder] = "\n".join(_strings(shown))
        return self._prompts[folder]

    def rule(self, argv: list[str], want: str | None) -> str | None:
        got = self.run("execpolicy", "check", "--rules", str(RULES_FILE), "--", *argv)
        decision = got.get("decision") if isinstance(got, dict) else None
        return None if decision == want else f"expected {want}, got {decision}"

    def shows(self, folder: Path, text: str) -> str | None:
        return None if text in self.prompt(folder) else f"not shown: {text[:60]!r}"

    def installed(self, name: str, version: str) -> str | None:
        """Install the plugin from this repo's marketplace, as a stranger would."""
        market = _json(self.repo / MARKETPLACE)["name"]
        self.output("plugin", "marketplace", "add", str(self.repo))
        self.output("plugin", "add", f"{name}@{market}")
        entries = self.run("plugin", "list", "--json")["installed"]
        found = [(e["name"], e["marketplaceName"], e["version"], e["enabled"]) for e in entries]
        return None if found == [(name, market, version, True)] else f"got {found}"

    def offers(self, folder: Path, skill: str, want: bool) -> str | None:
        shown = f"{skill}:" in self.prompt(folder)
        return None if shown == want else ("not offered" if want else "offered to the model")

    def no_login(self) -> str | None:
        return "auth.json was created" if (self.home / ".codex" / "auth.json").exists() else None

    def agents(self) -> Iterator[tuple[str, str]]:
        for path in sorted((self.repo / ".codex" / "agents").glob("*.toml")):
            agent = tomllib.loads(path.read_text(encoding="utf-8"))
            yield agent["name"], agent["description"]

    def skills(self) -> Iterator[tuple[str, str]]:
        for path in sorted((self.repo / ".agents" / "skills").glob("*/SKILL.md")):
            yield path.parent.name, _description(path)

    def checks(self) -> Iterator[Check]:
        for argv, want in RULES:
            yield f"rule: {' '.join(argv)}", partial(self.rule, argv, want)
        always = [(f"skill {name}", text) for name, text in self.skills()]
        always += [(f"agent {name}", text) for name, text in self.agents()]
        rules = {
            path.parent: path
            for path in sorted(self.repo.rglob("AGENTS.md"))
            if "templates" not in path.relative_to(self.repo).parts
        }
        for folder in rules:
            here = folder.relative_to(self.repo).as_posix()
            # A session in this folder must get every rules file above it too.
            for path in (rules[up] for up in (folder, *folder.parents) if up in rules):
                # The last line proves that the whole file arrived, not only its start.
                last = path.read_text(encoding="utf-8").strip().splitlines()[-1]
                name = path.relative_to(self.repo).as_posix()
                yield f"{here} loads {name}", partial(self.shows, folder, last)
            for name, text in always:
                yield f"{here} loads {name}", partial(self.shows, folder, text)
        yield from self.plugin_checks()
        yield "no login is stored", self.no_login

    def plugin_checks(self) -> Iterator[Check]:
        if not (self.repo / MARKETPLACE).is_file():
            return
        empty = self.home / "empty-repo"  # a repo with none of this one's files
        subprocess.run(["git", "init", "-q", str(empty)], timeout=TIMEOUT, check=True)
        for entry in _json(self.repo / MARKETPLACE)["plugins"]:
            name, plugin = entry["name"], self.repo / entry["source"]["path"]
            version = _json(plugin / ".codex-plugin" / "plugin.json")["version"]
            yield f"installs plugin {name} {version}", partial(self.installed, name, version)
            for skill in sorted(plugin.glob("skills/*/SKILL.md")):
                full = f"{name}:{skill.parent.name}"
                policy = skill.parent / "agents" / "openai.yaml"
                manual = policy.is_file() and MANUAL_ONLY in policy.read_text(encoding="utf-8")
                label = f"keeps skill {full} for a person" if manual else f"offers skill {full}"
                yield label, partial(self.offers, empty, full, not manual)


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _description(skill: Path) -> str:
    for line in skill.read_text(encoding="utf-8").splitlines():
        if line.startswith("description:"):
            return line.partition(":")[2].strip()
    raise CodexFailed(f"{skill} has no description")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex", type=Path, required=True)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    args = parser.parse_args(argv)
    codex = args.codex.absolute()
    if not os.access(codex, os.X_OK):
        print(f"codex-check: {args.codex} is not an executable file", file=sys.stderr)
        return 1
    failures = 0
    with tempfile.TemporaryDirectory(prefix="codex-check-") as tmp:
        base = Path(tmp).resolve()
        repo = base / "repo"
        copy_repo(args.root.resolve(), repo)
        for name, check in Verifier(codex, repo, base / "home").checks():
            try:
                problem = check()
            except CodexFailed as exc:
                problem = str(exc)
            failures += problem is not None
            print(f"ok {name}" if problem is None else f"FAILED {name}: {problem}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
