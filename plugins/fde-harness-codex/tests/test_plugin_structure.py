"""The plugin is complete, consistent and says only what is true."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

PLUGIN = Path(__file__).resolve().parents[1]
REPO = PLUGIN.parents[1]
SKILLS = sorted((PLUGIN / "skills").glob("*/SKILL.md"))
NAMES = {"adr", "feature-scaffold", "interview-to-spec", "review", "setup"}


def load(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def test_manifest_marketplace_and_docs_agree() -> None:
    manifest = load(PLUGIN / ".codex-plugin" / "plugin.json")
    market = load(REPO / ".agents" / "plugins" / "marketplace.json")
    [entry] = market["plugins"]
    assert (manifest["name"], manifest["version"]) == ("fde-harness-codex", "0.1.0")
    assert entry["name"] == manifest["name"]
    assert entry["source"] == {"source": "local", "path": "./plugins/fde-harness-codex"}
    assert f"## {manifest['version']}" in (PLUGIN / "CHANGELOG.md").read_text()
    readme = (PLUGIN / "README.md").read_text()
    assert "codex plugin marketplace add qasirdev/daily-briefing-codex" in readme
    assert f"codex plugin add {manifest['name']}@{market['name']}" in readme


def test_every_skill_is_listed_in_the_readme() -> None:
    assert {p.parent.name for p in SKILLS} == NAMES
    readme = (PLUGIN / "README.md").read_text()
    assert all(f"`{name}`" in readme for name in NAMES)


@pytest.mark.parametrize("skill", SKILLS, ids=lambda p: p.parent.name)
def test_plugin_paths_in_a_skill_exist(skill: Path) -> None:
    # Codex sets PLUGIN_ROOT for hooks only, so a skill has to explain what `<plugin>` means.
    text = skill.read_text(encoding="utf-8")
    paths = re.findall(r"<plugin>/([\w./-]+)", text)
    assert paths or skill.parent.name == "review"
    for path in paths:
        assert (PLUGIN / path.rstrip(".")).exists(), path
    if paths:
        assert (
            "`<plugin>` is the plugin's folder: `../../` from the folder that holds this file"
            in text
        )
    assert "PLUGIN_ROOT" not in text
    assert len(text.splitlines()) <= 80


def test_only_a_person_can_start_setup() -> None:
    policy = (PLUGIN / "skills" / "setup" / "agents" / "openai.yaml").read_text()
    assert "allow_implicit_invocation: false" in policy
    others = [p for p in SKILLS if (p.parent / "agents" / "openai.yaml").exists()]
    assert [p.parent.name for p in others] == ["setup"]


@pytest.mark.parametrize("name", ["reviewer", "security-reviewer"])
def test_template_agents_are_the_agents_this_repo_uses(name: str) -> None:
    template = PLUGIN / "templates" / "agents" / f"{name}.toml"
    assert template.read_bytes() == (REPO / ".codex" / "agents" / f"{name}.toml").read_bytes()


def test_nothing_is_left_over_from_another_tool() -> None:
    skip = {"node_modules", "__pycache__", "tests"}
    for path in PLUGIN.rglob("*"):
        if path.is_file() and not skip & set(path.relative_to(PLUGIN).parts):
            text = path.read_text(encoding="utf-8")
            assert not re.search(r"claude", text, re.IGNORECASE), path
