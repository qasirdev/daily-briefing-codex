# Feedback: was this item useful?

## What
Each item of a published briefing has two buttons, Useful and Not useful. The answers show the owner which kinds of item earn their place, and whether a change to the prompts helped.

## Constraints
- One answer per item. Pressing the chosen button again takes the answer back.
- An answer is about the text on the page. A new run for the same day starts without answers.
- Nothing learns from this on its own. No agent sees the answers. The owner may state a preference (spec 011) or change a prompt and run the evals (spec 010).
- `make feedback` prints counts for the last 30 days by label, never the text of an item.

## Endpoint
`PUT /api/briefing/{run_id}/items/{position}/feedback` with `{"useful": true | false | null}` answers 204, or 404 when that run has no published briefing with that item.

## Acceptance checks
1. An answer is saved, replaced and taken back, and the API returns it with the item.
2. Held, discarded and replaced briefings and unknown items answer 404.
3. The endpoint needs a session and a matching `Origin`.
4. The chosen button is marked as pressed for screen readers and by more than colour.
5. `feedback` prints counts only.
