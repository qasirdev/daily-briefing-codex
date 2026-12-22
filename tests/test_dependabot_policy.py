"""Standing rule 9: dependency updates arrive weekly, one per PR, at least 14 days old."""

import re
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
        directory = ROOT / updates[ecosystem]["directory"].lstrip("/")
        for path in paths:
            assert (directory / path).exists(), ecosystem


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
