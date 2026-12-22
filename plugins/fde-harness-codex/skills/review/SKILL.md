---
name: review
description: Use when a branch is ready for independent review. Runs the reviewer and security-reviewer agents in parallel with fresh context and prints one combined verdict.
---

# Independent review

Optional argument: a base ref (default `origin/main`; the agents fall back to `main`).

## Steps

1. Determine the base ref (the argument, else `origin/main`) and the current branch name with `git branch --show-current`.
2. Check that `.codex/agents/reviewer.toml` and `.codex/agents/security-reviewer.toml` exist. A Codex plugin cannot carry agents, so if they are missing, ask the user to run the `setup` skill and stop.
3. If the branch changes anything in `.codex/agents/` (`git diff --name-only <base>...HEAD -- .codex/agents`), say so above the verdict: the agents that Codex loaded are then the branch's own, and a person must compare them with the base.
4. Start both agents **in parallel**. Give each only the branch and base names: `Review branch <branch> against base <base>.` Do not paste the conversation, your reasoning or your opinion of the code. Each agent needs a fresh context.
5. Read each reply. Each must begin with a `VERDICT:` line. If one does not, treat that reviewer as `unsure` and add a finding saying the output was malformed.
6. Combine the verdicts:
   - any `not-done` gives `not-done`
   - else any `unsure` gives `unsure`
   - else `approve`
7. Print one block:

```
VERDICT: <combined>

reviewer:
<its finding lines, or "no findings">

security-reviewer:
<its finding lines, or "no findings">
```

To post it for `merge_gate.py`, add these lines at the end, with the full commit id that was reviewed:

```
---
Reviewed-Base: <base branch, without origin/>
Reviewed-Head: <git rev-parse HEAD>
```

Keep the finding lines verbatim in the contract format `- [high|medium|low] path:line: problem (rule: specs/000 #N | spec: specs/NNN §x)`.

## Limits

This skill never edits files, commits or pushes. The author of the code does not overrule a `not-done`; fix the findings and run the review again.
