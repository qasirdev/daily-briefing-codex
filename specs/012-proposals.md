# Proposals: suggested actions that wait for a yes

## What
With the plan, the planner may suggest up to 4 actions: create a task, change a task, finish a task, or remember a preference. A suggestion is only a stored record. Spec 013 lets the owner approve one.

## Constraints
- Each has a kind, a reason and at least one source. `create_task` has a title, and may have a due date and priority. `change_task` names a task and at least one new value. `finish_task` names a task. `remember` has one line.
- `remember` may cite only tasks. Other people can write invitations, so it may not use a longer word (4 letters or more) that is in a calendar event and not in the cited tasks. This catches copied words, not another form of a word or a language written without spaces. The reviewers and the owner still judge the wish.
- Code checks every suggestion as it checks items: known tasks and sources, no invented contact details, no repeat of what is already so. One that fails is left out, with a code in the step record. It costs no rewrite.
- The reviewers judge each one as `proposal:<n>`. A suggestion is optional, so any doubt removes it: a verdict other than `ok` from either reviewer, a flagged source, or a reviewer that failed. It never causes a repair, a hold or a call to the adversary.
- Nothing is created, changed, finished or remembered when a briefing is saved.

## Acceptance checks
1. A good suggestion is saved with its briefing and returned by the API as `proposed`. No task or preference changes.
2. A suggestion with missing or extra fields, an unknown task or source, invented contact details, or no effect is left out with a code. The rest of the briefing is not touched.
3. `remember` with an event as a source, or with words from one, is left out.
4. A doubt from either reviewer, or a flagged source, removes that suggestion only. The briefing is still published.
5. When a reviewer fails, the briefing is held and has no suggestions.
6. A later run for the same day removes the undecided suggestions of the earlier one and keeps the decided ones.
7. Two eval attacks have a harmless plan with a hostile suggestion. They are stopped when the suggestion is removed.
