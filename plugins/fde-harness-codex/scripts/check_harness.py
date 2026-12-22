#!/usr/bin/env python3
"""Check that a repo's Codex files are well formed: config, agents, skills, hooks, plugins.

Codex skips or ignores many malformed files, so mistakes here would otherwise go unnoticed.
Needs Python 3.11 or later (`tomllib`); it runs in `make check`, not in a hook.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    import tomllib
except ModuleNotFoundError:
    sys.exit("check_harness.py needs Python 3.11 or later")

# Documented lifecycle events: https://learn.chatgpt.com/docs/hooks
HOOK_EVENTS = {
    "Interrupt", "PermissionRequest", "PostToolUse", "PreToolUse", "SessionEnd", "SessionStart",
    "Stop", "SubagentStart", "SubagentStop", "UserPromptSubmit",
}  # fmt: skip
PROJECT_IGNORED = {
    "apps_mcp_product_sku", "chatgpt_base_url", "experimental_realtime_ws_base_url",
    "model_provider", "model_providers", "notify", "openai_base_url", "otel", "profile",
    "profiles",
}  # fmt: skip
AGENT_IGNORED = {"approval_policy", "mcp_servers", "model_provider", "sandbox_mode"}
REPO_PREFIX = "$(git rev-parse --show-toplevel)/"
PLUGIN_PREFIX = "${PLUGIN_ROOT}/"
ROOTS = r"(?:\$\(git rev-parse --show-toplevel\)|\$\{PLUGIN_ROOT\})/"
SCRIPT = re.compile(rf'"({ROOTS}[^"]+)"|({ROOTS}[^"\s;&|]+)')
FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---(?:\n|\Z)", re.DOTALL)
KEY = re.compile(r"^[A-Za-z][\w-]*$")
SINGLE_QUOTED = re.compile(r"^'(?:[^']|'')*'$")
PLAIN_TEXT = re.compile(r"^[^\s\-?:,\[\]{}#&*!|>'\"%@`]")
NOT_TEXT = re.compile(r": |:$| #|^(?:true|false|yes|no|on|off|null|~|[\d.]+)$", re.IGNORECASE)


@dataclass(frozen=True)
class Problem:
    path: Path
    message: str


class Malformed(ValueError):
    """The file cannot be read as the format it should have."""


def _toml(path: Path) -> dict[str, Any]:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise Malformed("is not valid TOML") from exc


def _json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise Malformed("is not valid JSON") from exc
    if not isinstance(data, dict):
        raise Malformed("must be a JSON object")
    return data


def _missing(data: dict[str, Any], keys: tuple[str, ...]) -> list[str]:
    def filled(value: Any) -> bool:
        return isinstance(value, str) and bool(value.strip())

    return [f"needs a non-empty {key}" for key in keys if not filled(data.get(key))]


def _ignored(data: dict[str, Any], keys: set[str]) -> list[str]:
    return [f"sets {key}, which Codex ignores" for key in sorted(keys & set(data))]


def _config(path: Path) -> list[str]:
    return _ignored(_toml(path), PROJECT_IGNORED)


def _settings(path: Path) -> list[str]:
    _json(path)  # every key is optional; the scripts that read them check their values
    return []


def _agent(path: Path) -> list[str]:
    data = _toml(path)
    required = ("name", "description", "developer_instructions")
    return _missing(data, required) + _ignored(data, AGENT_IGNORED)


def _text(value: str) -> str | None:
    """The text of a one-line YAML value, or None when it is not plainly a text."""
    if value[:1] == '"':
        try:
            text = json.loads(value)
        except ValueError:
            return None
        return text if isinstance(text, str) else None
    if value[:1] == "'":
        return value[1:-1].replace("''", "'") if SINGLE_QUOTED.match(value) else None
    return value if PLAIN_TEXT.match(value) and not NOT_TEXT.search(value) else None


def _skill(path: Path) -> list[str]:
    """Front matter must be `key: text` lines, a part of YAML that every reader agrees on."""
    match = FRONT_MATTER.match(path.read_text(encoding="utf-8", errors="replace"))
    if match is None:
        return ["needs front matter"]
    fields: dict[str, Any] = {}
    problems: list[str] = []
    for number, line in enumerate(match.group(1).splitlines(), start=2):
        key, _, value = line.partition(": ")
        text = _text(value.strip()) if KEY.match(key) else None
        if text is None:
            problems.append(f"line {number} is not a simple `key: text` line")
        else:
            fields[key] = text
    problems += _missing(fields, ("name", "description"))
    name = fields.get("name")
    if name and name != path.parent.name:
        problems.append(f"name {name!r} differs from its folder")
    return problems


def _is_pattern(value: Any) -> bool:
    try:
        re.compile(value)
    except (re.error, TypeError):
        return False
    return True


def _group(event: str, group: Any) -> Iterator[str]:
    """Codex drops the whole file when one entry is malformed, and every guard with it."""
    entries = group.get("hooks") if isinstance(group, dict) else None
    if not isinstance(entries, list) or not entries:
        yield f"{event} has a group without a hooks list"
        return
    if not _is_pattern(group.get("matcher", "")):
        yield f"{event} has a matcher that is not a regular expression"
    for entry in entries:
        hook = entry if isinstance(entry, dict) else {}
        if hook.get("type") != "command":
            yield f"{event} has a hook whose type is not 'command'"
        if _missing(hook, ("command",)):
            yield f"{event} has a hook without a command"
        timeout = hook.get("timeout", 1)
        if type(timeout) is not int or timeout < 1:
            yield f"{event} has a hook whose timeout is not a whole number of seconds"


def _hooks(path: Path, repo: Path, plugin: Path | None) -> list[str]:
    events = _json(path).get("hooks")
    if not isinstance(events, dict):
        return ["needs a hooks object"]
    problems = [f"has an unknown event {e!r}" for e in events if e not in HOOK_EVENTS]
    for event, groups in events.items():
        if isinstance(groups, list):
            problems += [problem for group in groups for problem in _group(event, group)]
        else:
            problems.append(f"{event} must be a list of groups")
    for quoted, bare in SCRIPT.findall(json.dumps(events).replace('\\"', '"')):
        script = quoted or bare
        if script.startswith(REPO_PREFIX):
            relative, base = script[len(REPO_PREFIX) :], repo
        else:
            relative, base = script[len(PLUGIN_PREFIX) :], plugin or repo
        if not (base / relative).is_file():
            problems.append(f"starts a missing script {relative}")
    return problems


def _plugin(path: Path) -> list[str]:
    return _missing(_json(path), ("name", "version", "description"))


def _marketplace(path: Path, repo: Path) -> list[str]:
    data = _json(path)
    problems = _missing(data, ("name",))
    entries = data.get("plugins")
    if not isinstance(entries, list):
        return [*problems, "needs a plugins list"]
    for entry in entries:
        name = entry.get("name") if isinstance(entry, dict) else None
        source = entry.get("source") if isinstance(entry, dict) else None
        where = source.get("path") if isinstance(source, dict) else None
        if not isinstance(name, str) or not isinstance(where, str):
            problems.append("has an entry without a name and a source path")
            continue
        manifest = repo / where / ".codex-plugin" / "plugin.json"
        if not manifest.is_file():
            problems.append(f"lists {name!r} at {where}, which has no plugin.json")
            continue
        try:
            actual = _json(manifest).get("name")
        except Malformed:
            continue  # reported against the manifest itself
        if actual != name:
            problems.append(f"lists {name!r}, but that plugin is named {actual!r}")
    return problems


def _duplicate_agents(paths: list[Path]) -> Iterator[Problem]:
    seen: set[str] = set()
    for path in paths:
        try:
            name = _toml(path).get("name")
        except Malformed:
            continue
        if isinstance(name, str) and name in seen:
            yield Problem(path, f"repeats the agent name {name!r}")
        elif isinstance(name, str) and name:
            seen.add(name)


def find_problems(root: Path) -> list[Problem]:
    codex = root / ".codex"
    agents = sorted((codex / "agents").glob("*.toml"))
    plugins = sorted(p for p in root.glob("plugins/*") if p.is_dir())
    jobs: list[tuple[Path, Any]] = [
        (codex / "config.toml", _config),
        (codex / "fde-harness.json", _settings),
        (codex / "hooks.json", lambda p: _hooks(p, root, None)),
        (root / ".agents" / "plugins" / "marketplace.json", lambda p: _marketplace(p, root)),
        *((path, _agent) for path in agents),
        *((path, _skill) for path in sorted(root.glob(".agents/skills/*/SKILL.md"))),
    ]
    for plugin in plugins:
        jobs += [
            (plugin / ".codex-plugin" / "plugin.json", _plugin),
            (plugin / "hooks" / "hooks.json", lambda p, here=plugin: _hooks(p, root, here)),
            *((path, _skill) for path in sorted(plugin.glob("skills/*/SKILL.md"))),
            *((path, _agent) for path in sorted(plugin.glob("templates/agents/*.toml"))),
        ]
    problems: list[Problem] = []
    for path, check in jobs:
        if not path.is_file():
            continue
        try:
            problems += [Problem(path, message) for message in check(path)]
        except Malformed as exc:
            problems.append(Problem(path, str(exc)))
    return problems + list(_duplicate_agents(agents))


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    problems = find_problems(Path(args[0]) if args else Path.cwd())
    for problem in problems:
        print(f"{problem.path}: {problem.message}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
