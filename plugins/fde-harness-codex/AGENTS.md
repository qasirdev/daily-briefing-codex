# fde-harness-codex

## Purpose
The installable Codex plugin, and the check scripts this repo runs from git hooks, `make check` and CI.

## Owns
- `scripts/hook_*.py`, `hooklib.py`: Codex hooks, wired up in `hooks/hooks.json` and `.codex/hooks.json`
- `scripts/check_*.py`: checks run by `make check`
- `scripts/verify_codex.py`: drives the real, logged-out Codex CLI (`make codex-check`)
- `scripts/agent_prompt.py`: prints an agent's instructions so another tool can run it
- `githooks/pre-commit`: the secret scan
- `ci/`: the pinned Codex CLI
- `skills/`, `templates/`, `scripts/scaffold.py`: the build workflow for other repos
- `scripts/merge_gate.py`: green checks plus an approving review of the current commit

## Contracts
- Hooks read one JSON event on stdin. File edits arrive as `apply_patch`, with the patch in
  `tool_input.command`; take paths from `hooklib.patch_paths`, never from the patch content.
- Settings come from `.codex/fde-harness.json` through `hooklib.load_config`.

## Never
- Import `backend`, or anything outside the standard library.
- Use syntax newer than Python 3.9 in a hook or git hook. `check_harness.py`, `agent_prompt.py` and
  `verify_codex.py` need 3.11 for `tomllib`, so they run through `uv`.
- Change the two `hooks.json` files separately: a test compares them.
- Edit `templates/agents/` alone: they are exact copies of `.codex/agents/`.
- Run Codex against the developer's own `~/.codex`.

## Test command
`uv run pytest plugins/fde-harness-codex/tests`, then `make codex-check`

## Learnings
- Codex ignores `sandbox_mode` in an agent file, so a "read-only" agent is only an instruction.
- `PLUGIN_ROOT` is set for hooks only. Skills find plugin files relative to their own folder.
- Codex plugins cannot carry agents, so the `setup` skill copies them.
- `codex debug prompt-input` shows what a model would see, without a login.
