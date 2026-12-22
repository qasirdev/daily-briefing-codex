# JSON API

## What
The server behind the dashboard: sign in, read briefings and runs, and keep the task list. It also serves the built dashboard, so the browser talks to one address only.

## Constraints
- It listens on 127.0.0.1 and serves one owner. Only `POST /api/session` works without signing in.
- Signing in needs `APP_ACCESS_TOKEN` (16 characters or more) and sets a signed, HttpOnly, SameSite=Strict cookie for 7 days. The server refuses to start without that token and a `SESSION_SECRET` of 32 characters or more. Changing either one ends every session.
- Signing out also ends that session on the server, until the server restarts.
- Every request that changes something must carry an `Origin` that matches the address it was sent to.
- Only known host names are answered, which stops DNS rebinding.
- Errors are JSON with a fixed code. They never contain exception text, titles or input values.
- The server looks up only the database, access token and session secrets. It never holds the model or calendar keys.
- Responses forbid framing and content sniffing. API responses are not cached. Pages may run only the scripts that were built with them.

## Endpoints
| Request | Result |
|---|---|
| `POST /api/session`, `GET`, `DELETE` | sign in, check, sign out |
| `GET /api/briefing?day=` | that day's briefing (default today), its latest run, and the next run time |
| `POST /api/briefing/{run_id}/review` | publish or discard a held briefing (spec 009) |
| `GET /api/runs?before=` | runs, newest first, 20 at a time |
| `GET /api/runs/{id}` | one run with its steps |
| `GET`, `POST /api/tasks`; `PATCH`, `DELETE /api/tasks/{id}` | the task list |
| `PUT /api/briefing/{run_id}/items/{position}/feedback` | was this item useful (spec 014) |
| `POST /api/proposals/{id}/approve`, `/reject`, `/undo` | answer a suggested action (spec 013) |
| `GET`, `POST /api/preferences`; `DELETE /api/preferences/{id}` | standing wishes (spec 011) |

## Acceptance checks
1. Every API route except sign-in answers 401 without a session. A test walks all routes, so a new one cannot be forgotten.
2. A wrong token, a short or missing secret, and a changed, expired or signed-out cookie are all refused.
3. Every changing request without a matching `Origin` is refused with 403, even when signed in. An unknown host gets 400.
4. The briefing response holds items with their label and the titles of what they cite, focus blocks in time order, whether an input was missing, and whether it is held for review.
5. Runs page through without gaps or repeats, and show models, tokens, cost, outcome and each step's result.
6. Tasks can be added, edited, finished and deleted. Bad input gets 422 naming the field, without echoing the value.
7. When the database is down, the API answers 503 with a code and stays up. An unexpected error answers 500 with a code and no detail.
8. Pages are served with a policy that allows only their own inline scripts, by hash.

## Out of scope
- Starting a run from the browser: runs are scheduled or started from the command line.
- Approvals, memory and feedback (later phases).
