# Planner run: from inputs to a saved briefing

## What
One command, `run`, turns today's tasks and events into a saved briefing: short cited items and a time-blocked focus plan. A LangGraph graph does the work with one agent, the planner. Later phases add the reviewing agents to the same graph.

## Constraints
- Steps: `load_inputs → screen → plan → validate → persist`, with `validate → plan` at most twice for repairs, then `fail`. Plain code chooses every edge.
- The planner has no tools and no credentials. It returns JSON that must match a schema, and code checks everything it says.
- Every item cites a task or event that exists. A clock time in an `observed` item, in any common form, must be a time of what it cites.
- Focus blocks are for known tasks, on the briefing day, at least 15 minutes long. They never overlap each other or a timed event.
- A run may make at most `RUN_MAX_LLM_CALLS` calls, spend `RUN_MAX_COST_USD` and last `RUN_TIMEOUT_S`. Budgets count across resumes; a run that spent one is final.
- Checkpoints are saved in Postgres after each step and deleted after 14 days. They hold task and event text; logs, spans, step records and errors never do.
- One run at a time, and one briefing per date. A second `run` on the same day does nothing unless `--force` is given or the first could not read the calendar.
- LangSmith uploading is switched off in the process, whatever the shell says.

## Acceptance checks
1. A good reply is saved as one briefing with its items, focus blocks, citations and the titles and times of what they cite, and the run records its steps, model, tokens and cost.
2. An invented source, a wrong time, a wrong date, a duplicate item, or a clashing, too short, reversed or impossible focus block is sent back for repair with a code, not text.
3. After two failed repairs the run fails and nothing is saved.
4. A process killed between any two steps resumes at the next one. Finished steps, and paid model calls, are not repeated.
5. A temporary calendar failure gives a tasks-only briefing marked incomplete. A permanent one fails the run.
6. A run that reaches its call, cost or time limit stops with that code. A reply that was cut off or empty still counts towards the cost. A budget failure cannot be resumed; a timeout can.
7. Text that looks like an instruction reaches the planner only inside the `<untrusted_data>` block.
8. No input or reply text appears in logs, spans, step records, errors or the command's output.
9. A second run on the same day is a no-op, an interrupted one is resumed, and two at once cannot both start.
10. `check-models` makes one small structured call per configured model and prints the model, whether the reply parsed, tokens and cost. It is run by a person.

## Out of scope
- Reviewing agents, held briefings, proposals, memory and delivery (later phases).
- The API and dashboard (the next pull requests).
