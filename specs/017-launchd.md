# Running every weekday morning

## What
`make schedule` tells macOS to write the briefing at `BRIEFING_AT` (09:00) from Monday to Friday, and to keep the dashboard running on http://localhost:8010. `make unschedule` takes both away.

## Constraints
- Two launchd agents of the signed-in user: `dev.daily-briefing-codex.run` and `dev.daily-briefing-codex.serve`. They need no administrator rights.
- The files hold paths and a time, never a secret. Each job looks up its own secrets in the Keychain when it runs.
- A Mac that sleeps at the set time runs the job when it wakes. One that is switched off does not. The run command writes at most one briefing a day either way.
- launchd uses the Mac's time zone. When it differs from `BRIEFING_TZ`, the command refuses and says so.
- Installing again replaces both jobs. The logs hold ids, codes and counts only, and are readable by the owner alone.
- Only a person runs this. No test starts, stops or lists a real job.

## Acceptance checks
1. The run job has five weekday entries at the configured time and starts `cli run` with full paths.
2. The dashboard job starts at sign-in, restarts if it stops, and uses port 8010.
3. Installing twice leaves two files and stops the old jobs first. Removing twice is not an error.
4. A job that macOS refuses gives exit code 1 and names the job.
5. A different time zone is refused before anything is written.
6. Removing works even when the settings are wrong. A job that macOS does not stop is named with exit code 1, never reported as removed.
