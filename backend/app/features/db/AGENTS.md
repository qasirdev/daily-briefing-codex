# db

## Purpose
Postgres models, sessions and migrations. Spec: `specs/003-app-foundation.md`.

## Owns
- `models.py`: `Task`, `Run`, `RunStep`, `Briefing`, `BriefingItem`, `FocusBlock`.
- `session.py`: `make_engine`, `make_sessionmaker`, `libpq_url`, `DB_CONNECTION_ERRORS`.
- `text.py`: `Storable`, which refuses text Postgres cannot hold.
- `migrations/` (Alembic, configured in `/alembic.ini`), `/docker-compose.yml`, `/scripts/dev_db.sh`.

## Contracts
- Every connection has a 5 s connect timeout. SQL parameters never appear in error text.
- `libpq_url(url)` is the form LangGraph's checkpointer accepts.
- Fixture `db_sessionmaker` (`backend/conftest.py`): each test process creates, migrates and drops a
  database of its own; tables are emptied after each test. Skipped without `TEST_DATABASE_URL`.

## Never
- Change `models.py` without a new Alembic revision; a test compares the two.
- Touch tables outside `Base.metadata`: LangGraph's checkpoint tables share the database.
- Run Alembic in an agent session without `TEST_DATABASE_URL`: it would look up the real URL.

## Test command
`make db-up && make test-db`
