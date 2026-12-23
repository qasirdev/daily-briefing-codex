# frontend

## Purpose

The dashboard: read the day's briefing, keep the task list, see past runs.
Spec: `specs/007-dashboard.md`. API: `specs/006-json-api.md`.

## Owns

- `app/`: one folder per page. Pages are static files, so a run's id is in the query.
- `e2e/`: tests in a real browser. `lib/use-change.ts`: sends one change at a time.
- `components/`: `shell.tsx` (sign-in, navigation), one file per screen, `day-strip.tsx`.
- `lib/schema.ts`: the API's replies in Zod. `lib/api.ts`: the only place that calls `fetch`.
- `lib/words.ts`: what server codes mean in plain English. `lib/testing.tsx`: a stand-in server.

## Contracts

- Every reply is parsed by a schema before use. A field added to the API is added there too.
- A briefing's times use its own time zone (`view.tz`), never the browser's.
- Solid means fixed (meeting, observed). Dashed means proposed (focus time, suggested).

## Never

- Turn calendar, task or model text into markup or links. No `dangerouslySetInnerHTML`.
- Store the access token, or load anything from another address: the page's policy blocks it.
- Use Next.js features that need a Node server (route handlers, server actions, middleware).

## Commands

- `make dashboard`: lint, types, tests and build. `make serve` builds the page and serves it.
- `make browser`: tests in `e2e/` against the demo (`specs/015-demo.md`). Needs `make db-up`.
- `make dashboard-dev`: live reload on port 3010. Set `DEV_ORIGINS=http://localhost:3010`.

## Learnings

- Restart `make serve` after a build: the server reads the allowed script hashes once.
- `npm install` picks only releases that are at least 14 days old (`.npmrc`).
