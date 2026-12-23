# approvals

## Purpose
The only code that acts on a suggestion, and only after the owner says yes.
Spec: `specs/013-approvals.md`.

## Owns
- `actions.py`: `Actions.approve`, `reject`, `undo`, and `Refused` with its codes.
- `routes.py`: `/api/proposals/{id}/{answer}`. The cards are read through `/api/briefing`.

## Contracts
- One transaction per call: the change and its record are saved together or not at all.
- Lock order: briefing, proposal, task. `SqlBriefingStore.save` also starts with the briefing.
- A repeated call is a success that changes nothing.
- `before` and `after` are whole-task snapshots. Undo runs only when the task still equals `after`.

## Never
- Call this from a run, an agent or a schedule.
- Put suggestion or task text in an error or a log line.

## Test command
`uv run pytest backend/app/features/approvals` (needs `TEST_DATABASE_URL`)
