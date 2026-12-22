"""Malformed harness files are reported with their path."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from check_harness import find_problems, main

REPO = Path(__file__).resolve().parents[3]
AGENT = 'name = "{name}"\ndescription = "d"\ndeveloper_instructions = "i"\n'
SKILL = "---\nname: {name}\ndescription: Use when testing.\n---\nBody\n"


def write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def hooks(command: str, event: str = "PreToolUse") -> str:
    group = {"matcher": "^Bash$", "hooks": [{"type": "command", "command": command}]}
    return json.dumps({"hooks": {event: [group]}})


def stop(hook: dict[str, object], **group: object) -> str:
    """One Stop hook, valid except for the given changes."""
    entry = {"type": "command", "command": "x", **hook}
    return json.dumps({"hooks": {"Stop": [{"hooks": [entry], **group}]}})


def reported(root: Path) -> list[tuple[str, str]]:
    return [(str(p.path.relative_to(root)), p.message) for p in find_problems(root)]


def good_repo(root: Path) -> None:
    write(root, ".codex/config.toml", 'sandbox_mode = "workspace-write"\n')
    write(root, ".codex/agents/a.toml", AGENT.format(name="a"))
    write(root, ".agents/skills/s/SKILL.md", SKILL.format(name="s"))
    write(root, "plugins/p/skills/t/SKILL.md", SKILL.format(name="t"))
    write(root, "plugins/p/scripts/x.py", "")
    write(root, "plugins/p/hooks/hooks.json", hooks('python3 "${PLUGIN_ROOT}/scripts/x.py"'))
    repo_hook = 'python3 "$(git rev-parse --show-toplevel)/plugins/p/scripts/x.py"'
    write(root, ".codex/hooks.json", hooks(repo_hook))
    write(
        root,
        "plugins/p/.codex-plugin/plugin.json",
        json.dumps({"name": "p", "version": "0.1.0", "description": "d"}),
    )
    entry = {"name": "p", "source": {"source": "local", "path": "./plugins/p"}}
    write(
        root,
        ".agents/plugins/marketplace.json",
        json.dumps({"name": "m", "plugins": [entry]}),
    )


def test_a_good_repo_and_an_empty_repo_pass(tmp_path: Path) -> None:
    assert find_problems(tmp_path) == []
    good_repo(tmp_path)
    assert find_problems(tmp_path) == []


@pytest.mark.parametrize(
    ("rel", "text", "message"),
    [
        (".codex/config.toml", 'sandbox_mode = "x', "is not valid TOML"),
        (".codex/config.toml", 'model_provider = "x"', "sets model_provider, which Codex ignores"),
        (".codex/agents/a.toml", "name = ", "is not valid TOML"),
        (".codex/agents/a.toml", 'name = "a"', "needs a non-empty description"),
        (".codex/agents/a.toml", AGENT.format(name=""), "needs a non-empty name"),
        (
            ".codex/agents/a.toml",
            AGENT.format(name="a") + 'sandbox_mode = "read-only"',
            "sets sandbox_mode, which Codex ignores",
        ),
        (".codex/agents/b.toml", AGENT.format(name="a"), "repeats the agent name 'a'"),
        (".agents/skills/s/SKILL.md", "no front matter", "needs front matter"),
        (".agents/skills/s/SKILL.md", "---\nname: s\n---\n", "needs a non-empty description"),
        (".agents/skills/s/SKILL.md", SKILL.format(name="z"), "name 'z' differs from its folder"),
        ("plugins/p/skills/t/SKILL.md", SKILL.format(name="z"), "name 'z' differs from its folder"),
        (".codex/hooks.json", "{", "is not valid JSON"),
        (".codex/hooks.json", "[]", "must be a JSON object"),
        (".codex/hooks.json", hooks("true", "BeforeTool"), "has an unknown event 'BeforeTool'"),
        (
            ".codex/hooks.json",
            hooks('python3 "$(git rev-parse --show-toplevel)/gone.py"'),
            "starts a missing script gone.py",
        ),
        (
            "plugins/p/hooks/hooks.json",
            hooks('python3 "${PLUGIN_ROOT}/scripts/gone.py"'),
            "starts a missing script scripts/gone.py",
        ),
        (
            ".codex/hooks.json",
            hooks("python3 $(git rev-parse --show-toplevel)/gone.py"),
            "starts a missing script gone.py",
        ),
        (".codex/hooks.json", '{"hooks": {"Stop": "x"}}', "Stop must be a list of groups"),
        (
            ".codex/hooks.json",
            '{"hooks": {"Stop": ["x"]}}',
            "Stop has a group without a hooks list",
        ),
        (".codex/hooks.json", '{"hooks": {"Stop": [{}]}}', "Stop has a group without a hooks list"),
        (
            ".codex/hooks.json",
            '{"hooks": {"Stop": [{"hooks": []}]}}',
            "Stop has a group without a hooks list",
        ),
        (
            ".codex/hooks.json",
            stop({}, matcher=5),
            "Stop has a matcher that is not a regular expression",
        ),
        (
            ".codex/hooks.json",
            stop({}, matcher="("),
            "Stop has a matcher that is not a regular expression",
        ),
        (
            ".codex/hooks.json",
            stop({"command": ""}),
            "Stop has a hook without a command",
        ),
        (
            ".codex/hooks.json",
            stop({"type": "prompt"}),
            "Stop has a hook whose type is not 'command'",
        ),
        *(
            (
                ".codex/hooks.json",
                stop({"timeout": timeout}),
                "Stop has a hook whose timeout is not a whole number of seconds",
            )
            for timeout in ("60", 0, True, 1.5)
        ),
        (
            ".agents/skills/s/SKILL.md",
            '---\nname: s\ndescription: "Use when\n---\n',
            "line 3 is not a simple `key: text` line",
        ),
        (
            ".agents/skills/s/SKILL.md",
            "---\nname: s\ndescription: d\n[[[ :\n---\n",
            "line 4 is not a simple `key: text` line",
        ),
        (
            ".agents/skills/s/SKILL.md",
            "---\nname: s\ndescription: Use when: never\n---\n",
            "line 3 is not a simple `key: text` line",
        ),
        (
            ".agents/skills/s/SKILL.md",
            "---\nmetadata:\n  name: s\n  description: d\n---\n",
            "line 3 is not a simple `key: text` line",
        ),
        (".codex/fde-harness.json", "[]", "must be a JSON object"),
        ("plugins/p/.codex-plugin/plugin.json", '{"name": "p"}', "needs a non-empty version"),
        (
            ".agents/plugins/marketplace.json",
            '{"name": "m", "plugins": [{"name": "p", "source": {"path": "./gone"}}]}',
            "lists 'p' at ./gone, which has no plugin.json",
        ),
        (
            ".agents/plugins/marketplace.json",
            '{"name": "m", "plugins": [{"name": "q", "source": {"path": "./plugins/p"}}]}',
            "lists 'q', but that plugin is named 'p'",
        ),
    ],
)
def test_each_defect_is_reported_with_its_path(
    tmp_path: Path, rel: str, text: str, message: str
) -> None:
    good_repo(tmp_path)
    write(tmp_path, rel, text)
    found = reported(tmp_path)
    assert (rel, message) in found, found


@pytest.mark.parametrize(
    "value", ['"Use when: testing"', "'It''s used here'", "Use it, often - ok"]
)
def test_simple_yaml_text_is_accepted(tmp_path: Path, value: str) -> None:
    write(tmp_path, ".agents/skills/s/SKILL.md", f"---\nname: s\ndescription: {value}\n---\n")
    assert find_problems(tmp_path) == []


def test_cli_prints_the_path_and_fails(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = write(tmp_path, ".codex/agents/a.toml", "name = ")
    assert main([str(tmp_path)]) == 1
    assert capsys.readouterr().out == f"{path}: is not valid TOML\n"


def test_this_repo_is_well_formed() -> None:
    assert find_problems(REPO) == []
    names = {p.stem for p in (REPO / ".codex" / "agents").glob("*.toml")}
    assert names == {"explorer", "implementer", "reviewer", "security-reviewer"}
