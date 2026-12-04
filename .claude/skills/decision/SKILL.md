---
name: decision
description: Add the next numbered decision (Dn) to the work log in .worklog/README.md from its template, with the human's chosen option and reasoning. Use when a real design, data, tooling, interface or agent-setup choice is made.
argument-hint: "[short decision title]"
allowed-tools: Read, Edit, Bash(git log *), Bash(grep *), Bash(wc *)
---

Add a new decision entry to `.worklog/README.md`.

Title: $ARGUMENTS

Steps:

1. If the human has not yet picked an option and said why, stop and ask them first: list at least two real options with their trade-offs. The log records the human's reasoning, not yours.
2. Read `.worklog/README.md`. Find the highest `### Dn.` heading under `## Decisions` (ignore the one inside the `<!-- DECISION TEMPLATE` comment). The new id is that number plus one, or `D1` if there are none.
3. Copy the block inside the `<!-- DECISION TEMPLATE ... -->` comment. Replace `DN` with the new id and `Title of the decision` with the title above (ask for one if it is empty).
4. Fill in the fields: **When** (the hackathon day), **Area**, **Context**, **Options considered** (at least two), **Choice**, **Why** (the human's own reasoning, plus the trade-off). Under **Agent's role** write only what really happened, including where the human steered or overruled you. Set **Commits** to `filled in as I go` and **Looking back** to `_to fill in at the end_`.
5. Insert the entry after the last decision, just before `## Anything else`. Keep each field to one or two lines, and keep the whole file under 200 lines (check with `wc -l`).
6. Do not commit. Finish by telling the human:

   > Commit this entry with (or before) the first code that carries it out, and end every commit for it with the trailer line:
   > `Decision: Dn`

   with `Dn` replaced by the new id. One commit can carry several trailer lines, one per decision.

Never put names, emails, local paths or other personal details in the entry.
