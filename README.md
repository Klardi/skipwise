# Skipwise

**Paste a goal, see the bridge.** Skipwise takes a developer's skill profile and a goal (a job post, a project idea, or "move to Go") and shows the bridge between them: which skills are missing, which ones you already have that transfer, and an ordered learning path with hour estimates that updates as you make progress.

Built for the Proxify "Go beyond your stack" hackathon ([brief](docs/brief.md)).

**Stack:** Python 3.12+ (developed on 3.13), managed with [uv](https://docs.astral.sh/uv/). Built by a JavaScript/PHP developer working in Python, their Close-tier stack.

## Status

All five capabilities work end to end in the browser, with or without an API key. Decisions and their reasons are in the [work log](.worklog/README.md).

## Run it locally

Requirements: [uv](https://docs.astral.sh/uv/getting-started/installation/) and `make`. uv installs the right Python version on its own.

```sh
git clone https://github.com/Klardi/skipwise.git
cd skipwise
make install   # installs dependencies and enables the git hooks
make run       # http://127.0.0.1:8000, data in ./skipwise.db
make check     # lint, strict type check and tests
```

No API key is needed: without one, every AI step falls back to the rules. To turn the AI on, open **Settings** (the gear, top right) and paste a Claude API key. It is checked with Anthropic before it is saved, stored only in the local `.env` (owner-only file), and never shown again in full. Settings only open on the computer running Skipwise.

### Try it (about 2 minutes)

1. **Landing page:** (or create an empty profile under **Your profiles**) click an example such as "Shopify developer", or paste any goal and the skills you have. The bridge map draws itself as you type: what you have, what carries over (with hours saved), and the road. Click a skill to say you know it, or that you don't.
2. **Create my profile** saves it as a profile and runs the analysis panel: a requirements analyst, then a transfer analyst and a strategist side by side, then a rule-based reviewer with a confidence score.
3. **Gap analysis:** remove or add skills; the path updates.
4. **Learning path:** tick a step, read **What changed**, and open a **build kit**: a prompt for your coding agent, in the stack you are moving to.
5. **AI failure:** the AI status button (top right) simulates a timeout, an API error, a refusal or bad output. Re-run the analysis: every card says it came from the rules, and why.

`make help` lists every target.

## The five capabilities

| Capability | How Skipwise does it |
|---|---|
| Skill profile | Skills with levels, years of experience and pace, and a goal: free text plus a kind (role, project or stack). |
| Gap analysis | Skills the goal needs, from the organisers' `skills.json` plus 541 researched skills (Shopify, SwiftUI, Jetpack Compose, Salesforce, Unity, Rust...) with real prerequisites, related skills and sizes. Shows which skills you know transfer. Skills can be added or removed. |
| Learning path | Prerequisites first, with hour estimates sized per skill and cut by transfer and experience. |
| Progress check | Mark steps done, see the next unlocked step, and see what changes when the path changes. |
| Agent feature | Three AI analysts read the goal, judge transfer and plan the path; a rule-based reviewer checks them. Build kits coach each step. Every AI call has a timeout, bounded retries and schema validation, falls back to rules on any failure, and the UI shows the source and reason. |

## Known limits

- The analysis panel has no overall deadline: each AI call is bounded (timeout and retries), but in the worst case (two slow stages, each retried) the panel can take over a minute.
- Researched role profiles (D25) and per-stack playbooks for build kits (D28) were not wired in before submission.

## Repository tour

- `src/skipwise/`: the application package: `domain/` (pure logic), `db/` (SQLModel storage), `services/` (use cases), `web/` (FastAPI, Jinja2, HTMX), `data/` (fictional presets, aliases, transfer pairs)
- `tests/`: pytest suite
- `skills.json`: the skill graph from the hackathon starter kit
- `.worklog/README.md`: decision log (D1, D2, ...), each decision linked to commits by a `Decision: Dn` trailer
- `AGENTS.md`: rules for coding agents (`CLAUDE.md` imports it); `.claude/` holds the hooks and the `/decision` skill
- `.githooks/`: secret scan and `make check` before every commit
- `docs/python-notes.md`: Python idioms, explained for a JS/PHP developer
