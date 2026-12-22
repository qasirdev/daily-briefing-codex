# tasks

## Purpose
The owner's task list. The briefing reads the open ones.
Spec: `specs/004-briefing-inputs.md`.

## Owns
- `schemas.py`: `TaskIn`, `TaskOut`, `TaskUpdate`.
- `repo.py`: `list_tasks`, `list_open_tasks`, `create_task`, `update_task`, `set_status`, `delete_task`.
- `routes.py`: `/api/tasks` (spec 006).
- Table `tasks` (in `db/models.py`).

## Contracts
- `TaskIn(title 1-200 stripped, notes <= 2000 | None, due_date | None, priority 1-3 = 2)`;
  `TaskOut` adds `id` and `status` (`open` | `done`).
- Order: open first, due date ascending nulls last, priority, created_at.
- Repo functions commit; `update_task`, `set_status` return `None` for unknown ids.

## Never
- Log titles or notes (standing rule 2).

## Test command
`uv run pytest backend/app/features/tasks` (db tests need `TEST_DATABASE_URL`)
