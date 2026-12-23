# Approvals: nothing changes without a yes

## What
Each suggested action is a card with Approve and Reject. An approved one is carried out at once and can be undone for 24 hours.

## Constraints
- Only the signed-in owner's request can approve, reject or undo. No agent, run or schedule can.
- A suggestion can be approved only while its briefing is today's published one. A held, discarded, replaced or older briefing cannot change anything.
- Carrying out the action and recording it are one database transaction, so there is no half-done state and nothing to retry.
- Each decision is made once. Repeating the same request answers 204 and changes nothing more.
- Undo puts back exactly what the approval changed. If the task was changed since, undo refuses and changes nothing.
- A later run for the same day replaces the cards on the page. An open suggestion of the earlier run no longer exists, so answering it gives 404. What was already approved stays done, and is changed by hand from then on.
- The record keeps what was suggested, what was decided, when, and the values before and after.
- An answer or log line holds a code, never the text of a task or suggestion.

## Endpoints
`POST /api/proposals/{id}/approve`, `/reject` and `/undo` answer 204, 404 for an unknown one, or 409 with a code: `not_current`, `already_decided`, `task_missing`, `preferences_full`, `not_applied`, `undo_expired` or `changed_since`.

## Acceptance checks
1. Approving each kind does what the card says: a new task, a changed task, a finished task, a new preference.
2. Rejecting changes nothing but the record. A rejected suggestion cannot be approved later.
3. Two approvals at the same time create one task.
4. A suggestion of a held, discarded or earlier briefing is refused with `not_current`, and one of a replaced briefing with `not_found`. The page says so, also when the new briefing suggests nothing.
5. A missing task is refused with `task_missing` and a full list with `preferences_full`. The suggestion stays open.
6. Undo reverses each kind. It is refused after 24 hours, and when the task was changed since.
7. Undo of a preference that was there before the approval leaves it there. Adding a line that an approval already added does not make a second one, so undo removes it.
8. The endpoints need a session and a matching `Origin`.
9. The card says in plain words what will change and why, shows its state, and offers only what is possible now.
