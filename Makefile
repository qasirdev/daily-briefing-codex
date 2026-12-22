.PHONY: check lint typecheck test context pinned setup

check: lint typecheck test context pinned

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

setup:
	git config core.hooksPath plugins/fde-harness-codex/githooks
