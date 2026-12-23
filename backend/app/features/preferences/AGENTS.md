# preferences

## Purpose
The owner's standing wishes, read by every plan. Spec: `specs/011-preferences.md`.

## Owns
- `schemas.py`: what one line may hold. `repo.py`: the list and its limit. `routes.py`: `/api/preferences`.
- Table `preferences` (in `db/models.py`).

## Contracts
- Repo functions do not commit, so an approved proposal can add one in its own transaction.
- `add_preference` returns the line and whether it is new, or `None` when the list is full.

## Never
- Log a preference, or keep one that the page does not show.
- Add one without the owner's request.

## Test command
`uv run pytest backend/app/features/preferences` (needs `TEST_DATABASE_URL`)
