# Reviewers: check the plan before anyone relies on it

## What
Agents that did not write the plan check it before it is published. The verifier asks whether it is correct and complete. The critic asks whether it is safe. They work at the same time. An adversary settles only what they dispute. Plain code turns their verdicts into one outcome.

## Constraints
- Steps after `validate`: `verify` and `critique` in parallel, `challenge` only when needed, then `decide`.
- Reviewers see the screened inputs and the draft. They never see the planner's reasoning or each other's verdicts, and they have no tools or credentials.
- A reviewer answers with one verdict per entry: `ok`, `bad` or `unsure`, and a category from a fixed list. It gives no reasons, so no text of its own can travel further.
- Entries are `item:<n>`, `block:<n>` and `briefing` for the whole. An objection kept from a draft that was rewritten names `earlier` instead.
- An entry goes to the adversary when the two disagree, when either is unsure, or when it cites text that screening flagged as an instruction.
- The adversary can clear a doubt about correctness. If it clears a safety objection by the critic, the briefing is still held, also when another entry was rewritten in between.
- `unsure` is a question, not an objection. The adversary may answer it.
- Outcomes: `allow` publishes. `repair` sends codes back to the planner, within the same limit of two repairs as `validate`. `escalate` saves the briefing as held. `block` saves nothing.
- A reviewer that fails, times out or answers badly holds the briefing. It never counts as approval.

## Acceptance checks
1. When both approve, the briefing is published with the verdict `allow`, and the adversary is not called.
2. An entry both reject goes back to the planner with its codes, and the new draft is reviewed afresh by both.
3. A dispute, an `unsure` and a flagged source each call the adversary, with only those entries.
4. After two repairs, a remaining safety problem blocks the run and saves nothing. Any other remaining problem is held.
5. A critic's objection that the adversary clears is held, whatever a repair changes afterwards. A verifier's is published.
6. A reviewer that errors, is cut off, or leaves out, repeats or invents an entry holds the briefing.
7. A run killed while one reviewer is working resumes without repeating the one that had finished.
8. A link, email address or phone number in the plan that is in none of the entry's sources is sent back for repair.
9. Source and draft text reach a reviewer only inside the `<untrusted_data>` block, and never reach logs, spans or step records.
10. A normal run makes 3 model calls. The most a run can make is 12, the default limit.

## Out of scope
- Publishing or discarding a held briefing, and the evals (the next pull requests).
