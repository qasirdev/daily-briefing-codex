# daily-briefing-codex

A personal daily briefing built from your tasks and calendar, inside a **Codex-native harness**: `AGENTS.md` rules, skills, agents, command rules, hooks and an installable plugin.

Every weekday morning it reads your open tasks and your calendar, and writes a short plan: what matters, when to do it, and which source each line comes from. Other agents check the plan before you see it. Nothing in it changes anything until you approve it.

## Try it
You need Git, Make and Docker, with Docker running. No account, no key. Clone this repository, open a terminal in its folder, and run:

<!-- demo:start -->
```bash
make demo
```
Open http://localhost:8000 and sign in with the access token `demo-access-token-not-a-secret`.
<!-- demo:end -->

Three invented days are waiting. Today's briefing has suggested actions to approve and undo. Yesterday's is held, because an invitation asked for private data. The day before failed, and its run says why. The agents' replies are scripted; everything else is the real app. `make demo-down` removes it.

## How it works

```mermaid
flowchart LR
  inputs["Tasks and calendar"] --> screen["Screen<br/>mark as untrusted"]
  screen --> planner(["Planner"])
  planner --> validate["Validate<br/>sources, times"]
  validate -- "mistakes, at most 2 rewrites" --> planner
  validate -- "still wrong" --> failed["Failed"]
  validate --> verifier(["Verifier<br/>is it correct?"]) & critic(["Critic<br/>is it safe?"])
  verifier & critic --> gate{"Agree, and no<br/>suspicious source?"}
  gate -- no --> adversary(["Adversary<br/>settles it"])
  gate -- yes --> decide["Decide"]
  adversary --> decide
  decide -- "rewrite" --> planner
  decide -- "publish or hold" --> you["You<br/>read, approve, undo"]
  decide -- "unsafe after 2 rewrites" --> blocked["Blocked"]
```

Rounded boxes are model calls. Everything else is plain code, including every decision about what happens next.

- **Agents have no tools and no keys.** They get text and return JSON that must match a schema.
- **A reviewer that fails is not a yes.** The briefing is held until you look at it.
- **Suggested actions wait.** A new task, a change or a preference is a card with Approve, Reject and Undo.
- **A run can be killed.** It continues from its last finished step, without paying for it again.
- **It has limits.** 12 model calls, $0.30 and 5 minutes per run.

Built with LangGraph, FastAPI, Postgres and Next.js. Models come from OpenRouter, with one list per agent in `.env`. `specs/` says what each part must do and how that is checked.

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
- **The agents' quality is not proven yet.** The evals and their pass mark (0.85, and every attack stopped) are in the repository, but no scored run with real models has been published. The tests and the demo use scripted replies.
- **Some parts have only been tested with stand-ins:** Google Calendar, email, Slack, the weekday jobs on macOS and the release workflow. None of them has been used for real yet.
- It is for one person, on their own computer.
- `make codex-check` shows that Codex loads the harness. It does not run a live Codex session, which needs an account.
- The guards read command text, so a deliberately obscured command can get past them. The secret scan in CI is the final check.
- "Read-only" agents are told not to write. Codex does not enforce that from an agent file.

## Set up
To use it with your own tasks and calendar, follow [docs/setup.md](docs/setup.md). To work on the code you need [uv](https://docs.astral.sh/uv/), [gitleaks](https://github.com/gitleaks/gitleaks), Docker and Node 24.15 or later:

```bash
uv sync
make setup        # turns on the secret scan before each commit
make db-up        # Postgres on port 54330
make check
make test-db      # the tests that need the database
```

[CHANGELOG.md](CHANGELOG.md) lists the versions. No release has been made yet. Each one will come with a signed statement of origin, to check with `gh attestation verify`.
