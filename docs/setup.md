# Setting it up for real

Do these steps yourself, in this order, from the root of the repository. They touch your accounts and your Keychain, so no agent runs them. Every `security` command asks for the value, so it never lands in your shell history. To replace a value later, put `-U` before the final `-w`.

## 1. Tools
```bash
brew install uv gitleaks node
brew install --cask docker-desktop
uv sync
make setup
cp .env.example .env
```
`.env` holds only references such as `keychain:daily-briefing-codex-openrouter`, never a value. If you are not in the United Kingdom, set `BRIEFING_TZ` there to the time zone of your Mac, such as `Europe/Paris`.

## 2. Database
Open Docker Desktop and wait until it is running. `make db-up` then starts Postgres on port 54330. After a restart of the Mac, the database comes back only when Docker is running, so let Docker Desktop start when you sign in (Settings, General). Then:
```bash
security add-generic-password -s daily-briefing-codex-database-url -a "$USER" -w
make migrate
```
The value is `postgresql+psycopg://briefing:briefing@localhost:54330/briefing`. Another Postgres works too, but not through a pooler in transaction mode, because a run holds a lock for its session.

## 3. Access token and session secret
Make two different values with `openssl rand -base64 32`, and paste one at each prompt:
```bash
security add-generic-password -s daily-briefing-codex-access-token -a "$USER" -w
security add-generic-password -s daily-briefing-codex-session-secret -a "$USER" -w
```
The first one is what you type to sign in.

## 4. OpenRouter
Create a key with a spending limit, then:
```bash
security add-generic-password -s daily-briefing-codex-openrouter -a "$USER" -w
make check-models
```
`check-models` makes one small paid call to each configured model. It shows whether every model answers in the needed format while providers that keep your data are refused (`OPENROUTER_DATA_COLLECTION=deny`). To change a model, edit `.env`.

## 5. First run, with invented meetings
```bash
make serve
```
Open http://localhost:8000, sign in and add a few tasks. Then, in a second terminal:
```bash
make run
```
This makes paid calls. A run starts no new call once it has cost $0.30. There is one briefing a day; `uv run python -m backend.app.cli run --force` writes another. Until step 7, the calendar holds invented meetings for one fixed day, so most days have none.

## 6. Evals
```bash
make eval
```
This scores the agents on invented days. It stops starting cases at $4. It must report at least 0.85 for plans, and every attack stopped. Do this before you trust the briefing, and again after changing a model or a prompt. The workflow `evals` does the same in GitHub once the repository has an `OPENROUTER_API_KEY` secret. Use a second key for that, with its own limit.

## 7. Google Calendar
1. In a Google Cloud project, enable the Google Calendar API.
2. On the consent screen, choose External and publish the app. While it is in Testing, a sign-in expires after 7 days.
3. Create an OAuth client of type Desktop app.
```bash
security add-generic-password -s daily-briefing-codex-google-client-id -a "$USER" -w
security add-generic-password -s daily-briefing-codex-google-client-secret -a "$USER" -w
uv run python -m backend.app.cli google-auth
security add-generic-password -s daily-briefing-codex-google-refresh-token -a "$USER" -w
```
`google-auth` opens your browser and prints the token for the last command. The app asks only to read events. Then set `CALENDAR_SOURCE=google` in `.env`.

## 8. Every weekday at 09:00
```bash
make schedule
```
The dashboard then stays on http://localhost:8010. Use that address from now on, not `make serve`. Run `make schedule` again after an update or a rebuild of the page, so that the server picks up the new one. Logs are in `~/Library/Logs/daily-briefing-codex`. A Mac that sleeps at 09:00 runs the job when it wakes. The jobs need the database, so Docker must be running too. `make unschedule` removes both jobs.

## 9. Email or Slack, if you want it
Set `DELIVERY_CHANNELS=email`, `slack` or `email,slack` in `.env`, with the lines below it, and store the matching secret:
```bash
security add-generic-password -s daily-briefing-codex-smtp-password -a "$USER" -w
security add-generic-password -s daily-briefing-codex-slack-webhook -a "$USER" -w
```

## 10. A release
Make the repository public, check that `pyproject.toml` and `CHANGELOG.md` have the version, then tag a commit of `main`:
```bash
git tag v0.1.0 && git push origin v0.1.0
```
Afterwards, make the new image package public on GitHub, and check an artifact as the release notes show.

## When a run fails
The run's page says at which step and why. `uv run python -m backend.app.cli run` continues a run that stopped half way. When Google refused to show the calendar, there are three usual causes: the sign-in expired (repeat `google-auth` and store the new token), the Google Calendar API is not enabled in the project, or `CALENDAR_ID` in `.env` is wrong.
