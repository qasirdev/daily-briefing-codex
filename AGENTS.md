# daily-briefing-codex

The home of `fde-harness-codex`, a Codex-native harness and plugin, and of a personal daily
briefing built with it: LangGraph agents, a FastAPI server and a Next.js dashboard.

## Repo map
- `specs/`: one spec per feature; `specs/000-standing-rules.md` applies to everything
- `docs/superpowers/plans/`: implementation plans
- `backend/app/features/<name>/`: one folder per feature, each with its own `AGENTS.md`
- `frontend/`: the dashboard, built to plain files that the backend serves
- `.codex/`: Codex config, agents, command rules and hooks for this repo
- `.agents/skills/add-feature/`: the build loop below, as a skill
- `plugins/fde-harness-codex/`: the installable plugin, and the check scripts used here and in CI
- `Dockerfile`, `deploy/demo/`: the demo image; `backend/app/demo.py` holds its invented days
- `docs/setup.md`: the owner's steps for real accounts; an agent never runs them
- `scripts/`, `tests/`: repo tooling and its tests
- `.github/workflows/`: `ci.yml` (check, browser, secrets, supply-chain, codex), `evals.yml`, `release.yml`

## Commands
- `make setup`: run once; turns on the pre-commit secret scan (needs `brew install gitleaks`)
- `make check`: the only gate (lint, types, tests, context budgets, pinned actions, harness
  files, dashboard)
- `make codex-check`: the real Codex CLI, logged out, loads this harness (needs Node)
- `uv run pytest <path>`: one test file while working
- `make browser`: the dashboard in a real browser, on the demo's data (needs `make db-up`)
- `make db-up`, then `make test-db`: the database tests, on Postgres at port 54330

## Conventions
- Python 3.12 through uv. Add dependencies with `uv add`; never edit `uv.lock` by hand.
  `uv` refuses releases younger than 14 days (standing rule 9).
- Scripts under `plugins/` use only the standard library and stay Python 3.9 compatible. The few
  that read TOML need 3.11 and say so; no hook does.
- Hooks exit 0 to allow and 2 to block, with the reason on stderr. They never write to stdout.
  The commit guard blocks a commit it cannot work out. A missing or broken formatter never blocks.
  A test gate that cannot run exits 1, which only shows a message. Hooks run outside the
  sandbox, so they start repo code only with `FDE_HARNESS_RUN_REPO_CODE=1`.
- Tests sit beside the code they cover. Write the failing test first.
- GitHub Actions are pinned to a commit SHA, with the version in a comment.
- One pull request does one thing. Commits carry no tool attribution.
- Keep this file under 80 lines and nested `AGENTS.md` files under 60. Link, do not copy.

## Build loop
1. Write a spec in `specs/` with acceptance checks. Each check becomes a test.
2. Build in small steps, test first. `make check` must pass.
3. Someone other than the author reviews the diff with fresh context.
4. Merge only when CI is green and the review approves the current commit.
5. Write what was learned into the nearest `AGENTS.md`.

## Secrets
- `.env` holds only `keychain:<service>` references. Real values live in the macOS Keychain.
- Never read `.env` or `.envrc`, and never query the keychain. Names are in `.env.example`.
- Never skip the pre-commit hook.

## Off-limits
- `docs/assets/`: private and gitignored
- `uv.lock`: changed only through `uv`
- `specs/000-standing-rules.md`: changed only when the owner asks
