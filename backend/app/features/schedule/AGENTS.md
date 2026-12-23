# schedule

## Purpose
Works out when the next daily briefing runs. Spec: `specs/002-briefing-schedule.md`.

## Owns
- `schedule.py`: `next_run_at`. No tables, no endpoints.

## Contracts
- `next_run_at(now, tz, at=time(9, 0))` returns an aware datetime in `tz`, strictly after `now`, on a
  weekday. It raises `ValueError` for a naive `now` or an unknown `tz`.

## Never
- Read the clock, do I/O or add a date library.
- Add scheduling, storage or holiday logic here.

## Test command
`uv run pytest backend/app/features/schedule`

## Learnings
- Comparing aware datetimes compares instants, so a missing `astimezone` passes most tests. Only a
  `now` whose own date is ahead of the local date catches it: see the Kiritimati test.
- `ZoneInfo("Europe")` raises an `OSError`, because it is a folder in the timezone database.
- `zoneinfo` reads the operating system's timezone data. An image without it knows no timezone.
