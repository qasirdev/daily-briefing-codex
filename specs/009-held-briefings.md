# Held briefings: the owner decides

## What
When the reviewers hold a briefing, the owner sees it with their concerns, then publishes or discards it.

## Constraints
- A concern is a category and the entry it is about, from fixed lists. The page words them in plain English.
- Entries are numbered as the reviewers saw them. Focus blocks are shown in time order, so each keeps its number.
- The decision names the run that wrote the text. A later run replaces the day's text, and a decision about the old text must never apply to the new one.
- A decision is made once. Only a held briefing can be decided, and nothing but the owner's request does it.
- Publishing changes only what the dashboard says about the briefing. It does not change a task or calendar, or send anything.

## Acceptance checks
1. A held briefing is saved with its concerns, and the API returns them. A published one has none.
2. `POST /api/briefing/{run_id}/review` with `publish` or `discard` answers 204 and records when it was decided.
3. Repeating the same decision answers 204 and changes nothing. A different second decision answers 409.
4. A run that has no held briefing, or whose text was replaced by a later run, answers 404.
5. It needs a session and a matching `Origin`.
6. The page lists the concerns, marks each item they are about, and offers both choices. After a decision it shows the new state.
7. When a later run replaces the text on an open page, the page says so, and offers the choices only after the owner has confirmed that.

## Out of scope
- Editing a held briefing. Run it again with `make run ARGS=--force` instead.
