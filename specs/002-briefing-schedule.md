# Briefing schedule

## What
A pure function, `next_run_at(now: datetime, tz: str, at: time = time(9, 0)) -> datetime`, in `backend/app/features/schedule/schedule.py`. It returns the earliest Monday to Friday moment at local time `at` in timezone `tz` that is strictly after `now`.

The briefing should be ready at 09:00 on weekdays in the user's own timezone, including across clock changes. The dashboard uses this to show the next run. This feature runs nothing itself.

## Constraints
- Python standard library only (`zoneinfo`).
- Pure: no I/O, no clock reads (`now` is passed in), no global state.
- `now` may be in any timezone; it is converted to `tz` before comparing.
- The result is an aware datetime whose `tzinfo` is `ZoneInfo(tz)`.

## Acceptance checks
The timezone is `Europe/London` and `at` is 09:00 unless stated.

1. Mon 2027-03-01 08:59 gives Mon 2027-03-01 09:00.
2. Mon 2027-03-01 09:00 gives Tue 2027-03-02 09:00 (strictly after).
3. Fri 2027-03-05 09:01 gives Mon 2027-03-08 09:00.
4. Sat 2027-03-06 12:00 gives Mon 2027-03-08 09:00.
5. A `now` in UTC is compared in local time (BST, UTC+1): Mon 2027-06-07 07:59 UTC gives Mon 2027-06-07 09:00 London, and Mon 2027-06-07 08:30 UTC gives Tue 2027-06-08 09:00 London.
6. Across the clock change on Sun 2027-03-28: Fri 2027-03-26 10:00 UTC gives Mon 2027-03-29 09:00 London, which is 08:00 UTC.
7. A `now` without a timezone raises `ValueError`.
8. An unknown `tz` raises `ValueError`, including `Mars/Base` and `Europe` (a folder in the timezone database).

## Out of scope
- Running the briefing: launchd does that from phase 1.
- Saved settings, database, endpoints.

## Assumptions
- Public holidays are run days.
- If `at` falls in a clock-change gap or overlap, the result is what `datetime.combine` gives. 09:00 in London never does.
