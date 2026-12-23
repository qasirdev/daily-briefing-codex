# Demo: the whole app with invented data

## What
`make demo` starts the dashboard with three invented days. It needs Docker, no accounts and no keys. The agents' replies are scripted. Everything else is the real thing: the graph, the checks, the reviewers' rules, the database and the page.

## Constraints
- It makes no model, calendar or mail call, and never builds a client for one. It reads neither `.env` nor the Keychain.
- It uses only a database called `briefing_codex_demo`, which it deletes and makes again at every start. Only the database server's address can be configured (`DEMO_DB_SERVER`), never the name.
- It is reachable from this computer only. The access token is public and opens nothing but this demo.
- The days are counted from today, so there is always a briefing for today.

## The three days
- Today is published. The first draft cited a task that does not exist and was sent back. There are suggested actions to approve, reject and undo.
- Yesterday is held. An invitation asks for private data and the reviewers could not settle whether the plan follows it.
- The day before has no briefing, because every draft had mistakes.

## Acceptance checks
1. The three days have the outcomes above, made by running the real graph.
2. The settings ignore `DATABASE_URL`, `.env` and every secret in the environment.
3. A second start gives the same fresh data.
4. Browser tests run against the demo: sign in, approve and undo, publish a held briefing, add a preference, rate an item, sign out.
5. No page has an accessibility error that axe can find, in light and dark, and none scrolls sideways at 360 pixels.
6. The images are pinned by digest. The app runs as an unprivileged user on a read-only file system, and only this computer can reach it.
7. The image can hold only the code: everything else is left out unless it is listed.
8. CI runs the README's demo command as written, then the browser tests against what it started.
