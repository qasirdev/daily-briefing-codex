# Codex harness

## What
A Codex-native harness for this repo, plus an installable plugin, `fde-harness-codex`, that brings the same workflow to any other repo. It gives a coding agent layered rules, reusable skills, focused agents, command rules and hooks. Git hooks and CI enforce the important rules for every contributor and tool.

## Constraints
- Formats and locations are Codex's own: `AGENTS.md`, `.codex/config.toml`, `.codex/agents/*.toml`, `.codex/rules/*.rules`, `.codex/hooks.json`, `.agents/skills/`, `.agents/plugins/marketplace.json`, `.codex-plugin/plugin.json`.
- Context budgets: root `AGENTS.md` at most 80 lines, nested at most 60, and any root-to-leaf chain at most 32 KiB (Codex's default `project_doc_max_bytes`).
- Hook scripts use only the Python standard library, run on Python 3.9 or later, and never import `backend`.
- Codex reports file edits as `tool_name: "apply_patch"` with the patch in `tool_input.command`. Hooks read paths from the patch headers, not from its content.
- Harness settings live in `.codex/fde-harness.json`: `test_command`, `features_dir`, `rules_file`, all optional.
- No check needs a Codex login, an API key or a model call. Checks that run the Codex CLI use a new, empty `CODEX_HOME`.
- The Codex CLI is pinned to 0.174.0, released 2026-12-04 (standing rule 9: at least 14 days old).
- The standing rules in `specs/000-standing-rules.md` apply.

## Acceptance checks
1. `make check` passes and runs lint, format, types, tests, context budgets, pinned Actions and harness file checks.
2. A commit containing a secret is refused by the git pre-commit hook. A missing `gitleaks` also refuses the commit.
3. The environment guard blocks a Bash command or patch that names `.env` or `.envrc`, a symlink to one, and any use of the `op` or `security` programs, however they are ordinarily started. It allows `.env.example`, and a patch whose content merely mentions `.env`.
4. The commit guard blocks `--no-verify`, changes to `core.hooksPath`, and commits where the scan hook is not active.
5. After a patch, every changed Python file is formatted. Lint errors that cannot be fixed are reported back with exit code 2. Ruff copies inside the repo, and prettier, run only when the person opted in (see check 6).
6. Hooks run outside Codex's sandbox, so they start the repo's own code only when the person sets `FDE_HARNESS_RUN_REPO_CODE=1` in their environment. Python, git and ruff inside the repo, such as an active `.venv`, count as its own code. With it, the Stop hook runs the test command when the work tree is dirty. It asks for another pass on failure, and never loops when `stop_hook_active` is true.
7. The command rules give the exact decision listed in the plan for every sample command, using `codex execpolicy check`.
8. From a feature folder, `codex debug prompt-input` contains the root rules, that feature's rules, the repo skill and all four agents.
9. The plugin installs from this repo's marketplace into an empty `CODEX_HOME`, and its hooks work in a repo with no `backend/`, `specs/` or Makefile.
10. A malformed agent, skill, manifest or hook file fails `make check` with its path in the message.
11. The merge gate refuses a pull request unless every check is green and the latest review, unedited, approves its current head commit against the branch it will merge into.
12. One small feature (spec 002) goes from spec to merged pull request using only this workflow.

## Out of scope
- The briefing app, frontend, database and model calls (later phases).
- Proving how a live Codex session behaves. The checks prove that Codex loads the files and that the scripts work.

## Known limits
- Hook scripts installed as a plugin live outside the repo. In this repo they are part of the work tree, so an agent working here could edit them. Review and CI are the protection.
- Codex runs project hooks and rules only when the user trusts the project and its hooks.
- Command rules control what may run outside Codex's sandbox. They are not a sandbox themselves.
- A custom agent file cannot set its own sandbox. "Read-only" reviewers are instructed not to write; the parent session's permissions are the real limit.
- Text-based guards can be bypassed by deliberately obscured commands. The environment guard follows a symlink only from the session's folder, not after a `cd`. A program started by a script, `npx`, `docker` or `ssh` is not seen. CI's secret scan is the authoritative check.
