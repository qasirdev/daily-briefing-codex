"""Standing rule 9: dependency updates arrive weekly, one per PR, at least 14 days old."""

import re
import subprocess
import tomllib
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).parents[1]
MIN_COOLDOWN_DAYS = 14
# Every manifest in the repo must be watched; add a row when a new kind appears.
MANIFESTS = {
    "github-actions": [".github/workflows"],
    "uv": ["uv.lock"],
    "npm": ["package.json", "package-lock.json"],
    "docker": ["Dockerfile"],
    "docker-compose": ["compose.yaml"],
}


def _updates() -> list[dict[str, Any]]:
    config = yaml.safe_load((ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8"))
    assert config["version"] == 2
    updates: list[dict[str, Any]] = config["updates"]
    return updates


def test_every_manifest_is_watched_where_it_lives() -> None:
    updates = {u["package-ecosystem"]: u for u in _updates()}
    assert set(updates) == set(MANIFESTS)
    for ecosystem, paths in MANIFESTS.items():
        update = updates[ecosystem]
        for folder in update.get("directories") or [update["directory"]]:
            for path in paths:
                assert (ROOT / folder.lstrip("/") / path).exists(), (ecosystem, folder)


def test_every_npm_project_is_watched_and_refuses_young_releases() -> None:
    tracked = subprocess.run(
        ["git", "ls-files", "*package-lock.json"],  # noqa: S607
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
    ).stdout.split()
    folders = {f"/{Path(path).parent}" for path in tracked}
    [npm] = [u for u in _updates() if u["package-ecosystem"] == "npm"]
    assert folders == set(npm["directories"])
    settings = (ROOT / "frontend" / ".npmrc").read_text(encoding="utf-8")
    match = re.search(r"^min-release-age=(\d+)$", settings, re.MULTILINE)
    assert match and int(match.group(1)) >= MIN_COOLDOWN_DAYS


def test_updates_are_weekly_ungrouped_and_cooled_down() -> None:
    for update in _updates():
        name = update["package-ecosystem"]
        assert update["schedule"]["interval"] == "weekly", name
        assert set(update["cooldown"]) == {"default-days"}, name  # no shorter exception
        assert update["cooldown"]["default-days"] >= MIN_COOLDOWN_DAYS, name
        assert "groups" not in update, name


def test_uv_refuses_young_releases_too() -> None:
    settings = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["uv"]
    match = re.fullmatch(r"(\d+) days", settings["exclude-newer"])
    assert match and int(match.group(1)) >= MIN_COOLDOWN_DAYS
