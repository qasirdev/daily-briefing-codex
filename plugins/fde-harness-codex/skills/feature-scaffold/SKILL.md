---
name: feature-scaffold
description: Use when starting a new feature that has a spec. Creates its folder with AGENTS.md, package files and tests, then fills in AGENTS.md from the spec.
---

# Feature scaffold

Input: the feature name (lowercase letters, digits and underscores, starting with a letter) and, if there is one, the path of its spec in `specs/`.

`<plugin>` is the plugin's folder: `../../` from the folder that holds this file. Use its full path in every command.

## Steps

1. Run the script from the repo root:

   `python3 "<plugin>/scripts/scaffold.py" feature . <name>`

   It creates the folder under the repo's `features_dir` (from `.codex/fde-harness.json`, default `backend/app/features`) and prints the three created paths. If it exits with an error (bad name, the folder exists, or a `features_dir` outside the repo), report the message to the user and stop. Do not create files by hand to work around it.
2. Read the spec (ask for its path if unknown). Edit only the `AGENTS.md` the script printed:
   - **Purpose**: one or two sentences from the spec's What.
   - **Owns**: the modules, tables and endpoints this feature will hold.
   - **Contracts**: the public functions, routes and schemas other code may rely on.
   - **Never**: the spec's Constraints that an agent could break by accident.
   - **Test command**: the exact command that runs this feature's tests.
   - **Learnings**: leave the heading with no entries.
3. Check the budget: `AGENTS.md` must stay at or under 60 lines. Be terse and link to the spec instead of copying it.

## Rules

- Do not write feature code here; that is the build step, driven by the spec's acceptance checks.
- Never commit or push.
