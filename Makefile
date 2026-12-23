.PHONY: check lint typecheck test context pinned harness codex-check setup

check: lint typecheck test context pinned harness

lint:
	uv run ruff check .
	uv run ruff format --check .

typecheck:
	uv run mypy

test:
	uv run pytest -q

context:
	python3 plugins/fde-harness-codex/scripts/check_context_budget.py .

pinned:
	python3 plugins/fde-harness-codex/scripts/check_pinned_actions.py .github/workflows

harness:
	uv run python plugins/fde-harness-codex/scripts/check_harness.py .

# Proves that the pinned, logged-out Codex CLI loads this harness. Needs Node; no key or model call.
codex-check:
	npm ci --ignore-scripts --no-audit --no-fund --prefix plugins/fde-harness-codex/ci
	uv run python plugins/fde-harness-codex/scripts/verify_codex.py --codex plugins/fde-harness-codex/ci/node_modules/.bin/codex

setup:
	git config core.hooksPath plugins/fde-harness-codex/githooks
