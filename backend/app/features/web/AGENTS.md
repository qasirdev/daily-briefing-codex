# web

## Purpose
The local web server: sign-in, request checks, and the built dashboard's files.
Spec: `specs/006-json-api.md`.

## Owns
- `app.py`: `create_app`, middleware, error replies. Routers live beside their feature.
- `auth.py`: `require_user` (via `signed_in`), `same_origin` (via `changes`), `get_session`.
- `pages.py`: serves `frontend/out`; computes the script policy when the server starts.
- `testing.py`: `web_app(sessions)`, `browser(app)` for tests in any feature.

## Contracts
- `create_app` puts `signed_in` on every feature router. A route that changes data adds `changes`.
- Errors are `{"error": "<code>"}`; bad input also lists `fields`. Never values or exception text.

## Never
- Add a route outside `/api/`, or one that needs no session.
- Resolve a secret here beyond `SERVE_SECRETS`.

## Test command
`uv run pytest backend/app/features/web`

## Learnings
- Restart the server after rebuilding the dashboard: the script hashes are read once.
- This FastAPI keeps included routers whole; walk routes with `iter_route_contexts`.
