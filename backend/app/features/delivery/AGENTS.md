# delivery

## Purpose
Sends a run's briefing to the owner's own email address or Slack. Off by default.
Spec: `specs/016-delivery.md`.

## Owns
- `channels.py`: `SmtpChannel`, `SlackChannel`, `DeliveryError(code, handed_over, retriable)`, `channels_from_settings`, `delivery_secrets`.
- `render.py`: plain text. `deliver.py`: once per run, 3 tries, one `deliver` step per channel.
- `runs.delivered_at` (in `db/models.py`): the claim.

## Contracts
- The command line calls `deliver` after a run. No graph node or agent does.
- Claim first, then send. Never send a message again after its handover.

## Never
- Put an address, a webhook, server text or briefing text in a log, a step or an error.
- Send any text of a held briefing.

## Test command
`uv run pytest backend/app/features/delivery` (db tests need `TEST_DATABASE_URL`). No test opens a socket.
