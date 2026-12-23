---
name: add-feature
description: Use when adding or changing a feature in this repo, to take it from a spec to a reviewed pull request with the repo's own checks.
---

# Add a feature

Follow the steps in order. Do not start one before the previous one is done.

1. **Spec.** Find or write `specs/<NNN>-<slug>.md` with What, Constraints, numbered Acceptance checks, Out of scope and Assumptions. Take the next free number. Each check must be specific enough to become one test. Ask the owner to confirm a new spec before building.
2. **Folder.** Keep the feature in `backend/app/features/<name>/` with its own `AGENTS.md` (purpose, owns, contracts, never, test command, learnings; 60 lines at most) and a `tests/` folder.
3. **Failing tests.** Write one test per acceptance check, named after the behaviour. Run them and confirm that each fails for the expected reason.
4. **Code.** Write the least code that makes them pass.
5. **Gate.** Run `make check`. Fix causes; never weaken a check.
6. **Learnings.** Add what surprised you to the feature's `AGENTS.md`.
7. **Pull request.** One pull request does one thing. Link the spec and say what is not covered.
8. **Review.** The author never reviews alone. Take the reviewers' instructions from the base branch, along with the script that prints them, so the change cannot rewrite either: `git show origin/main:plugins/fde-harness-codex/scripts/agent_prompt.py | uv run --no-config --no-project --isolated --python 3.12 python -I - reviewer --ref origin/main`, and the same for `security-reviewer`. Give each output, with only the branch and base names, to an agent with fresh context. Fix every high and medium finding, then review the new commit again.

Stop and ask the owner when the spec conflicts with `specs/000-standing-rules.md`, or when a reviewer answers `unsure`.
