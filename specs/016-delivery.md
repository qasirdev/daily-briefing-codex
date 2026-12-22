# Delivery: the briefing in your inbox

## What
After a run, the briefing can also arrive by email, Slack, or both. It is off until the owner turns it on in `.env`.

## Constraints
- Standing rule 5 says that a send needs approval. Here the approval is the owner's own setting: one address and one webhook, both theirs. No agent chooses a recipient or knows that delivery exists.
- A held briefing sends one fixed sentence that says it is waiting, with no text from it. A failed or blocked run sends nothing.
- Each run sends at most once. A run claims its delivery before it sends, so a crash or a repeated command can lose a message but never repeat one. The dashboard always has the briefing.
- A send is tried up to 3 times, and only while the server cannot have the message yet. An error answer from Slack (5xx) counts as having it.
- Email is plain text over verified TLS. Slack text is escaped, with links, mentions and previews off.
- A failed delivery is a step on the run's page. It never changes the briefing or the run's outcome.
- Logs, steps and errors hold a channel and a code: never an address, a webhook or any text of the briefing.
- Only a channel that is switched on has its secret looked up.

## Acceptance checks
1. With delivery off, nothing is sent and no secret of it is looked up.
2. A published briefing is sent once to each channel, with its items and focus times. A second call sends nothing.
3. A held one sends the fixed sentence only.
4. A refused connection is tried 3 times, a refused recipient once, and a failure after the handover never again.
5. One channel's failure does not stop the other, and neither changes the exit code.
6. Text that looks like a Slack mention, link or markup arrives as plain characters.
7. A channel with a missing setting stops the command before any paid call.
