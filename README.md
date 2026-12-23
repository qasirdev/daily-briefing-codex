# daily-briefing-codex

A personal daily briefing built from your tasks and calendar, inside a **Codex-native harness**: `AGENTS.md` rules, skills, agents, command rules, hooks and an installable plugin.

> **Status: phase 3 of 4.** A planner agent writes a cited briefing, reviewer agents check it, and you read it in the browser. It can suggest actions, and none happens until you approve it. The last phase adds delivery, a one-command demo and signed releases.

## Try it
You need Docker. Nothing else: no account, no key.

<!-- demo:start -->
```bash
make demo
```
Open http://localhost:8000 and sign in with the access token `demo-access-token-not-a-secret`.
<!-- demo:end -->

Three invented days are waiting. Today's briefing has suggested actions to approve and undo. Yesterday's is held, because an invitation asked for private data. The day before failed, and its run says why. The agents' replies are scripted; everything else is the real app. `make demo-down` removes it.

## The harness

| Part | What it does |
|---|---|
| `AGENTS.md`, one per area | Short rules, loaded only where they apply |
| `.codex/config.toml` | Sandbox and approval defaults |
| `.codex/rules/` | Commands that need a yes, or are forbidden |
| `.codex/agents/` | Explorer, implementer, reviewer and security reviewer |
| `.codex/hooks.json` | Guards `.env` and commits, formats code, and can run the tests before the agent stops |
| `.agents/skills/` | The build loop for this repo |
| `plugins/fde-harness-codex/` | [The same workflow as a plugin](plugins/fde-harness-codex/README.md) for any repo |

```bash
codex plugin marketplace add qasirdev/daily-briefing-codex
codex plugin add fde-harness-codex@qasirdev-codex-tools
```

## How a change is made
1. A short spec in `specs/`, with checks that can each become a test.
2. Tests first, then code, until `make check` passes.
3. A pull request that does one thing.
4. A reviewer with fresh context, who takes the rules from the main branch and not from the change.
5. `merge_gate.py` allows the merge only when every check is green and the latest review approves the current commit.

## What is checked

| Command | Proves |
|---|---|
| `make check` | Lint, types, tests, size limits for `AGENTS.md`, pinned Actions, well-formed harness files, and the dashboard's own lint, types, tests and build |
| `make browser` | The dashboard in a real browser: approve and undo, held briefings, accessibility, small screens |
| `make codex-check` | The real Codex CLI, logged out, loads the rules, agents and skills, gives the expected decision for each sample command, and installs the plugin into an empty home |
| `make eval` | The agents, scored on invented days: useful plans, and attacks the reviewers must stop. It costs money (no new case starts after $4), so a person starts it. No live run has been made yet |
| CI | All of the above except the evals, a secret scan, a dependency audit and a software bill of materials |

## Limits
- `make codex-check` shows that Codex loads the harness. It does not run a live Codex session, which needs an account.
- The guards read command text, so a deliberately obscured command can get past them. The secret scan in CI is the final check.
- "Read-only" agents are told not to write. Codex does not enforce that from an agent file.

## Set up
Needs [uv](https://docs.astral.sh/uv/), [gitleaks](https://github.com/gitleaks/gitleaks) and Node 24.15 or later.

```bash
uv sync
make setup        # turns on the secret scan before each commit
make check
make codex-check
```
