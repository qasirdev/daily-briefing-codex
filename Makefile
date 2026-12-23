.PHONY: check dashboard dashboard-dev lint typecheck test context pinned harness codex-check setup db-up db-down test-db migrate run serve check-models eval feedback demo-local browser schedule unschedule demo demo-down

check: lint typecheck test context pinned harness dashboard

# Lint, types, tests and a build of the web page in `frontend/`. Needs Node 24.15 or later.
dashboard: frontend/node_modules/.package-lock.json
	cd frontend && npm run lint && npm run typecheck && npm test && npm run build

dashboard-dev: frontend/node_modules/.package-lock.json
	cd frontend && npm run dev

frontend/node_modules/.package-lock.json: frontend/package-lock.json
	cd frontend && npm ci --no-audit --no-fund
	touch $@

lint:
	uv run ruff check .
	uv run ruff format --check .

typecheck:
	uv run mypy

test:
	uv run pytest -q -n auto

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

# A development Postgres on port 54330 (Docker, or Homebrew's postgresql@16).
db-up:
	scripts/dev_db.sh up

db-down:
	scripts/dev_db.sh down

test-db:
	TEST_DATABASE_URL=postgresql+psycopg://briefing:briefing@localhost:54330/briefing uv run pytest -q -n auto -m db

# These use your .env and Keychain. `run`, `check-models` and `eval` make paid model calls.
migrate:
	uv run python -m backend.app.cli migrate

run:
	uv run python -m backend.app.cli run

# Builds the page first, so that it is there and up to date.
serve: frontend/node_modules/.package-lock.json
	cd frontend && npm run build
	uv run python -m backend.app.cli serve

check-models:
	uv run python -m backend.app.cli check-models

# Stops starting cases at $4. One case only: make eval ARGS="--case busy-day"
eval:
	uv run python -m backend.app.cli eval $(ARGS)

# Every weekday morning on this Mac, and the dashboard on http://localhost:8010.
schedule: dashboard
	uv run python -m backend.app.cli schedule install

unschedule:
	uv run python -m backend.app.cli schedule remove

# Counts only: how many items you marked useful in the last 30 days.
feedback:
	uv run python -m backend.app.cli feedback

# Drives the built dashboard in a real browser, against the demo's data.
browser: dashboard
	cd frontend && npx playwright install chromium --only-shell && npm run browser

# The dashboard with invented data on http://localhost:8000. No accounts, no keys, only Docker.
demo:
	docker compose -f deploy/demo/compose.yaml up --build --wait

demo-down:
	docker compose -f deploy/demo/compose.yaml down --volumes

# The same without an image, while working on the code.
demo-local: dashboard db-up
	uv run python -m backend.app.demo

setup:
	git config core.hooksPath plugins/fde-harness-codex/githooks
