# Work log

Record the decisions that shaped your solution, and why you made them. Pick real choices you had to weigh, not every small step. Judges and reviewers read this alongside your code, demo and agent files.

Keep it short: a few lines per field is enough. Don't put your name or other personal details in this file.

**Linking decisions to git:** every commit that carries out a decision ends with a trailer line `Decision: Dn` (one per decision); `git log --grep="Decision: D4" --oneline` lists them.

## About your build

| | |
|---|---|
| Stack you built in | Python 3.12+ |
| Interface (API, CLI, UI, other) | UI: server-rendered pages (FastAPI, Jinja2, HTMX), see D10 |
| Coding agent(s) and model(s) | Claude Code with Claude Opus 5.5 (`claude-opus-5-5`) |
| LLM used in the agent feature | Anthropic API (Claude), with a deterministic fallback when the call fails |
| Extensions built, if any | None yet |

## Decisions

Entries are added with the `/decision` slash command (`.claude/skills/decision/SKILL.md` holds the entry template).

### D1. Build in Python, not PHP
- **Context:** my home stacks are JavaScript and PHP. Python and PHP are both in my Close tier, so I had to pick one.
- **Options considered:** PHP (home stack, near-zero learning cost); Python (close tier, new to me).
- **Choice:** Python 3.12+ (developed on 3.13), managed with uv.
- **Why:** PHP would not take me beyond my stack. Python's typed ecosystem (Pydantic, FastAPI, mypy) maps well to how I already write typed PHP and TypeScript, and the Anthropic SDK is first class in Python. Trade-off: I lose fluency and learn idioms as I go, tracked in `docs/python-notes.md`.
- **Agent's role:** I chose the stack. The agent scaffolded the uv package and removed the personal author metadata `uv init` adds by default. · **When:** day 1 · **Area:** architecture · **Commits:** `f759a05` · **Looking back:** _to fill in at the end_
### D2. Tooling: uv, ruff, strict mypy, pytest and git hooks
- **Context:** judges score how idiomatic the Python is and I am new to Python, so the tools have to catch what I would miss. The coding agent also needs fast, automatic feedback.
- **Options considered:** pip + venv with black, flake8 and isort as separate tools; the same uv + ruff setup with mypy at its default level; uv with ruff (lint + format) and mypy `--strict`.
- **Choice:** uv for env and lockfile, ruff for lint and format, mypy `--strict`, pytest, and one `make check` that runs all three. A versioned pre-commit hook runs it and scans staged changes for secrets; a commit-msg hook warns (never blocks) when the `Decision: Dn` trailer is missing.
- **Why:** strict typing is the closest match to how I write TypeScript, and uv and ruff are fast enough to run on every edit and commit. One `make check` gives me, the agent and the git hook the same definition of "green". The trailer hook only warns: not every commit carries out a decision, and since amending is banned a block would only cost a retry. Trade-off: strict mypy needs extra annotations and sometimes fights library typing.
- **Agent's role:** I chose the toolchain and the warn-only trailer hook. The agent wrote the config and the Makefile, and kept pytest-asyncio and the pydantic mypy plugin out until code needs them. · **When:** day 1 · **Area:** tooling · **Commits:** `eb96424`, `af411ea` · **Looking back:** _to fill in at the end_
### D3. Agent setup: one AGENTS.md, Claude Code hooks and a /decision skill
- **Context:** the coding agent writes most of the code, so its rules and feedback loop decide the quality. Judges also review the agent files.
- **Options considered:** everything in CLAUDE.md with no hooks or skills; a shared AGENTS.md with formatting left to the pre-commit hook; AGENTS.md plus a PostToolUse ruff hook and a `/decision` skill.
- **Choice:** AGENTS.md is the single rules file (CLAUDE.md only imports it), a PostToolUse hook runs ruff on every edited `.py` file, and `/decision` drafts the next log entry but never commits.
- **Why:** AGENTS.md plus hooks and `/decision` is the best choice for our setup. We can use this setup to plan and then make the right decisions. One rules file is good enough. The skill drafts only, so each entry lands in the same commit as the code that carries it out. Trade-off: a little more config to maintain.
- **Agent's role:** the agent proposed the options and wrote the files. I picked the setup and kept the skill draft-only. · **When:** day 1 · **Area:** agent setup · **Commits:** `15e85cc`, `69d8847`, `5f7eaf4` · **Looking back:** _to fill in at the end_
### D4. Domain as pure functions over frozen Pydantic models
- **Context:** the skill graph, profile, gap analysis, path and progress logic must be easy to test and must not depend on the interface, storage or LLM chosen later.
- **Options considered:** frozen Pydantic models with pure functions; standard-library dataclasses with Pydantic only at the edges; SQLModel tables as the domain objects, with logic in methods. For experience: one overall years figure; years per skill; both.
- **Choice:** frozen Pydantic models and pure functions in `domain/`, with no web, database or LLM imports. `skills.json` is validated once into a read-only `SkillGraph`. The profile has one overall `years_experience` that slightly shortens hour estimates.
- **Why:** values that can't change are safer, and the logic is testable without a database. The level already shows depth, so one experience number is enough. Trade-off: copying instead of mutating, and Pydantic is heavier than dataclasses.
- **Agent's role:** the agent laid out the options and wrote the code. It first drafted this entry with a reason I had not given; that write was blocked, and it asked me for my own reason, which is the one above. · **When:** day 1 · **Area:** architecture · **Commits:** `66911a5`, `8d4c5db` · **Looking back:** _to fill in at the end_
### D5. Goals are free text plus a kind, read by a deterministic matcher
- **Context:** the brief says a goal is a role, a project or a new stack. The pitch is "paste a goal, see the bridge", and that must work with no API key.
- **Options considered:** free text plus a kind, read by a deterministic name matcher with fictional presets as the fallback (LLM extraction layered on top later); curated presets only; LLM extraction only.
- **Choice:** a goal is free text plus a kind (role, project, stack). The matcher finds skill names and a few aliases ("Go", "Postgres") as whole words, longer names first. The target level depends on the kind. If nothing matches, the kind's default fictional preset stands in. Each kind has two presets that double as demo examples.
- **Why:** "paste a goal" is the pitch, and it must work with no API key. The matcher is the safety net for when the LLM fails. Trade-off: name matching misses skills described in other words, and common words like "design" can match; the user can remove them in gap analysis.
- **Agent's role:** I asked for generic goals with a kind instead of job posts only, and for presets as the fallback. The agent chose the target level per kind and the alias list, dropped aliases that clash with ordinary words ("Next", "Spring"), and added a test that every preset's own text finds its listed skills. · **When:** day 1 · **Area:** data · **Commits:** `02d6a46`, `6b3a6ee` · **Looking back:** _to fill in at the end_
### D6. Transfer comes from graph siblings plus curated cross-stack pairs
- **Context:** the gap analysis should show what transfers from skills the user already has. `skills.json` only links skills to a parent, so it cannot say that Laravel helps with FastAPI.
- **Options considered:** graph siblings plus a small curated file of cross-stack pairs; graph siblings only; let the LLM decide at runtime.
- **Choice:** a known skill transfers if it shares a parent with the gap (MySQL to PostgreSQL) or appears with it in `data/transfer_pairs.json` (PHP to Python, Laravel to FastAPI). It counts from Beginner level up, and a curated pair beats a sibling.
- **Why:** PHP→Python and Laravel→FastAPI is the whole point of "beyond your stack", and the graph alone wouldn't know that. Trade-off: the pairs are hand-picked and incomplete, and some siblings are weak hints (Pandas under Python says little about FastAPI).
- **Agent's role:** the agent proposed the options, wrote the pairs from the skill names in the graph, and made unknown names fail at load time so a typo cannot slip in silently. · **When:** day 1 · **Area:** data · **Commits:** `c33d0fd`, `6b3a6ee` · **Looking back:** _to fill in at the end_
### D7. Path order: prerequisites first, then shortest step; hours cut by transfer and experience
- **Context:** the gaps need an order someone can actually learn in, and estimates that make the "bridge" visible.
- **Options considered:** topological order with the shortest unlocked step first; the same order with ties broken by goal priority; a flat number of hours per skill.
- **Choice:** `graphlib.TopologicalSorter` puts graph parents before children; among steps unlocked together the shortest goes first. Hours come from a per-level table, x0.6 when a skill transfers, x0.85 from 5 years and x0.75 from 10 years of experience, never below 1. Each step keeps its base hours so the UI can show hours saved.
- **Why:** quick wins keep a learner motivated, and transfer and experience should visibly shorten the path in the demo. Trade-off: the numbers are rough heuristics, not measured learning times, and shortest-first can push the step the goal cares most about later.
- **Agent's role:** the agent proposed the options and the multipliers, and added a test that a PHP/Laravel developer gets a shorter path to FastAPI than a newcomer. Strict mypy caught an int-to-float reassignment in the estimate, which the agent fixed. · **When:** day 1 · **Area:** architecture · **Commits:** `8486d26` · **Looking back:** _to fill in at the end_
### D8. Replanning keeps finished work and reports what changed
- **Context:** capability 4 asks what happens when the path changes: after editing gaps, changing the goal or updating the profile.
- **Options considered:** keep done steps and return a readable diff; keep done steps with no diff; reset progress on every change.
- **Choice:** done steps stay. A finished skill comes back only if the new target is higher, as one open step starting from the level reached. `replan` returns a `PathChange`: added, removed, retargeted, kept done, hours left before and after, and the next step before and after.
- **Why:** losing progress when the goal changes would annoy me, and seeing what changed is literally what capability 4 asks for. Trade-off: more code and more cases to test than a reset.
- **Agent's role:** the agent wrote replan from the draft's design. Its own new test found that a reopened skill appeared twice (a done and an open copy), so marking it would toggle both; it changed replan to keep one step per skill and added a test for that. · **When:** day 1 · **Area:** architecture · **Commits:** `71fa5f3`, `9770aa0` · **Looking back:** _to fill in at the end_
### D9. SQLite through SQLModel, several profiles, no login
- **Context:** profiles, goals, gap edits and progress must survive restarts, and the demo should compare a JS/PHP developer with a newcomer.
- **Options considered:** SQLite through SQLModel with real tables; SQLite with one JSON document per profile; in memory only.
- **Choice:** SQLite via SQLModel, URL from `SKIPWISE_DATABASE_URL`. Tables for profiles, profile skills, gap edits and plan steps (each step stored as a JSON snapshot). Several named profiles, no login. A repository module converts rows to domain models, so rows never leave it. Tests use in-memory SQLite.
- **Why:** I accepted the agent's recommendation and had no different view. Its reasoning: zero setup from a fresh clone, real tables with transactions, and SQLModel rows are Pydantic models. Trade-off: SQLite has a single writer, which is fine for a demo.
- **Agent's role:** the agent recommended this option and wrote the tables, the repository and the round-trip tests. I agreed. · **When:** day 1 · **Area:** data · **Commits:** `7273559`, `2684320` · **Looking back:** _to fill in at the end_
### D10. FastAPI with server-rendered Jinja2 pages and HTMX from a CDN
- **Context:** the demo must show capabilities 1 to 4 on screen, with no JavaScript build step and all logic in Python, where idiom is scored.
- **Options considered:** FastAPI with Jinja2 pages and HTMX for partial updates; the same pages with plain forms and full reloads; a CLI.
- **Choice:** FastAPI app factory, Jinja2 templates, hand-written CSS, and HTMX 2 pinned from a CDN with an integrity hash. Every POST answers with a 303 redirect, so the app works without JavaScript; HTMX follows it and swaps only the workspace. Forms are Pydantic models read with FastAPI's `Form()`. At first a standard-library parser stood in, because `Form()` needs python-multipart, which was not on the approved list; I approved it on day 3 and the parser was removed.
- **Why:** I accepted the agent's recommendation and had no different view. Its reasoning: a UI demos far better than a terminal, HTMX gives in-place updates without Node tooling, and Pydantic validates every form. Trade-off: less polished interactivity than a single-page app.
- **Agent's role:** the agent recommended this option and built the pages. It chose the redirect-and-swap pattern, worked around python-multipart until I approved it, and pinned HTMX with a hash it computed from the published file. · **When:** day 1 · **Area:** interface · **Commits:** `0c770fb`, `583f85b` · **Looking back:** _to fill in at the end_
### D11. Ticking a step updates the profile, then replans
- **Context:** marking a step done could leave the profile saying the skill is still missing, so the profile and the path would drift apart.
- **Options considered:** ticking raises the skill in the profile to the step's target (unticking restores it); progress tracked separately, with the profile changed only by hand.
- **Choice:** ticking raises the skill to the step's target and stores the level it had before; unticking restores that level. Every tick replans, so a newly learned skill can shorten other steps (finishing Django gives Pandas a sibling head start), shown as "re-estimated" in the change panel.
- **Why:** I accepted the agent's recommendation and had no different view. Its reasoning: the profile stays true, and a later replan treats the skill as met. Trade-off: one tick touches the profile, the steps and the change log.
- **Agent's role:** the agent raised this choice while building the service layer, recommended it, and extended `PathChange` with `re_estimated` so the effect is visible. I agreed. · **When:** day 1 · **Area:** architecture · **Commits:** `2684320`, `0c770fb` · **Looking back:** _to fill in at the end_
### D12. One dashboard; each action swaps only the sections it changes
- **Context:** after testing, the first UI felt like a student form app: separate forms, whole-workspace swaps, no live feedback.
- **Options considered:** one partial template per section, with HTMX swapping only what changed (out of band); keep swapping the whole workspace on every action.
- **Choice:** a dashboard of partials (headline, skills, goal, comparison, gaps, path, what changed). Every HTMX post answers with the affected sections swapped out of band; plain posts still get a 303 redirect. Live skill search, level pills, gap cards in three groups, a path timeline, and errors as toasts. One accent colour, system fonts, small settle animations.
- **Why:** I accepted the agent's recommendation and had no different view. Its reasoning: smaller swaps feel instant and nothing jumps, and the redirects keep the app usable without JavaScript. Trade-off: more templates, and each action re-renders several sections on the server.
- **Agent's role:** the agent built the dashboard and tested it in my browser. That test found three misleading "what changed" messages (first path, covered skills, ticks), which it fixed with tests. The goal form is only re-sent when the goal changes, so unsaved typing is never lost. · **When:** day 3 · **Area:** interface · **Commits:** `16fafda` · **Looking back:** _to fill in at the end_
### D13. Readiness from hours left; no migrations, a fresh database instead
- **Context:** the result should feel smart: one headline number, hours saved by the bridge, and a date. Hours per week is a new profile column, and SQLModel does not migrate existing tables.
- **Options considered:** readiness = 1 - hours left / hours a beginner would need; readiness = share of required skills met. For the schema: add missing columns at startup; delete the old database once.
- **Choice:** readiness from hours, so known levels, transfer, experience and finished steps all move it. Savings are split into transfer and experience. Ready-by = today + hours left / hours per week (default 6). No migrations: startup refuses an outdated database with a message to delete it.
- **Why:** for readiness I accepted the agent's recommendation and had no different view; its reasoning was that a skill count ignores partial levels and transfer. For the database I chose a fresh one, because we can create a fresh one this way. Trade-off: local data is lost on a schema change.
- **Agent's role:** the agent recommended the readiness formula and added the startup check, so an old database fails with a clear message instead of an SQL error. · **When:** day 3 · **Area:** architecture, data · **Commits:** `7f56320`, `379c41e`, `16fafda` · **Looking back:** _to fill in at the end_
### D14. Compare the current goal with the closest fictional presets
- **Context:** a list of gaps for one goal does not show where the profile stands overall. Seeing which goals are closest makes the result feel smart.
- **Options considered:** rank the current goal against the presets by readiness, with a switch button, and store nothing; let each profile save up to three goals of its own.
- **Choice:** the current goal plus the three most-ready presets, ranked by readiness, each with a switch button. It is computed on every view and stored nowhere. With no goal yet, the presets alone act as suggestions.
- **Why:** I accepted the agent's recommendation and had no different view. Its reasoning: no new table or editing UI, and the presets already exist. Trade-off: you compare only against the shipped examples, not your own saved goals.
- **Agent's role:** the agent recommended it and wrote the ranking. It made sure a preset in use is not listed twice. · **When:** day 3 · **Area:** architecture · **Commits:** `379c41e`, `16fafda` · **Looking back:** _to fill in at the end_
### D15. A build kit per step, and the whole plan as a Markdown export
- **Context:** capability 5 asks for an LLM that coaches each step. A coach that only talks doesn't match how developers learn a new stack today.
- **Options considered:** a kit per step on request, stored, plus a plan export; kits for the whole path in one call whenever it changes; kits on screen only, no export.
- **Choice:** a "Build kit" button on each step: a small project, what carries over and what doesn't, a ready-to-paste prompt for a coding agent, and a review checklist, written from the profile and its transfer. Kits are stored per step until the step changes. "Export plan" downloads every open step's kit as Markdown, with no LLM call.
- **Why:** developers now learn a new stack by building with an AI coding agent, so the path should prepare them for that, not just list topics. They should leave with a personal plan they can start in their coding agent right away, and it must still work when the LLM is down. Trade-off: stored kits go stale when the profile changes, so a retargeted step needs a new kit.
- **Agent's role:** I set the direction; the agent proposed per-step kits plus export, and I accepted. It made a failed rewrite keep the stored AI kit, and made the export use stored kits or templates only, so a download never waits on the network. · **When:** day 3 · **Area:** agent setup · **Commits:** `8c263f0`, `81e1d8a` · **Looking back:** _to fill in at the end_
### D16. Fallback kits come from curated templates per skill category
- **Context:** when the LLM fails, the user still needs a kit worth starting with.
- **Options considered:** templates per skill category with hand-written ones for key skills; one generic template for every skill.
- **Choice:** `data/kit_templates.json`: a shared prompt and checklist, nine category templates, hand-written FastAPI and Python, filled from the profile (anchor skill, transfer, years, hours). The file is validated against the skill graph at startup.
- **Why:** I accepted the agent's recommendation and had no different view. Its reasoning: a fallback that names your own stack ("you know Laravel, compare routing and the ORM") is still personal, while a generic one reads like filler. Trade-off: about twenty templates to write and keep in step with the graph.
- **Agent's role:** the agent wrote the templates and a test that builds a template kit for all 100 skills. That test found a crash in the fallback path (an empty name list), fixed in `join_names`. · **When:** day 3 · **Area:** agent setup · **Commits:** `8c263f0` · **Looking back:** _to fill in at the end_
### D17. Claude Opus 5.5 through one validating boundary, with a failure simulator
- **Context:** the judges score how well the agent feature handles LLM failure.
- **Options considered:** Claude Opus 5.5, Sonnet 5.5 or Haiku 5.5; all through the official `anthropic` SDK.
- **Choice:** Opus 5.5 at low effort, configurable. Every call goes through `llm.ask`: JSON schema output, a 20 s timeout, 1 retry, `stop_reason` checked before parsing, Pydantic validation, unknown skills dropped and reported. Each failure kind (no key, disabled, timeout, API error, refusal, invalid output) falls back with its reason, shown in a badge. A top-bar simulator makes the next calls fail in each of those ways.
- **Why:** I accepted the agent's recommendation and had no different view. Its reasoning: the best writing for prompts and checklists, with low effort keeping answers fast, and the deterministic fallbacks cover refusals, so the server-side fallback models aren't needed. Trade-off: the most expensive of the three per call.
- **Agent's role:** the agent built and tested it without a key: the real SDK client runs against a mocked HTTP transport for each failure shape, and the simulator feeds bad output and refusals through the same validation the real client uses. · **When:** day 3 · **Area:** agent setup · **Commits:** `8c263f0`, `81e1d8a` · **Looking back:** _to fill in at the end_
### D18. Infrastructure from the code review: CI, logging, staged-tree hook, hardening
- **Context:** a separate review pass found no CI, no logging, a pre-commit hook that checked the working tree instead of the staged one, SQLite without WAL, and POST routes any other web page could submit to.
- **Options considered:** each item could be done now or left for after the agent feature; also Docker and a coverage gate (left out: coverage needs a new dependency, Docker isn't needed to judge or run the app).
- **Choice:** all four: GitHub Actions running `uv sync --locked` and `make check`; logging plus a catch-all error handler; a hook that stashes unstaged and untracked changes during the check; SQLite WAL and busy_timeout, an Origin check on POSTs, and config paths that don't depend on the working directory.
- **Why:** I accepted the agent's recommendation and had no different view. Its reasoning: each is small, CI proves the "make check is green" claim to judges, and the hook bug had already blocked a commit with an unrelated untracked file. Trade-off: the Origin check refuses POSTs from tools that send a foreign Origin.
- **Agent's role:** the agent ran the review through a separate reviewer, confirmed each finding with a failing test or a reproduction before changing code, and proposed this batch. · **When:** day 3 · **Area:** tooling · **Commits:** `6dd4a91`, `3a20ac7` · **Looking back:** _to fill in at the end_
### D19. A guided workspace and a design system for the dashboard
- **Context:** the dashboard was two columns of seven stacked cards: hard to scan, no clear order, and plain styling. A UI/UX audit (run by a separate agent) listed the problems element by element.
- **Options considered:** a guided workspace (sticky readiness bar, a section nav in journey order, one content column); HTMX tabs per section; restyling the existing two columns.
- **Choice:** a guided workspace: a sticky summary bar, a section nav (Profile, Goal, Analysis, Path, Compare) with live counts, sections in that order, and a token-based design system with light and dark themes, all in CSS with no build step.
- **Why:** I accepted the agent's recommendation and had no different view. Its reasoning: it reads in the order a user thinks (who am I, what do I want, what is missing, what do I do next), it keeps the path and the analysis visible together after an edit, and it works without JavaScript. Trade-off: a long page, so the nav and the sticky bar carry the navigation.
- **Agent's role:** the agent ran the audit through a separate reviewer, proposed the options and rebuilt the templates and CSS, checking them in the browser. · **When:** day 4 · **Area:** interface · **Commits:** `5b4544f` · **Looking back:** _to fill in at the end_
### D20. A panel of three AI analysts, checked by a rule-based reviewer
- **Context:** one LLM call (or one matcher) decided the whole reading of a goal, and the user saw a list of skills without knowing what was understood about them or why.
- **Options considered:** three specialist agents in parallel plus a rule-based reviewer; the same with an LLM reviewer as a fourth, sequential call; one larger LLM call for everything.
- **Choice:** a requirements analyst (must-haves, nice-to-haves, seniority, quotes from the goal), a transfer analyst (which known skills really carry over, and how) and a path strategist (where to start, milestones, risks). The requirements analyst goes first, since the gaps and path are built from its reading; the other two then run in parallel in a thread pool on that path. Each has a deterministic fallback with its reason. A rule-based reviewer then checks their claims (quotes must appear in the goal, transfer claims against the curated pairs, order against prerequisites) and shows agreements, disagreements and a confidence score.
- **Why:** I accepted the agent's recommendation and had no different view. Its reasoning: different methods looking at the same input catch each other's mistakes, the reviewer makes hallucinated quotes and invented transfers visible instead of trusted, and three parallel calls cost about the wait of one. Trade-off: three LLM calls per goal instead of one.
- **Agent's role:** a separate agent audited the analysis logic and found the bugs fixed in `b696fc2`. The agent built the panel with tests for every fallback and check, and changed "all three in parallel" to two rounds so the transfer analyst and strategist judge the real path; it told me so. · **When:** day 4 · **Area:** agent setup · **Commits:** `1b1e46f`, `5b4544f`, `1565700`, `660f6b4` · **Looking back:** _to fill in at the end_
### D21. Inline hx-on one-liners are allowed for copying and selecting
- **Context:** the rule says HTMX is the only JavaScript, but copying a build-kit prompt is the main thing a user does with it, and that needs a one-line clipboard call.
- **Options considered:** allow inline `hx-on` attributes for copy and select only; stay strictly HTMX-only with a download link and manual selection.
- **Choice:** inline `hx-on` one-liners for copy-to-clipboard and select-on-focus. No JavaScript files, no build step; everything still works without JavaScript.
- **Why:** I accepted the agent's recommendation and had no different view. Its reasoning: the copy button is the single highest-value interaction in the kit, and an `hx-on` attribute is an HTMX feature, not a second toolchain. Trade-off: a small, explicit exception to the HTMX-only rule.
- **Agent's role:** the agent asked before bending the rule and kept every handler to one line. · **When:** day 4 · **Area:** interface · **Commits:** `5b4544f` · **Looking back:** _to fill in at the end_

### D22. The Claude API key can be set from a Settings page, saved to .env
- **Context:** the key could only be set by editing `.env` and restarting the server. I wanted to configure it from the web app.
- **Options considered:** write it to the gitignored `.env` that settings already read; keep it in server memory only (lost on restart); the OS keychain (needs the `keyring` dependency). The database is ruled out by the no-secrets rule.
- **Choice:** a Settings page writes `ANTHROPIC_API_KEY` (and the model and on/off switch) to `.env` with owner-only permissions and swaps the AI client live, with no restart.
- **Why:** I accepted the agent's recommendation and had no different view. Its reasoning: `.env` is already the one place secrets come from, it survives restarts, it stays out of git and needs no new dependency. Trade-off: the key sits in a plain file on disk, as it already did.
- **Agent's role:** the agent proposed the options, noted that an `ANTHROPIC_API_KEY` set in the shell overrides `.env`, and shows that on the page. · **When:** day 5 · **Area:** interface, agent setup · **Commits:** 3ef9826 · **Looking back:** _to fill in at the end_
### D23. The key is masked, verified before saving, and changed only locally
- **Context:** an API key on a web page can leak through the page, the logs, or a form posted by another site.
- **Options considered:** masked, verified and local-only; the same plus a settings passcode from `.env`.
- **Choice:** Settings sit behind a gear, not the first view. The key is never sent back to the browser (only the last 4 characters), never logged, and checked against the API (a free models call) before it replaces the old one. Changes are accepted only from this machine (loopback) and from the app's own pages (the same-origin check).
- **Why:** I accepted the agent's recommendation and had no different view. Its reasoning: the app runs on 127.0.0.1 with no login, so loopback plus same-origin blocks the realistic attacks, and verification means a typo never breaks a working setup. Trade-off: anyone at this machine can replace the key (but never read it).
- **Agent's role:** the agent proposed both options and wrote tests that the key never appears in any response. · **When:** day 5 · **Area:** interface, agent setup · **Commits:** 3ef9826, b7f19b8 · **Looking back:** _to fill in at the end_

### D24. A bigger knowledge base in an extension file, not in skills.json
- **Context:** the 100 skills in `skills.json` (the organisers' simplified taxonomy) miss whole platforms: Shopify, Swift, Salesforce, Unity, Rust. **Options considered:** an extension file merged at load; editing `skills.json` directly.
- **Choice:** `data/skills_extended.json`: several hundred skills, each with aliases, a kind, true prerequisites, related skills, a size and a short history, merged with `skills.json` and validated at startup.
- **Why:** I accepted the agent's recommendation and had no different view. Its reasoning: the organisers' file stays recognisable and judges can see exactly what was added. Trade-off: two files to keep consistent, checked by the loader.
- **Agent's role:** a team of 8 research agents (one per area) built the data from web-checked sources and a verifier agent checked it for duplicates, invented entries and wrong prerequisites before the merge. · **When:** day 5 · **Area:** data · **Commits:** c9f81e0 · **Looking back:** _to fill in at the end_
### D25. With no AI: role profiles, fuzzy matching and a copyable prompt
- **Context:** without an API key the rules only understood goals that named skills, so "Shopify developer" gave nothing. **Options considered:** role profiles plus a copyable prompt; role profiles only; a bigger alias list only.
- **Choice:** about 60 curated role profiles (core, common and bonus skills, job-post signals, how the role evolved); the rules score a goal against them and match skills and aliases; when the AI is off, the app offers a ready-made prompt to paste into any AI.
- **Why:** I accepted the agent's recommendation and had no different view. Its reasoning: a role is how people describe where they want to go, and the prompt means nobody is stuck without an answer. Trade-off: profiles are curated data that will age.
- **Agent's role:** the agent proposed the options; the research team wrote the profiles. · **When:** day 5 · **Area:** agent setup, data · **Commits:** not built before submission: the role profiles were researched (see D26) but not wired in · **Looking back:** _to fill in at the end_
### D26. The knowledge base is built by a research team and checked by a verifier
- **Context:** hundreds of skills and roles across every engineering area are too much for one pass to get right. **Options considered:** parallel area researchers with web checks plus a verifier; the same without the web.
- **Choice:** 8 researchers in parallel, one per area, checking facts on the web, then one verifier over the combined output; its fixes are applied by code.
- **Why:** I accepted the agent's recommendation and had no different view. Its reasoning: separate areas keep each agent focused, and an independent verifier catches what a researcher would not see in its own work. Trade-off: more tokens.
- **Agent's role:** the agent wrote the workflow and applied the verifier's fixes. · **When:** day 5 · **Area:** agent setup · **Commits:** c9f81e0 · **Looking back:** _to fill in at the end_
### D27. A landing page that answers before it asks
- **Context:** the first page explained the mechanism and asked for a profile name before showing any value. **Options considered:** three concepts from separate designer agents (entrepreneur, UX, onboarding), scored by a judge; the judge's synthesis; its hero only.
- **Choice:** the judge's synthesis: "Where can your stack take you next?", goal first, a live rules-only preview as you type (nothing saved, no AI cost), one-step start, journeys including "beyond your level", a build-kit spotlight and a live fallback demo.
- **Why:** I accepted the agent's recommendation and had no different view. Its reasoning: it was the clearest and most buildable concept, with the best ideas of the other two grafted on. Trade-off: more routes and templates to maintain.
- **Agent's role:** three designer agents and a judge produced and scored the concepts; the agent built the synthesis. · **When:** day 5 · **Area:** interface · **Commits:** b9777dd · **Looking back:** _to fill in at the end_
### D28. Stack playbooks make every prompt specific to its stack
- **Context:** build-kit prompts were the same for every stack, and one taught Redis in PHP for a Python goal. **Options considered:** researched per-stack playbooks; a better generic prompt only.
- **Choice:** a playbook per major language, framework and platform (scaffold commands, layout, run/test/lint tools, idioms, habits to drop from each other stack, rules for the coding agent, review checks), used by the AI kit prompt, the template kits and the no-AI prompt.
- **Why:** I accepted the agent's recommendation and had no different view. Its reasoning: a senior engineer's prompt names the exact tools and traps of the stack. Trade-off: commands change, so each playbook records the versions it was checked against.
- **Agent's role:** a research team wrote the playbooks and a verifier checked commands and versions. · **When:** day 5 · **Area:** agent setup · **Commits:** not built before submission: the playbooks were researched and verified but not wired into the kits · **Looking back:** _to fill in at the end_

### D29. The landing preview becomes a live bridge map
- **Context:** I found the first landing page too basic: not interactive, not easy to read at a glance. **Options considered:** a bridge map (your skills, glowing links for what carries over, the goal, the path as a road); a game-like skill tree; a developer-terminal look.
- **Choice:** the bridge map, with an animated hero, one-click example goals that update in place, and skills you click to say "I know this" or "I don't", all with CSS and HTMX only.
- **Why:** I accepted the agent's recommendation and had no different view. Its reasoning: it draws the product's one idea (what carries over) instead of describing it, and suits job posts as well as projects. Trade-off: more CSS to maintain; motion is turned off for people who ask for reduced motion.
- **Agent's role:** the agent offered the three directions with sketches and built the chosen one. · **When:** day 5 · **Area:** interface · **Commits:** 8cf891a, 5423eb0 · **Looking back:** _to fill in at the end_

## Anything else

- **Category parents become prerequisites.** `parent_id` in `skills.json` is a category, so Kubernetes pulls in DevOps and PostgreSQL pulls in SQL as steps. A data flag for umbrella skills would fix it.
- **Readiness counts transfer and experience savings** (D13), so a profile with no matching skills can read above 0%. Transfer is one flat 40% cut; the transfer analyst's strengths are shown but don't change the hours yet.
- **Live AI:** tests use a mocked HTTP transport; the live path was checked by hand with a real key (all three analysts answered, confidence high).
