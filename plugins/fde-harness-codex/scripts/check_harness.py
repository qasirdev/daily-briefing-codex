#!/usr/bin/env python3
"""Check that a repo's Codex files are well formed: config, agents, skills, hooks, plugins.

Codex skips or ignores many malformed files, so mistakes here would otherwise go unnoticed. The
check is stricter than Codex where that keeps it simple: an unknown key is refused as a likely
typo, skill front matter must be plain `key: text` lines, and a marketplace may list only plugins
in its own repo.
Needs Python 3.11 or later (`tomllib`); it runs in `make check`, not in a hook.
"""

from __future__ import annotations

import json
import re
import shlex
import sys
from collections.abc import Callable, Iterator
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
# Both ways to name the folder that holds a hook's script, swapped for one character each.
REPO_ROOT, PLUGIN_ROOT = "\ue000", "\ue001"
ROOTS = {
    re.compile(r"\$\((?:PATH=[^;)]*; *)?git rev-parse --show-toplevel\)"): REPO_ROOT,
    re.compile(r"\$\{PLUGIN_ROOT\}|\$PLUGIN_ROOT\b"): PLUGIN_ROOT,
}
UNSUPPORTED_PATTERN = re.compile(r"\(\?(?:[=!>(]|<[=!]|P=)|\\[1-9]")  # Codex uses Rust's `regex`
MAX_TIMEOUT = 86_400
INSTALLATION = {"AVAILABLE", "INSTALLED_BY_DEFAULT", "NOT_AVAILABLE"}
AUTHENTICATION = {"ON_INSTALL", "ON_USE"}
FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---(?:\n|\Z)", re.DOTALL)
KEY = re.compile(r"^[A-Za-z][\w-]*$")
SINGLE_QUOTED = re.compile(r"^'(?:[^']|'')*'$")
PLAIN_TEXT = re.compile(r"^[^\W\d_]")  # begins with a letter
NOT_TEXT = re.compile(r": |:$| #|^(?:true|false|yes|no|on|off|null|y|n)$", re.IGNORECASE)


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


def _once(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    found: dict[str, Any] = {}
    for key, value in pairs:
        if key in found:
            raise Malformed(f"repeats the key {key!r}")
        found[key] = value
    return found


def _json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_once)
    except Malformed:
        raise
    except (ValueError, RecursionError) as exc:
        raise Malformed("is not valid JSON") from exc
    if not isinstance(data, dict):
        raise Malformed("must be a JSON object")
    return data


def _is_text(value: Any) -> bool:
    return isinstance(value, str)


def _is_texts(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _is_object(value: Any) -> bool:
    return isinstance(value, dict)


def _is_flag(value: Any) -> bool:
    return isinstance(value, bool)


def _is_folder_path(value: Any) -> bool:
    return isinstance(value, str) and value.startswith("./")


Shape = dict[str, tuple[Callable[[Any], bool], str]]
TEXT = (_is_text, "text")
TEXTS = (_is_texts, "a list of texts")
OBJECT = (_is_object, "an object")
ANYTHING = (lambda _: True, "")
HOOK: Shape = {
    "type": ANYTHING,  # these three have their own checks
    "command": ANYTHING,
    "timeout": ANYTHING,
    "statusMessage": TEXT,
    "async": (_is_flag, "true or false"),
}
AGENT: Shape = {
    "name": TEXT,
    "description": TEXT,
    "developer_instructions": TEXT,
    "model": TEXT,
    "model_reasoning_effort": TEXT,
    "nickname_candidates": TEXTS,
}
PLUGIN_PATH = (_is_folder_path, "a path that starts with ./")
MANIFEST: Shape = {
    "name": TEXT,
    "version": TEXT,
    "description": TEXT,
    "author": OBJECT,
    "license": TEXT,
    "homepage": TEXT,
    "repository": TEXT,
    "keywords": TEXTS,
    "skills": PLUGIN_PATH,
    "hooks": PLUGIN_PATH,
    "interface": OBJECT,
}


def _misshapen(data: dict[str, Any], shape: Shape) -> Iterator[str]:
    for key, value in data.items():
        accepts, kind = shape.get(key, ANYTHING)
        if key not in shape:
            yield f"has an unknown key {key!r}"
        elif not accepts(value):
            yield f"{key} is not {kind}"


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
    known = {key: value for key, value in data.items() if key not in AGENT_IGNORED}
    missing = _missing(data, required)
    wrong = _misshapen({k: v for k, v in known.items() if k not in required}, AGENT)
    return [*missing, *_ignored(data, AGENT_IGNORED), *wrong]


def _text(value: str) -> str | None:
    """The text of a one-line YAML value, or None when it is not plainly a text."""
    text: Any = value
    if value[:1] == '"':
        try:
            text = json.loads(value)
        except ValueError:
            return None
    elif value[:1] == "'":
        text = value[1:-1].replace("''", "'") if SINGLE_QUOTED.match(value) else None
    elif not PLAIN_TEXT.match(value) or NOT_TEXT.search(value):
        return None
    # Also refuses control characters and half of a surrogate pair.
    return text if isinstance(text, str) and text.isprintable() else None


def _skill(path: Path) -> list[str]:
    """Front matter must be `key: text` lines, a part of YAML that every reader agrees on."""
    try:
        match = FRONT_MATTER.match(path.read_text(encoding="utf-8"))
    except UnicodeDecodeError as exc:
        raise Malformed("is not UTF-8 text") from exc
    if match is None:
        return ["needs front matter"]
    fields: dict[str, Any] = {}
    problems: list[str] = []
    for number, line in enumerate(match.group(1).split("\n"), start=2):
        key, _, value = line.partition(": ")
        text = _text(value.strip(" ")) if KEY.match(key) else None
        if text is None:
            problems.append(f"line {number} is not a simple `key: text` line")
        elif key in fields:
            problems.append(f"line {number} repeats the key {key!r}")
        else:
            fields[key] = text
    problems += _missing(fields, ("name", "description"))
    name = fields.get("name")
    if name and name != path.parent.name:
        problems.append(f"name {name!r} differs from its folder")
    return problems


def _is_pattern(value: Any) -> bool:
    if value in (None, "", "*"):
        return True
    if not isinstance(value, str) or UNSUPPORTED_PATTERN.search(value):
        return False
    try:
        re.compile(re.sub(r"\\[pP](?:\{\w+\}|\w)", "x", value))  # Python has no `\p{L}`
    except re.error:
        return False
    return True


def _scripts(command: str) -> list[str]:
    """The files under the repo or plugin folder that a hook command names."""
    for root, mark in ROOTS.items():
        command = root.sub(mark, command)
    found: list[str] = []
    for word in shlex.split(command):
        at = re.search(f"[{REPO_ROOT}{PLUGIN_ROOT}]", word)
        if at is None:
            continue
        if " " in word[: at.start()]:  # code for another shell, as in `sh -c '...'`
            found += _scripts(word)
        else:
            found.append(word[at.start() :].rstrip(";&|)"))
    return found


def _group(event: str, group: Any) -> Iterator[str]:
    """Codex drops the whole file when one entry is malformed, and every guard with it."""
    entries = group.get("hooks") if isinstance(group, dict) else None
    if not isinstance(entries, list) or not entries:
        yield f"{event} has a group without a hooks list"
        return
    for problem in _misshapen(group, {"hooks": ANYTHING, "matcher": ANYTHING}):
        yield f"{event} group {problem}"
    if not _is_pattern(group.get("matcher")):
        yield f"{event} has a matcher that Codex cannot use"
    for entry in entries:
        hook = entry if isinstance(entry, dict) else {}
        if hook.get("type") != "command":
            yield f"{event} has a hook whose type is not 'command'"
        if _missing(hook, ("command",)):
            yield f"{event} has a hook without a command"
        timeout = hook.get("timeout")
        if timeout is not None and (type(timeout) is not int or not 1 <= timeout <= MAX_TIMEOUT):
            yield f"{event} has a hook whose timeout is not a whole number of seconds"
        for problem in _misshapen(hook, HOOK):
            yield f"{event} hook {problem}"


def _commands(group: Any) -> Iterator[str]:
    entries = group.get("hooks") if isinstance(group, dict) else None
    for entry in entries if isinstance(entries, list) else []:
        command = entry.get("command") if isinstance(entry, dict) else None
        if isinstance(command, str):
            yield command


def _hooks(path: Path, repo: Path, plugin: Path | None) -> list[str]:
    data = _json(path)
    events = data.get("hooks")
    if not isinstance(events, dict):
        return ["needs a hooks object"]
    problems = list(_misshapen(data, {"hooks": OBJECT, "description": TEXT}))
    problems += [f"has an unknown event {e!r}" for e in events if e not in HOOK_EVENTS]
    for event, groups in events.items():
        if not isinstance(groups, list):
            problems.append(f"{event} must be a list of groups")
            continue
        for group in groups:
            problems += _group(event, group)
            for command in _commands(group):
                try:
                    scripts = _scripts(command)
                except ValueError:
                    problems.append(f"{event} has a command with an open quote")
                    continue
                for script in scripts:
                    base = repo if script[0] == REPO_ROOT else plugin or repo
                    relative = script[1:].lstrip("/")
                    if not (base / relative).is_file():
                        problems.append(f"starts a missing script {relative}")
    return problems


def _plugin(path: Path) -> list[str]:
    data = _json(path)
    required = ("name", "version", "description")
    problems = _missing(data, required)
    problems += _misshapen({k: v for k, v in data.items() if k not in required}, MANIFEST)
    for key in ("skills", "hooks"):
        value = data.get(key)
        if (
            isinstance(value, str)
            and _is_folder_path(value)
            and not (path.parents[1] / value).exists()
        ):
            problems.append(f"{key} names a missing path {value}")
    return problems


def _listed(entry: Any, repo: Path) -> Iterator[str]:
    """Problems with one plugin of a marketplace."""
    name = entry.get("name") if isinstance(entry, dict) else None
    if not isinstance(name, str) or not name:
        yield "has an entry without a name"
        return
    source = entry.get("source")
    if isinstance(source, dict):
        source = source.get("path") if source.get("source") == "local" else None
    if not isinstance(source, str):
        yield f"lists {name!r}, which is not a local plugin with a path"
        return
    policy = entry.get("policy", {})
    if not isinstance(policy, dict):
        yield f"lists {name!r}, whose policy is not an object"
        policy = {}
    for key, allowed in (("installation", INSTALLATION), ("authentication", AUTHENTICATION)):
        if key in policy and policy[key] not in tuple(allowed):
            yield f"lists {name!r}, which has an unknown policy {key}"
    if not source.startswith("./"):
        yield f"lists {name!r} at {source}, which must start with ./"
        return
    if ".." in Path(source).parts:
        yield f"lists {name!r} at {source}, which leaves the repo"
        return
    manifest = repo / source / ".codex-plugin" / "plugin.json"
    if not manifest.is_file():
        yield f"lists {name!r} at {source}, which has no plugin.json"
        return
    try:
        actual = _json(manifest).get("name")
    except Malformed:
        return  # reported against the manifest itself
    if actual != name:
        yield f"lists {name!r}, but that plugin is named {actual!r}"


def _marketplace(path: Path, repo: Path) -> list[str]:
    data = _json(path)
    problems = _missing(data, ("name",))
    entries = data.get("plugins")
    if not isinstance(entries, list):
        return [*problems, "needs a plugins list"]
    return problems + [problem for entry in entries for problem in _listed(entry, repo)]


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
