# review

## Purpose
Independent checks on a drafted briefing, and the one decision that follows from them.
Spec: `specs/008-reviewers.md`.

## Owns
- `verdicts.py`: what each reviewer is shown, the reply schema, the strict reply parser.
- `decide.py`: what the adversary must settle, and allow, repair, escalate or block.
- `prompts/`: versioned prompts. Change one by adding a new version.
- `testing.py`: a scripted reviewer for tests.

## Contracts
- Pure code: no client, no I/O. `briefing/graph.py` makes the calls.
- A reply counts only with exactly one verdict for every asked entry. Otherwise the reviewer failed.
- `None` for a reviewer means that it failed, and a failure holds the briefing.
- Any doubt removes a `proposal:<n>`. It never causes a repair, a hold or an adversary call.
- Codes are `<category>:<entry>`, both from our own lists.

## Never
- Ask a reviewer for reasons, or keep any words of its reply.
- Show a reviewer another reviewer's verdict or the planner's messages.
- Let one model clear a safety objection made by another.

## Test command
`uv run pytest backend/app/features/review backend/app/features/briefing`
