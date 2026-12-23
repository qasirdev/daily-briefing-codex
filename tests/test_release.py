"""The release workflow (spec 018). It runs only on GitHub, so its shape is checked here."""

import json
import os
import re
import subprocess
import tomllib
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).parents[1]
TEXT = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
# YAML reads the bare key `on` as true.
FLOW: dict[Any, Any] = yaml.safe_load(TEXT)
JOBS: dict[str, Any] = FLOW["jobs"]


def _steps(job: str) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = JOBS[job]["steps"]
    return steps


def test_only_a_version_tag_starts_it() -> None:
    assert FLOW[True] == {"push": {"tags": ["v*"]}}


def test_each_job_has_only_what_it_needs() -> None:
    assert FLOW["permissions"] == {}
    assert {name: job["permissions"] for name, job in JOBS.items()} == {
        "build": {"contents": "read"},
        "push-image": {"contents": "read", "packages": "write"},
        "attest": {
            "contents": "read",
            "id-token": "write",
            "attestations": "write",
            "artifact-metadata": "write",
            "packages": "write",
        },
        "publish": {"contents": "write"},
    }
    assert JOBS["push-image"]["needs"] == "build"
    assert JOBS["attest"]["needs"] == ["build", "push-image"]
    assert JOBS["publish"]["needs"] == ["build", "attest"]
    assert set(re.findall(r"secrets\.(\w+)", TEXT)) == {"GITHUB_TOKEN"}


def test_the_commit_must_be_on_main_before_anything_is_built() -> None:
    scripts = [step.get("run", "") for step in _steps("build")]
    guard = next(n for n, run in enumerate(scripts) if "merge-base --is-ancestor" in run)
    build = next(
        n for n, run in enumerate(scripts) if "git archive" in run or "docker build" in run
    )
    assert guard < build
    assert _steps("build")[0]["with"]["fetch-depth"] == 0


@pytest.mark.parametrize(
    ("tag", "project", "changes", "fine"),
    [
        ("v1.2.0", "1.2.0", "## 1.2.0", True),
        ("v1.2.0-rc.1", "1.2.0", "## 1.2.0", True),
        ("v1.3.0", "1.2.0", "## 1.3.0", False),
        ("v1.2.0", "1.2.0", "## 1.1.0", False),
        ("v1.2.0", "1.2.0", "## 1.2.0.1", False),
        ("v1x2.0", "1.2.0", "## 1.2.0", False),
    ],
)
def test_the_tag_must_name_the_version_it_releases(
    tmp_path: Path, tag: str, project: str, changes: str, fine: bool
) -> None:
    """Spec 018, check 6: the workflow's own script, run on a small copy."""
    manifest = tmp_path / "plugins" / "fde-harness-codex" / ".codex-plugin" / "plugin.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text('{"version": "0.1.0"}')
    (tmp_path / "pyproject.toml").write_text(f'[project]\nversion = "{project}"\n')
    (tmp_path / "CHANGELOG.md").write_text(f"# Changelog\n\n{changes}\n")
    script = next(step["run"] for step in _steps("build") if step.get("id") == "version")
    out, env = tmp_path / "out", tmp_path / "env"
    result = subprocess.run(
        ["bash", "-eo", "pipefail", "-c", script],
        cwd=tmp_path,
        env={
            "PATH": os.environ["PATH"],
            "GITHUB_REF_NAME": tag,
            "GITHUB_OUTPUT": str(out),
            "GITHUB_ENV": str(env),
        },
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert (result.returncode == 0) is fine, result.stderr
    assert (out.exists() and f"version={tag}\n" in out.read_text()) is fine


def test_every_artifact_is_signed_with_its_origin_and_parts() -> None:
    signed = [
        step["with"] for step in _steps("attest") if "actions/attest@" in step.get("uses", "")
    ]
    subjects = [str(how.get("subject-path") or how["subject-name"]) for how in signed]
    parts = [how["sbom-path"] for how in signed if "sbom-path" in how]
    assert (len(signed), len(set(subjects)), len(parts)) == (6, 3, 3)
    made = "\n".join(step.get("run", "") for step in _steps("build"))
    for path in parts:
        assert re.sub(r"\$\{\{ env\.(\w+) \}\}", r"${\1}", path) in made


def test_scripts_take_values_from_their_environment() -> None:
    for name in JOBS:
        for step in _steps(name):
            assert "${{" not in step.get("run", ""), (name, step.get("name"))


def test_the_paths_and_versions_exist() -> None:
    plugin = "plugins/fde-harness-codex"
    assert f"{plugin}/.codex-plugin/plugin.json" in TEXT and f"HEAD:{plugin}\n" in TEXT
    manifest = json.loads((ROOT / plugin / ".codex-plugin" / "plugin.json").read_text("utf-8"))
    project = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]
    changes = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert f"## {project['version']}\n" in changes
    assert f"Plugin: {manifest['version']}\n" in changes
    assert "claude" not in TEXT
