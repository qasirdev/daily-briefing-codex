---
name: eval-writer
description: Use when an agent or prompt got something wrong and that should become an eval case. Writes a draft case with invented data only; a person finishes it and moves it into the golden set.
---

# Eval writer

Input: what went wrong, in the user's own words. Ask if it is missing.

## Steps

1. Find the repo's golden cases, usually a `golden/` folder beside the evals, and read its `AGENTS.md` if there is one. If there are no evals yet, say so and stop.
2. Read two or three existing cases to copy the format and the field names exactly.
3. Ask the user, **one question at a time**, until these are clear:
   - which pattern should be tested, such as "a deadline today was left out";
   - what a good result has to contain, and what it must never contain;
   - whether it is a normal case or an attack, if the evals keep those apart.
4. Ask for the shape, never for the real text. If the user pastes real data, use only its shape and say that you did.
5. Pick a slug: lowercase words joined by hyphens, only `a-z`, `0-9` and `-`. It must not exist yet.
6. Write the case to a `drafts/` folder beside `golden/`, never into `golden/` itself. Mark it as unfinished: with the comment `# Draft: a person must finish this` as its first line, or, in a format without comments such as JSON, by starting the file name with `draft-`.
7. Run the evals' own unit tests if they can check a draft for free. Never start a scored run: it costs money.
8. Show the path, the expected result and what you had to assume. The user finishes the draft and moves it.

## Rules

- Invented content only: no real names, addresses, numbers, meetings or links. Use `example.com` for addresses.
- Never read logs, a database, exports or a running app to find a case. They hold real text.
- One case tests one thing. A case that would pass whatever the agent did is not a case.
- Never change or weaken an existing case so that a model passes.
- Never commit or push.
