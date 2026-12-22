# Phase 0: Codex Harness Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a tested Codex-native harness and installable plugin, then prove it by shipping one small feature through it.

**Architecture:** Shared scripts live in `plugins/fde-harness-codex/scripts`. Codex hooks, git hooks, `make check` and CI all call those same scripts. A separate check drives the real, logged-out Codex CLI to prove that it loads the files.

**Tech Stack:** Python 3.12 (uv, pytest, ruff, mypy), Codex CLI 0.174.0, gitleaks, GitHub Actions.

**Spec:** [`specs/001-codex-harness.md`](../../../specs/001-codex-harness.md)

## Global Constraints

- `SRC` below means the sibling checkout `../daily-briefing-claude`. "Port" means copy the file and its tests, then make only the listed changes.
- Plugin name `fde-harness-codex`, version `0.1.0`, marketplace `qasirdev-codex-tools`.
- Hook and git-hook scripts: standard library only, Python 3.9 or later. `check_harness.py` and `verify_codex.py` may use Python 3.12 (`tomllib`).
- Codex CLI pinned to exactly `0.174.0`. No login, key or model call in any check.
- GitHub Actions pinned by commit SHA; reuse the SHAs in `SRC/.github/workflows/ci.yml`. Every checkout sets `persist-credentials: false`.
- Commits and pull requests carry no AI attribution.
- `CLAUDE.md`, `.claude/` and `docs/assets/` are gitignored.
- Each task is one branch and one pull request. `make check` passes before each commit.

## Review Focus

- **A patch that touches several files, or renames one to `.env`:** every path is checked, including `*** Move to:` (Task 2).
- **File paths with spaces or non-ASCII characters in a patch:** parsed whole, not split (Task 2).
- **Codex started in a subfolder:** hooks still find their scripts and the repo config (Tasks 2 and 3).
- **A deleted file in a patch:** the formatter skips it without an error (Task 2).
- **The developer's own `~/.codex` has plugins, rules or a login:** `verify_codex.py` neither reads nor changes it (Task 4).

## File map

| Path | Responsibility |
|---|---|
| `specs/000-standing-rules.md`, `AGENTS.md` | Rules for all work |
| `Makefile`, `pyproject.toml`, `.github/` | One check command, CI |
| `plugins/fde-harness-codex/scripts/` | Hooks, checks, scaffold, merge gate |
| `plugins/fde-harness-codex/githooks/pre-commit` | Secret scan on commit |
| `plugins/fde-harness-codex/{skills,templates,hooks}/` | Installable workflow |
| `.codex/`, `.agents/` | This repo's Codex setup |
| `backend/app/features/schedule/` | Proof feature |

---

### Task 1: Agent-ready repo foundation

**Files:**
- Create: `specs/000-standing-rules.md`, `AGENTS.md`, `pyproject.toml`, `.python-version`, `uv.lock`, `Makefile`, `.env.example`, `.github/workflows/ci.yml`, `.github/dependabot.yml`, `.github/pull_request_template.md`, `scripts/install_syft.sh`
- Create: `plugins/fde-harness-codex/githooks/pre-commit`, `plugins/fde-harness-codex/scripts/{check_context_budget,check_pinned_actions}.py`
- Commit: `.gitignore`, this plan and the spec
- Test: `plugins/fde-harness-codex/tests/test_{check_context_budget,check_pinned_actions,githook_pre_commit}.py`

**Interfaces:**
- Produces: `make check` = `lint typecheck test context pinned`; `make setup` sets `core.hooksPath` to `plugins/fde-harness-codex/githooks`; `find_violations(root: Path) -> list[Violation]`

- [ ] **Step 1: Add the project files.** `pyproject.toml` uses `SRC`'s pytest, mypy and ruff settings with the plugin path changed, no runtime dependencies, and dev group `pytest ruff mypy`. `.env.example` holds the OpenRouter block from the approved proposal, with `keychain:` references only. Add `CLAUDE.md` and `.claude/` to `.gitignore`.
- [ ] **Step 2: Port the standing rules.** Reword rule 12 to say "coding agents" and drop provider names; keep all 12 numbers. Leave out anything that names a tool vendor.
- [ ] **Step 3: Port the pre-commit hook, `check_pinned_actions.py`, `install_syft.sh` and their tests.** In the hook's docstring, replace `/fde-harness:setup` with `$setup`.
- [ ] **Step 4: Write failing context budget tests.**

```python
def test_chain_over_32_kib_is_reported(tmp_path):
    (tmp_path / "AGENTS.md").write_text("x" * 20_000)
    sub = tmp_path / "a"; sub.mkdir()
    (sub / "AGENTS.md").write_text("y" * 13_000)
    [v] = find_violations(tmp_path)
    assert v.path == sub / "AGENTS.md" and v.reason == "AGENTS.md chain over 32768 bytes"

def test_limits_are_80_root_and_60_nested(tmp_path):
    (tmp_path / "AGENTS.md").write_text("l\n" * 81)
    sub = tmp_path / "a"; sub.mkdir()
    (sub / "AGENTS.md").write_text("l\n" * 61)
    assert [(v.lines, v.limit) for v in find_violations(tmp_path)] == [(81, 80), (61, 60)]
```

- [ ] **Step 5: Run** `uv run pytest -k context_budget`. Expected: the chain test fails.
- [ ] **Step 6: Port `check_context_budget.py`,** removing the `CLAUDE.md` and `.claude/rules` handling and adding the chain check.
- [ ] **Step 7: Write root `AGENTS.md`** (80 lines at most): purpose, repo map, commands, conventions, build loop, secrets, off-limits files. Map only what exists.
- [ ] **Step 8: Write CI** with jobs `check`, `secrets` and `supply-chain`, ported from `SRC` without Postgres. Dependabot covers `github-actions` and `uv` weekly with a 14-day cooldown.
- [ ] **Step 9: Run** `make setup && make check`. Expected: exit 0. Then stage a fake key in a temporary file and confirm that the commit is refused.
- [ ] **Step 10: Commit** `chore: agent-ready repo foundation`, open the pull request, review, merge.

### Task 2: Hook scripts for Codex events

**Files:**
- Create: `plugins/fde-harness-codex/scripts/{hooklib,hook_protect_env,hook_secret_scan,hook_format_on_edit,hook_test_gate}.py`, `plugins/fde-harness-codex/hooks/hooks.json`, `.codex/hooks.json`, `.codex/fde-harness.json`
- Test: matching `plugins/fde-harness-codex/tests/test_*.py`

**Interfaces:**
- Produces, in `hooklib.py`: `CONFIG_FILE = Path(".codex") / "fde-harness.json"`; `patch_paths(patch: str) -> list[PatchPath]`; `PatchPath(path: str, kind: Literal["add", "update", "delete", "move"])`; unchanged `load_config`, `resolve_tool`, `read_payload`, `payload_cwd`, `Runner`, `default_runner`
- Exit codes for every hook: `0` allow, `2` block or continue with the reason on stderr, `1` the hook could not run

- [ ] **Step 1: Write failing patch parser tests.**

```python
PATCH = """*** Begin Patch
*** Update File: src/my file.py
@@
-*** Add File: not-a-header.py
+x = 1
*** Update File: old.txt
*** Move to: .env
@@
-a
+b
*** Delete File: gone é.py
*** Add File: new.py
+*** Update File: also-not-a-header
*** End Patch"""

def test_patch_paths_reads_headers_only():
    assert [(p.path, p.kind) for p in patch_paths(PATCH)] == [
        ("src/my file.py", "update"), ("old.txt", "update"), (".env", "move"),
        ("gone é.py", "delete"), ("new.py", "add"),
    ]
```

- [ ] **Step 2: Run it.** Expected: import error for `patch_paths`.
- [ ] **Step 3: Implement `patch_paths`.** A header is a line that starts at column 0 with `*** Add File: `, `*** Update File: `, `*** Delete File: ` or `*** Move to: `. Content lines start with `+`, `-`, a space or `@@`, so they never match.
- [ ] **Step 4: Port the environment guard and its tests.** Tools are `Bash` and `apply_patch`; for a patch, check every `PatchPath` and its symlink target. Add: rename to `.env` is blocked, `.env.example` is allowed, content that mentions `.env` is allowed. The message drops vendor names.
- [ ] **Step 5: Port the commit guard and all its tests.** Only `SETUP_HINT` changes, to ``Run the `setup` skill (in the plugin's own repo: `make setup`).``
- [ ] **Step 6: Port the formatter and its tests.** It handles every path of kind `add`, `update` or `move` that still exists and resolves inside the repo. Exit 2 lists all lint errors across files. Add a test with one deleted, one clean and one unfixable file: result 2, only the unfixable file named.
- [ ] **Step 7: Port the Stop gate and its tests** with the new config path. Assert that stdout is empty in every case, because Codex rejects plain text there.
- [ ] **Step 8: Write both `hooks.json` files.** Matchers: `PreToolUse` `^Bash$` runs both guards and `^apply_patch$` runs the environment guard; `PostToolUse` `^apply_patch$` runs the formatter; `Stop` runs the test gate. Timeouts in seconds: 60 commit guard, 10 environment guard, 70 formatter, 900 Stop. The plugin file uses `python3 "${PLUGIN_ROOT}/scripts/<name>.py"`. The repo file uses `python3 "$(git rev-parse --show-toplevel)/plugins/fde-harness-codex/scripts/<name>.py"`. `.codex/fde-harness.json` is `{"test_command": "make check"}`.
- [ ] **Step 9: Test the wiring.** For each command in `.codex/hooks.json`, run it through `sh -c` from a nested folder with a sample event on stdin, and assert the expected exit code.
- [ ] **Step 10: Run** `make check`, then commit `feat(harness): hooks for Codex events`, open the pull request, review, merge.

### Task 3: Codex config, agents, rules and file checks

**Files:**
- Create: `.codex/config.toml`, `.codex/agents/{explorer,implementer,reviewer,security-reviewer}.toml`, `.codex/rules/default.rules`, `.agents/skills/add-feature/SKILL.md`
- Create: `plugins/fde-harness-codex/scripts/{check_harness,agent_prompt}.py`
- Test: `plugins/fde-harness-codex/tests/test_{check_harness,agent_prompt}.py`

**Interfaces:**
- Produces: `find_problems(root: Path) -> list[Problem]` with `Problem(path: Path, message: str)`; `agent_prompt.py NAME [--root DIR]` prints that agent's `developer_instructions`, exit 1 if unknown; `make harness`, added to `make check`

- [ ] **Step 1: Write failing `check_harness` tests,** one per rule, each asserting the reported path: agent TOML does not parse; agent lacks `name`, `description` or `developer_instructions`; agent sets a key Codex ignores there (`sandbox_mode`, `approval_policy`, `model_provider`, `mcp_servers`); two agents share a name; `SKILL.md` lacks `name` or `description`, or its name differs from its folder; JSON does not parse; a hook event is unknown or its script is missing; the marketplace path does not exist; plugin name differs from the marketplace entry. Finally, `find_problems(REPO_ROOT) == []`.
- [ ] **Step 2: Implement `check_harness.py`** until those pass.
- [ ] **Step 3: Write `.codex/config.toml`:** `sandbox_mode = "workspace-write"`, `approval_policy = "on-request"`, `web_search = "disabled"`, `[sandbox_workspace_write] network_access = false`, `[agents] max_threads = 4`.
- [ ] **Step 4: Write the agents.** Port `reviewer` and `security-reviewer` from `SRC`, keeping the verdict contract word for word and changing the config path. `explorer` finds and cites code and changes nothing. `implementer` builds one spec, test first, and never reviews its own work. Set no model, so users keep their own default.
- [ ] **Step 5: Write `.codex/rules/default.rules`** with a justification and inline `match` and `not_match` examples:

| Command prefix | Decision |
|---|---|
| `gh pr view`, `gh pr checks`, `gh run view`, `gh run list` | allow |
| `git push`, `gh pr create`, `gh pr merge`, `uv add` | prompt |
| `git push --force`, `git push -f`, `git commit --no-verify`, `git config core.hooksPath` | forbidden |
| `gh release`, `gh repo edit`, `gh secret` | forbidden |
| `security find-generic-password`, `security find-internet-password`, `security dump-keychain`, `op` | forbidden |

  `make check` gets no `allow` rule: that would run repo code outside the sandbox.
- [ ] **Step 6: Write the `add-feature` skill:** spec, scaffold, failing tests, code, `make check`, review, learnings back into the feature's `AGENTS.md`.
- [ ] **Step 7: Run** `make check`, then commit `feat(harness): Codex config, agents and rules`, open the pull request, review, merge.

### Task 4: Prove it with the real Codex CLI

**Files:**
- Create: `plugins/fde-harness-codex/ci/{package.json,package-lock.json}`, `plugins/fde-harness-codex/scripts/verify_codex.py`
- Modify: `Makefile` (`codex-check`), `.github/workflows/ci.yml` (job `codex`), `.github/dependabot.yml` (npm)
- Test: `plugins/fde-harness-codex/tests/test_verify_codex.py`

**Interfaces:**
- Consumes: the Task 3 rules table and agent names
- Produces: `verify_codex.py --codex PATH [--root DIR]`, exit 0 only if every check passes; `isolated_env(home: Path) -> dict[str, str]`

- [ ] **Step 1: Write the failing isolation test.** With `HOME`, `CODEX_HOME`, `OPENAI_API_KEY` and `CODEX_API_KEY` set in the parent, `isolated_env(home)` contains neither key, and both home variables point inside `home`.
- [ ] **Step 2: Implement three checks.** (a) Every row in the rules table through `codex execpolicy check --rules`, plus `ls`, which must match nothing. (b) `codex debug prompt-input` from a temporary copy of the repo's tracked files, marked trusted in the isolated config, run from a folder with a nested `AGENTS.md`; it must contain a marker line from each `AGENTS.md`, the `add-feature` skill and all four agent descriptions. (c) No `auth.json` exists in the isolated home afterwards.
- [ ] **Step 3: Prove that it can fail.** Tests with a stub Codex binary returning a wrong decision, a missing agent and a non-zero exit each give exit 1 and name the failed check.
- [ ] **Step 4: Add the CI job:** pinned Node 26.14.0, `npm ci --ignore-scripts`, `make codex-check`, no secrets, 15-minute limit.
- [ ] **Step 5: Run** `make codex-check`. Expected: every check listed as `ok`, exit 0.
- [ ] **Step 6: Commit** `ci(harness): verify with the pinned Codex CLI`, open the pull request, review, merge.

### Task 5: Installable plugin and merge gate

**Files:**
- Create: `plugins/fde-harness-codex/.codex-plugin/plugin.json`, `.agents/plugins/marketplace.json`, `plugins/fde-harness-codex/{README,CHANGELOG}.md`
- Create: `plugins/fde-harness-codex/skills/{setup,interview-to-spec,feature-scaffold,adr,eval-writer,review,release-check}/SKILL.md`, `plugins/fde-harness-codex/skills/setup/agents/openai.yaml`
- Create: `plugins/fde-harness-codex/templates/{AGENTS,adr,spec,standing-rules}.md`, `plugins/fde-harness-codex/templates/agents/{reviewer,security-reviewer}.toml`
- Create: `plugins/fde-harness-codex/scripts/{scaffold,merge_gate}.py`
- Modify: `plugins/fde-harness-codex/scripts/verify_codex.py`
- Test: `plugins/fde-harness-codex/tests/test_{scaffold,merge_gate,plugin_structure,portability}.py`

**Interfaces:**
- Consumes: `hooklib.load_config`, `verify_codex.isolated_env`
- Produces: `scaffold.py feature ROOT NAME` and `next-number DIR WIDTH`; `merge_gate.py PR --repo R --reviewer LOGIN [--merge]`

- [ ] **Step 1: Port `merge_gate.py` and its tests unchanged.** Port `scaffold.py`; it creates `AGENTS.md`, `__init__.py` and `tests/__init__.py`, and no `CLAUDE.md`.
- [ ] **Step 2: Port the skills and templates.** Skills refer to scripts by path relative to their own `SKILL.md`, because `PLUGIN_ROOT` is set only for hooks. `review` starts the `reviewer` and `security-reviewer` agents in parallel. `release-check` uses this repo's names. `setup` also offers to copy the two reviewer agents into `.codex/agents/`, because Codex plugins do not carry agents. `setup` is explicit-only: `policy.allow_implicit_invocation: false`.
- [ ] **Step 3: Write the structure tests:** each template agent is byte-identical to `.codex/agents/`; every relative script path in a skill exists; no file under `plugins/fde-harness-codex/` contains `CLAUDE_PLUGIN_ROOT` or `.claude/`.
- [ ] **Step 4: Port the portability tests:** in a temporary git repo with no `backend/`, `specs/` or Makefile, each hook command from the plugin's `hooks.json` runs with only `PLUGIN_ROOT` set and gives the expected exit code.
- [ ] **Step 5: Extend `verify_codex.py`:** add this repo as a marketplace, install `fde-harness-codex@qasirdev-codex-tools` into the isolated home, confirm that it is listed as enabled at `0.1.0`, and that all implicit skills appear in `prompt-input`.
- [ ] **Step 6: Run** `make check && make codex-check`, then commit `feat(plugin): installable fde-harness-codex 0.1.0`, open the pull request, review, merge.

### Task 6: Prove the loop with one real feature

A small feature the app needs anyway: working out the next weekday 09:00 run.

**Files:**
- Create: `specs/002-briefing-schedule.md`, `backend/__init__.py`, `backend/app/__init__.py`, `backend/app/features/__init__.py`, `backend/app/features/schedule/{__init__,schedule}.py`, `backend/app/features/schedule/AGENTS.md`, `backend/app/features/schedule/tests/test_schedule.py`
- Modify: `README.md`, `AGENTS.md`, `pyproject.toml` (test and type paths)

**Interfaces:**
- Produces: `next_run_at(now: datetime, tz: str, at: time = time(9, 0)) -> datetime`

- [ ] **Step 1: Write the spec** from `SRC/specs/001-briefing-schedule.md` with 09:00 as the default. Keep its eight acceptance checks, with times moved by three hours.
- [ ] **Step 2: Scaffold** with `scaffold.py feature . schedule`, then fill in `AGENTS.md`.
- [ ] **Step 3: Write the eight tests,** plus the Kiritimati date test from `SRC`. Run them. Expected: import error.
- [ ] **Step 4: Implement `next_run_at`.** Run the tests. Expected: all pass.
- [ ] **Step 5: Write the README:** what the repo is, harness layout, how to install the plugin, what the checks prove, and the known limits from the spec. It says "Codex-native harness" and makes no claim about which tool wrote or reviewed the code.
- [ ] **Step 6: Run** `make check && make codex-check` and open the pull request.
- [ ] **Step 7: Review** in a fresh context, using only the output of `agent_prompt.py reviewer` and `agent_prompt.py security-reviewer`. Post the combined verdict with a `Reviewed-Head:` line.
- [ ] **Step 8: Run the merge gate** before the review is posted (expected: refused, `no approve for head`) and after it (expected: `merge gate: ok`). Record both results in the pull request, then merge.

## Spec coverage

| Acceptance check | Task |
|---|---|
| 1, 2 | 1 |
| 3, 4, 5, 6 | 2 |
| 10 | 3 |
| 7, 8 | 4 |
| 9, 11 | 5 |
| 12 | 6 |
