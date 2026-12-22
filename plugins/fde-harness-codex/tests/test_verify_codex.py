"""`verify_codex.py` is isolated from the developer's Codex, and it can fail."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest
import verify_codex
from verify_codex import RULES, isolated_env, main

PLUGIN = Path(__file__).resolve().parents[1]
REPO = PLUGIN.parents[1]
STUB = """#!{python}
import json, os, pathlib, sys
args, mode = sys.argv[1:], "{mode}"
home = pathlib.Path(os.environ["CODEX_HOME"])
if mode == "crash":
    sys.exit(3)
if args[:2] == ["execpolicy", "check"]:
    table = json.loads(pathlib.Path("{table}").read_text())
    decision = table.get(" ".join(args[args.index("--") + 1 :]))
    if mode == "wrong-decision" and decision == "forbidden":
        decision = "allow"
    print(json.dumps({{"matchedRules": [], **({{"decision": decision}} if decision else {{}})}}))
elif args[:3] == ["plugin", "marketplace", "add"]:
    (home / "market").write_text(args[3])
elif args[:2] == ["plugin", "add"]:
    (home / "plugin").write_text(args[2])
elif args[:2] == ["plugin", "list"]:
    root = pathlib.Path((home / "market").read_text())
    name, _, market = (home / "plugin").read_text().partition("@")
    manifest = json.loads((root / "plugins" / name / ".codex-plugin/plugin.json").read_text())
    entry = {{"name": name, "marketplaceName": market, "enabled": mode != "plugin-disabled"}}
    print(json.dumps({{"installed": [{{**entry, "version": manifest["version"]}}]}}))
elif args[:2] == ["debug", "prompt-input"] and (home / "plugin").is_file():
    root = pathlib.Path((home / "market").read_text())
    name = (home / "plugin").read_text().partition("@")[0]
    skills = sorted(p.parent.name for p in root.glob(f"plugins/{{name}}/skills/*/SKILL.md"))
    if mode != "setup-is-automatic":
        skills.remove("setup")
    if mode == "missing-skill":
        skills.remove("review")
    print(json.dumps([{{"text": "\\n".join(f"- {{name}}:{{s}}: does it" for s in skills)}}]))
elif args[:2] == ["debug", "prompt-input"]:
    folder, text = pathlib.Path.cwd(), ""
    while True:
        for name in ("AGENTS.md",):
            if (folder / name).is_file():
                text += (folder / name).read_text()
        if (folder / ".codex").is_dir():
            break
        folder = folder.parent
    if mode == "nested-alone" and folder != pathlib.Path.cwd():
        text, folder = (pathlib.Path.cwd() / "AGENTS.md").read_text(), pathlib.Path.cwd()
    for path in sorted(folder.glob(".agents/skills/*/SKILL.md")):
        text += path.read_text()
    for path in sorted(folder.glob(".codex/agents/*.toml")):
        if not (mode == "missing-agent" and path.stem == "explorer"):
            text += path.read_text()
    if mode == "logs-in":
        (home / "auth.json").write_text("{{}}")
    print(json.dumps([{{"text": text}}]))
"""


@pytest.fixture(autouse=True)
def few_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    """One rule per decision keeps these tests quick; `make codex-check` runs them all."""
    few = {str(want): (argv, want) for argv, want in RULES}
    monkeypatch.setattr(
        verify_codex, "RULES", [*few.values(), (["git", "push", "--force"], "forbidden")]
    )


def stub(tmp_path: Path, mode: str) -> Path:
    table = tmp_path / "table.json"
    table.write_text(json.dumps({" ".join(argv): want for argv, want in RULES if want}))
    path = tmp_path / "codex"
    path.write_text(STUB.format(python=sys.executable, mode=mode, table=table))
    path.chmod(0o755)
    return path


def test_isolated_env_drops_keys_and_moves_both_homes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("HOME", "CODEX_HOME", "OPENAI_API_KEY", "CODEX_API_KEY", "GH_TOKEN"):
        monkeypatch.setenv(name, "from-the-developer")
    env = isolated_env(tmp_path)
    assert "from-the-developer" not in env.values()
    assert Path(env["HOME"]).is_relative_to(tmp_path)
    assert Path(env["CODEX_HOME"]).is_relative_to(tmp_path)


def test_passes_when_codex_loads_everything(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--codex", str(stub(tmp_path, "good")), "--root", str(REPO)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines and all(line.startswith("ok ") for line in lines)


@pytest.mark.parametrize(
    ("mode", "named"),
    [
        ("wrong-decision", "rule: git push --force"),
        ("missing-agent", ". loads agent explorer"),
        ("nested-alone", "plugins/fde-harness-codex loads AGENTS.md"),
        ("nested-alone", "plugins/fde-harness-codex loads agent reviewer"),
        ("nested-alone", "plugins/fde-harness-codex loads skill add-feature"),
        ("logs-in", "no login is stored"),
        ("crash", "rule: "),
        ("plugin-disabled", "installs plugin fde-harness-codex 0.1.0"),
        ("missing-skill", "offers skill fde-harness-codex:review"),
        ("setup-is-automatic", "keeps skill fde-harness-codex:setup for a person"),
    ],
)
def test_each_failure_is_named(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], mode: str, named: str
) -> None:
    assert main(["--codex", str(stub(tmp_path, mode)), "--root", str(REPO)]) == 1
    failed = [line for line in capsys.readouterr().out.splitlines() if line.startswith("FAILED ")]
    assert any(line.startswith(f"FAILED {named}") for line in failed), failed


def test_missing_binary_fails_with_a_message(tmp_path: Path) -> None:
    done = subprocess.run(
        [sys.executable, str(PLUGIN / "scripts" / "verify_codex.py"), "--codex", "/no/codex"],
        cwd=REPO,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert done.returncode == 1 and "Traceback" not in done.stderr
    assert "/no/codex" in done.stderr


def test_every_rule_in_the_file_is_exercised() -> None:
    # The rules are calls with literal arguments, which Python can read.
    text = (REPO / ".codex" / "rules" / "default.rules").read_text(encoding="utf-8")
    calls = [node for node in ast.walk(ast.parse(text)) if isinstance(node, ast.Call)]
    assert calls
    for call in calls:
        given = {word.arg: ast.literal_eval(word.value) for word in call.keywords}
        pattern = [part if isinstance(part, list) else [part] for part in given["pattern"]]
        assert any(
            want == given["decision"]
            and len(argv) >= len(pattern)
            and all(word in part for word, part in zip(argv, pattern))
            for argv, want in RULES
        ), f"no sample for {given['pattern']}"
