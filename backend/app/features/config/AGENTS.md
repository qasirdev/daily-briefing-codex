# config

## Purpose
Typed settings and `keychain:<service>` secrets. Spec: `specs/003-app-foundation.md`.

## Owns
- `settings.py`: `Settings`, `AgentRole`, `load_settings`, `load_database_url`. `keychain.py`: resolvers.
- No tables, no endpoints.

## Contracts
- `Settings.models_for(role)` gives one agent's models, primary first (1 to 3).
- `load_settings(resolver=None, resolve=None, **overrides)`: `resolve` names the fields whose
  references may be looked up. Other references become `None`, or stay raw on a required field, which
  the command must then not use.
- Tests pass a `DictResolver`. Defaults equal `.env.example`; a test compares them.

## Never
- Read `.env`, or call `load_settings()` without a fake resolver, in tests or agent sessions.
- Use a shell, or an unchecked service name, with `security`.
- Put a secret, the subprocess's stderr or a setting's value in an error or log.
- Build `Settings` in tests without `_env_file=None`.

## Test command
`uv run pytest backend/app/features/config`
