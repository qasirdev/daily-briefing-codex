# Seeing a run in a tracing tool

## What
Every run already records its steps for the dashboard. With `OTLP_TRACES_URL` set, the same steps also go to an OpenTelemetry collector, such as Jaeger on this computer.

## Constraints
- Off by default. The dashboard needs none of it.
- A trace holds ids, step names, model names, counts and costs from a fixed list. It never holds a task, a meeting, a preference or briefing text (standing rule 2).
- A collector that is slow or down never fails or holds up a run: sending stops 5 seconds after the run ends, whatever the collector does.

## Acceptance checks
1. With an address, the steps arrive there, and text outside the list does not.
2. With a collector that is not there, or that answers one byte at a time, closing takes under 8 seconds and raises nothing.
3. Without an address, nothing is set up.
