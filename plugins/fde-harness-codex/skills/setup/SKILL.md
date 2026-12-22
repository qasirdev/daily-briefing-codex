---
name: setup
description: "Set up fde-harness-codex in the current git repo after the user confirms: the pre-commit secret scan, starter standing rules, reviewer agents and settings."
---

# Setup

Run from anywhere inside the user's git repo. Needs git and Python 3; `make` is optional.

`<plugin>` is the plugin's folder: `../../` from the folder that holds this file. Use its full path in every command.

## 1. Look, change nothing

Run these read-only checks from the repo root (`git rev-parse --show-toplevel`; if that fails, say this is not a git repo and stop):

- `git config --get core.hooksPath` (exit 1 means unset)
- `test -e .githooks/pre-commit` and, if it exists, `cmp -s "<plugin>/githooks/pre-commit" .githooks/pre-commit`
- Read `.codex/fde-harness.json` if it exists. If it is not valid JSON, or not a JSON object, report `fde-harness: invalid .codex/fde-harness.json` and stop: never treat it as absent and never rewrite it. The rules file is its `rules_file` key, default `specs/000-standing-rules.md`. If that value is not a relative path inside the repo, say so and stop.
- `test -e <rules file>`
- `command -v gitleaks` and `command -v python3`
- If `core.hooksPath` is unset: the hooks git runs today, `ls "$(git rev-parse --git-path hooks)"`, ignoring names that end in `.sample`. Note their names only; never read or print their contents.

## 2. Confirm

Show the user a short plan: each item below as "will create" or "already there, left alone". If `core.hooksPath` is unset, warn first that setting it to `.githooks` disables every hook in `.git/hooks` (git runs hooks from one directory only), and list the hooks found in step 1 by name only (or say there are none). Ask the user to confirm, and do nothing until they say yes.

## 3. Pre-commit secret scan

- If `core.hooksPath` is already set to anything but `.githooks`, stop here and show the current value. Explain that the commit guard blocks agent commits until `core.hooksPath` points at a directory holding an exact copy of `<plugin>/githooks/pre-commit`, and that the user decides how to combine it with their current hooks. Do not run the later steps until the user says how to go on.
- If `.githooks/` holds any `*.py`, `*.pyc`, `*.so`, `*.pyd`, `*.pth` or any subdirectory (such as `__pycache__/`), list them and stop: Python could import them in place of the stdlib, so the commit guard refuses that directory. Never delete them; the user decides.
- If `.githooks/pre-commit` matches the plugin's copy (`cmp -s` above), the copy is done.
- If `.githooks/pre-commit` differs (an older hook of this plugin after a plugin upgrade, or the user's own hook), show a diff summary: `git diff --no-index --stat .githooks/pre-commit "<plugin>/githooks/pre-commit"`, then the first lines of the full diff. Ask, as its own question, whether to replace it with the installed plugin's copy. Only after an explicit yes to that replacement: `cp "<plugin>/githooks/pre-commit" .githooks/pre-commit && chmod +x .githooks/pre-commit`. On anything else, leave it and say that agent commits stay blocked until it matches.
- If `.githooks/pre-commit` is missing, copy it without clobbering, then make it executable:
  `mkdir -p .githooks && cp -n "<plugin>/githooks/pre-commit" .githooks/pre-commit && chmod +x .githooks/pre-commit`
- If `core.hooksPath` is unset, ask the user to run this one command themselves, in a terminal: `git config core.hooksPath .githooks`. The commit guard never lets an agent change `core.hooksPath`, by design. Afterwards check that `git config --get core.hooksPath` prints `.githooks`.

## 4. Standing rules

If the rules file is missing, create it from the template without clobbering:
`mkdir -p "$(dirname <rules file>)" && cp -n "<plugin>/templates/standing-rules.md" <rules file>`
Tell the user to read and edit it: the reviewer agents cite it by number and answer `unsure` without it.

## 5. Config

Write `.codex/fde-harness.json` only if it is absent (check with `test -e` right before writing). Ask the user for:

- `test_command`: the command the Stop gate runs (for example `pytest -q` or `npm test`). If they have none, leave the key out: the gate then uses `make check` when that target exists, else skips. Say that the gate stays off until they set `FDE_HARNESS_RUN_REPO_CODE=1` in their own shell, and why: hooks run outside the sandbox. Never set it for them.
- `features_dir`: where `feature-scaffold` creates folders (default `backend/app/features`).

Write only the keys they gave, plus `rules_file` when it is not the default. Keep it valid JSON.

## 6. Reviewer agents

A Codex plugin cannot carry agents, so the `review` skill needs them in the repo. For `reviewer` and `security-reviewer`, copy each file only if it is missing:
`mkdir -p .codex/agents && cp -n "<plugin>/templates/agents/reviewer.toml" "<plugin>/templates/agents/security-reviewer.toml" .codex/agents/`
If a file is already there and differs, leave it alone and say so.

## 7. gitleaks

If `command -v gitleaks` found nothing, tell the user to install it: `brew install gitleaks` on macOS, or their platform's package or a release from https://github.com/gitleaks/gitleaks. Until then the pre-commit hook blocks every commit (it fails closed).

## 8. Report

List what was created and what was left alone, with paths.

Before you report the hook as set up, check `.githooks/` once more, exactly as the commit guard will: `cmp -s` with the plugin's copy, `test -x .githooks/pre-commit`, `git config --get core.hooksPath` prints `.githooks`, and no `*.py`, `*.pyc`, `*.so`, `*.pyd`, `*.pth` or any subdirectory (such as `__pycache__/`) beside it. Never report success when any of these fails: say that agent commits stay blocked and which check failed.

## Rules

- Never overwrite: not `core.hooksPath`, not the `rules_file`, not `.codex/fde-harness.json`, not an agent file, and not an existing `.githooks/pre-commit`, except the upgrade replace in step 3 after the user explicitly confirms that replacement.
- Never delete anything.
- Change nothing before the user confirms in step 2.
- Never commit, push, or use `--no-verify`.
