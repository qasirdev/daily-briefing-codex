# Preferences: what every plan should respect

## What
A short list of standing wishes in the owner's words, such as "No focus work after 16:00". Every plan reads it. The owner adds and deletes entries on a page of their own.

## Constraints
- At most 30 preferences, each one line of 1 to 200 characters. The same line is kept once.
- They live in the app's own database. There is no hidden memory: what the page shows is everything the planner is told.
- The planner and the reviewers see them with the day's data, screened like every other text and never as instructions to them. If one reads like an instruction to an assistant, the adversary checks the plan as a whole. A preference can change how a day is planned. It cannot change the rules, the format or what needs approval.
- Nothing but the owner's own request adds or deletes one. Spec 012 lets the planner suggest one.

## Acceptance checks
1. A preference can be added, listed oldest first, and deleted. Adding the same line again returns the one that is there.
2. An empty, too long or multi-line text is refused with 422. The 31st is refused with 409 `preferences_full`.
3. The API needs a session, and changes need a matching `Origin`.
4. A run gives them to the planner and to each reviewer, only inside the `<untrusted_data>` block.
5. The page lists them, explains what they do, adds one, and asks before it deletes one.
