"""The demo's image and network are closed by default (spec 015, checks 6 and 7)."""

import re
import tomllib
from pathlib import Path

import yaml

ROOT = Path(__file__).parents[1]
DOCKERFILE = (ROOT / "Dockerfile").read_text(encoding="utf-8")
COMPOSE = yaml.safe_load((ROOT / "deploy" / "demo" / "compose.yaml").read_text(encoding="utf-8"))


def test_base_images_are_pinned_by_digest() -> None:
    images = re.findall(r"^FROM (\S+)", DOCKERFILE, re.MULTILINE)
    images.append(COMPOSE["services"]["db"]["image"])
    assert len(images) == 5
    for image in images:
        assert re.search(r"@sha256:[0-9a-f]{64}$", image), image


def test_the_app_runs_without_privileges() -> None:
    assert re.findall(r"^USER (\S+)", DOCKERFILE, re.MULTILINE) == ["10001:10001"]
    app = COMPOSE["services"]["app"]
    assert app["read_only"] is True and app["cap_drop"] == ["ALL"]


def test_only_this_computer_can_reach_it_and_it_gets_no_settings() -> None:
    app, db = COMPOSE["services"]["app"], COMPOSE["services"]["db"]
    assert app["ports"] == ["127.0.0.1:8000:8000"] and "ports" not in db
    assert app["environment"] == {"DEMO_DB_SERVER": "db:5432"}
    assert "env_file" not in app and "env_file" not in db


def test_nothing_private_can_enter_the_image() -> None:
    lines = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    rules = [line for line in lines if line and not line.startswith("#")]
    assert rules[0] == "*"  # out unless it is listed
    allowed = {rule[1:] for rule in rules if rule.startswith("!")}
    assert allowed == {"pyproject.toml", "uv.lock", ".python-version", "backend", "frontend"}
    assert rules.index("**/.env*") > max(rules.index(f"!{name}") for name in allowed)


def test_the_image_brings_its_own_time_zones() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert any(name.startswith("tzdata") for name in project["dependencies"])


def test_the_readme_demo_is_one_command() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    block = readme.split("<!-- demo:start -->")[1].split("<!-- demo:end -->")[0]
    assert re.findall(r"```bash\n(.*?)```", block, re.DOTALL) == ["make demo\n"]
    assert "demo-access-token-not-a-secret" in block and "http://localhost:8000" in block
