# App foundation: settings, database, model client

## What
The parts every later feature stands on: typed settings with Keychain references, the Postgres schema, and one OpenRouter client that gives each agent its own list of models.

## Constraints
- Standing rules 2, 7 and 12 apply: no prompt, reply or task text in logs or errors; every call has a timeout; secrets are `keychain:<service>` references, resolved in the app process with a list argv, no shell and a 5 s timeout.
- Each agent (`planner`, `verifier`, `critic`, `adversary`) has its own `LLM_<AGENT>_MODELS`: comma-separated, 1 to 3 entries, first one primary. Changing a model is a `.env` edit.
- `LLM_JUDGE_MODEL` scores evals only. Settings refuse a judge that is also an agent's model.
- A command resolves only the secrets it needs.
- The model client retries connection errors, timeouts, 429, 5xx and unreadable replies at most twice. It never sends the key anywhere but `OPENROUTER_BASE_URL`, and asks for `data_collection: deny` by default.
- Times are stored with a timezone. A briefing date is unique.

## Acceptance checks
1. Defaults match `.env.example` exactly, for every variable listed there.
2. A model list with no entries or more than three is refused, and the error does not show the value.
3. A judge model that an agent also uses is refused, ignoring a `:free` suffix.
4. `keychain:` references resolve only for the requested fields. An unrequested optional secret becomes unset.
5. `repr(settings)` and every error leave out secret values.
6. The client sends the agent's own model list, `max_tokens`, usage accounting and the data policy, and reports the model that answered and its cost.
7. A 503 is retried and then succeeds. A 401 is not retried. A 200 that holds a web page, half a body or an error is a failure too. A reply cut off by the token limit is an error, not a short answer.
8. No error text contains the prompt, the reply or the key.
9. The migration builds exactly the schema in `models.py`, and downgrades cleanly.
10. The database refuses a second briefing for a date, an unknown status, a priority outside 1 to 3 and a focus block that ends before it starts.

## Out of scope
- Local models, streaming and tool calls.
- Tables for actions, feedback and delivery. Their phases add them.
