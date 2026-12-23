# Dashboard

## What
The web page where the owner reads the day's briefing, keeps the task list and sees past runs.

## Constraints
- It is built to plain files that the API server serves, so the browser talks to one address and nothing else runs.
- It gets data only from the API (spec 006) and checks every reply before showing it.
- Text from tasks, the calendar or a model is shown as text. It never becomes markup or a link.
- It never stores the access token. The session cookie is not readable by scripts.
- It works from 360 pixels wide, by keyboard, in light and dark, and without motion.

## Acceptance checks
1. Without a session only the sign-in form shows. A wrong token is explained, and an expired session returns to the form.
2. The day shows each item with its label and the names of what it cites, and a strip to scale with cited meetings and suggested focus time. Times use the briefing's time zone.
3. A held, discarded or incomplete briefing says so before its content. A day without one says why: failed, still running, or not due yet.
4. Markup inside an item is shown as typed.
5. Tasks can be added, edited, finished and deleted. A refused change keeps what was typed and names the field. Deleting asks first, and a double click adds one task.
6. Run history pages back and forth. A run shows its outcome, models, tokens, cost and steps.
7. When the server cannot be reached, the page says so and can try again.
8. `make check` lints, type-checks, tests and builds the dashboard, in CI too.

## Known limits
- The strip shows only meetings that the briefing cites, not the whole calendar. The page says so.
- Browser tests of the whole flow come with approvals (phase 3).
