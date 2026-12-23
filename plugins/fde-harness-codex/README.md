# fde-harness-codex

A Codex plugin that puts guard rails around coding agents in any git repo.

## Install
Needs git, Python 3 and [gitleaks](https://github.com/gitleaks/gitleaks).

```bash
codex plugin marketplace add qasirdev/daily-briefing-codex
codex plugin add fde-harness-codex@qasirdev-codex-tools
```

Then start Codex in your repo, review and trust the plugin's hooks when it asks, and run the `setup` skill. It shows a plan and waits for your yes.

## What you get

| Hook | When | What it does |
|---|---|---|
| Environment guard | Before a command or patch | Blocks access to `.env`, `.envrc` and the keychain |
| Commit guard | Before a command | Blocks commits that would skip the secret scan |
| Formatter | After a patch | Formats changed files; reports lint errors it cannot fix |
| Test gate | When the agent stops | Runs your test command, and sends the agent back once if it fails. Off until you turn it on |

| Skill | Use it to |
|---|---|
| `setup` | Prepare a repo. Only a person can start it |
| `interview-to-spec` | Turn an idea into a spec with testable checks |
| `feature-scaffold` | Create a feature folder with its own `AGENTS.md` |
| `adr` | Record an architecture decision |
| `review` | Get a combined verdict from two fresh-context reviewers |
| `eval-writer` | Turn a mistake by an agent into a draft eval case, with invented data |
| `release-check` | Go through what must be true before and after a release tag |

## Settings
`.codex/fde-harness.json` in your repo. Every key is optional.

| Key | Default |
|---|---|
| `test_command` | `make check`, if that target exists |
| `features_dir` | `backend/app/features` |
| `rules_file` | `specs/000-standing-rules.md` |

### Letting hooks run your repo's code
Codex runs hooks outside its sandbox. Your tests, and formatters installed inside the repo, are files an agent can edit, so the hooks do not start them by default. If you accept that, set this in your own shell, not in the repo:

```bash
export FDE_HARNESS_RUN_REPO_CODE=1
```

Without it, only a `ruff` installed outside the repo is used, and the test gate just says that it did not run.

## Scripts for CI
- `scripts/merge_gate.py PR --repo OWNER/NAME --reviewer LOGIN --require CHECK`: passes only when every check is green, each named check ran, and the latest review approves the current commit. A review that was edited afterwards does not count. The review ends with a `---` line, `Reviewed-Base: <branch>` and `Reviewed-Head: <full commit id>`.
  Run the base branch's copy, so that a change to the gate cannot approve itself.
  Fetch it first, and join the steps with `&&` so that a missing file cannot look like a pass:

  ```bash
  gate="$(mktemp -d)/merge_gate.py" && git fetch origin main &&
    git show "origin/main:<path to merge_gate.py>" > "$gate" &&
    python3 -I "$gate" PR --repo OWNER/REPO --reviewer LOGIN --require CHECK
  ```

  In an approval, only `VERDICT: approve` and `[low]` findings may use the word "verdict" or name a
  higher severity. Anything else counts as a refusal.
  It trusts LOGIN: if one account both writes and reviews, it cannot tell that the reviewer was
  independent. Use a separate reviewer account where that matters.
- `scripts/check_pinned_actions.py .github/workflows`: every GitHub Action is pinned to a commit
- `scripts/check_context_budget.py .`: `AGENTS.md` files stay within their size limits
- `scripts/check_harness.py .`: Codex config, agents, skills and hooks are well formed (Python 3.11 or later)

## Limits
- The guards read command text. A deliberately obscured command can get past them, so run a secret scan in CI too.
- The commit guard blocks a commit when it cannot tell which folder it runs in. Run the commit by itself.
- Codex plugins cannot carry agents. `setup` copies the two reviewers into your repo.
- Reviewers are told to be read-only. Codex does not enforce that from an agent file; your session's permissions do.
