# briefing

## Purpose
Turns today's tasks and events into one saved, cited briefing with focus blocks.
Specs: `specs/005-planner-run.md`, `specs/008-reviewers.md` (its rules live in `../review/`).

## Owns
- `graph.py`: the LangGraph graph, `GraphDeps`, `BriefingState`. Code chooses every edge.
- `service.py`: `start_run`, `resume_run`, the time limit, checkpoint clean-up.
- `prompt.py` and `prompts/`: versioned prompts. Change a prompt by adding a new version.
- `schema.py`, `validate.py`: what a reply must look like, and the code checks on it.
- `store.py`: `SqlBriefingStore`; one briefing per date. `routes.py`: `/api/briefing` (spec 006).

## Contracts
- State is saved after every step, so it holds plain JSON only: no clients, no secrets.
- A step's writes must be safe to repeat, because a killed step runs again.
- Every model call goes through `ask`, which counts it against the run's limits.
- A proposal is only a record. Nothing here changes a task or a preference (spec 012).
- Problem codes carry positions and our own field names, never reply text.

## Never
- Put task, event or reply text in logs, spans, step records or errors.
- Give an agent tools, credentials or another agent's reasoning.
- Place source text outside `render_untrusted`.

## Test command
`uv run pytest backend/app/features/briefing` (`db` tests need `TEST_DATABASE_URL`)

## Learnings
- `verify` and `critique` run side by side, so their step records come in either order.
- A state key cannot share a node's name: the `verify` node writes `verifier`.
- `validate` clears the last round's verdicts, so an old approval never covers a new draft.
- LangGraph saves checkpoints in the background by default. `durability="sync"` is what makes a killed run repeat nothing.
