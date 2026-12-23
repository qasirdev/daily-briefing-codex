# Briefing inputs: tasks, calendar, screening

## What
The two things a briefing is made from, the owner's open tasks and today's calendar events, and the cleaning that all of their text goes through before a model sees it.

## Constraints
- Google Calendar is read-only. The app asks for one scope, `calendar.events.readonly`, and refuses a token that carries any other.
- Calendar and task text is untrusted. It is cleaned, shortened, flagged when it looks like an instruction, and wrapped as data. Flagged text is kept: later checks decide.
- Task and event text never appears in logs or errors, only ids and counts. Neither do tokens or response bodies.
- A temporary calendar failure (429, 5xx, timeout) is retried twice, then raises `CalendarError`. A permanent one (another 4xx, or a wrong scope) raises at once.
- "Today" is the owner's local day, including on the two days a year when the clocks change.
- Tests and the demo use invented events from a YAML file, never a real calendar.

## Acceptance checks
1. A task title is trimmed and must be 1 to 200 characters, notes at most 2,000, priority 1 to 3.
2. Tasks list open first, then by due date with undated last, then priority, then age.
3. Updating or deleting an unknown task changes nothing and says so.
4. Events cover exactly the local day: 23 or 25 hours long when the clocks change.
5. A token with a wider scope is refused before any event is read.
6. A 503 is retried. A 401 is not. No error contains a token or a response body.
7. Paging stops after five pages and logs only counts.
8. Hidden control characters are removed; instruction-like text is flagged, even when split by invisible joiners or lying beyond the length limit.
9. No input text can close the `<untrusted_data>` block.
10. The Google sign-in helper asks only for the read-only scope and writes nothing to disk.

## Out of scope
- Creating or changing calendar events, reading attendees, and other calendar providers.
- The task API and pages (a later pull request).
