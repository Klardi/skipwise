# Skipwise

**Paste a goal, see the bridge.** Skipwise takes a developer's skill profile and a goal (a job post, a project idea, or "move to Go") and shows the bridge between them: which skills are missing, which ones you already have that transfer, and an ordered learning path with hour estimates that updates as you make progress.

Built for the Proxify "Go beyond your stack" hackathon ([brief](docs/brief.md)).

**Stack:** Python 3.12+ (developed on 3.13), managed with [uv](https://docs.astral.sh/uv/). Built by a JavaScript/PHP developer working in Python, their Close-tier stack.

## Status

Capabilities 1 to 4 work end to end in the browser, with no API key: profile, goal, gap analysis with add/remove, learning path, and progress with "what changed". The LLM features (capability 5) come next. Decisions and their reasons are in the [work log](.worklog/README.md).

## Run it locally

Requirements: [uv](https://docs.astral.sh/uv/getting-started/installation/) and `make`. uv installs the right Python version on its own.

```sh
git clone https://github.com/Klardi/skipwise.git
cd skipwise
make install   # installs dependencies and enables the git hooks
make run       # http://127.0.0.1:8000, data in ./skipwise.db
make check     # lint, strict type check and tests
```

No API key or `.env` is needed. To change defaults, copy `.env.example` to `.env`.

### Try it

1. Create a profile, for example "JS/PHP developer" with 8 years, and add PHP, Laravel and JavaScript.
2. Under **Goal**, pick a kind and paste a job post, a project idea or "move to Go", or click a fictional example.
3. **Gap analysis** shows what is missing and what bridges from skills you already have. Remove or add skills.
4. **Learning path** orders the steps with hour estimates (crossed-out hours show what transfer and experience saved). Tick a step and read **What changed**.

`make help` lists every target.

## The five capabilities

| Capability | How Skipwise does it |
|---|---|
| Skill profile | Skills with levels, years of experience, and a goal: free text plus a kind (role, project or stack). |
| Gap analysis | Skills the goal needs from `skills.json`, plus their prerequisites, showing which skills you already know transfer. Skills can be added or removed. |
| Learning path | Prerequisites first, with hour estimates that shrink when a skill transfers. |
| Progress check | Mark steps done, see the next unlocked step, and see what changes when the path changes. |
| Agent feature | An LLM extracts skills from the goal text and coaches each step, with a deterministic fallback and a badge showing the source and reason when the call fails. |

## Repository tour

- `src/skipwise/`: the application package: `domain/` (pure logic), `db/` (SQLModel storage), `services/` (use cases), `web/` (FastAPI, Jinja2, HTMX), `data/` (fictional presets, aliases, transfer pairs)
- `tests/`: pytest suite
- `skills.json`: the skill graph from the hackathon starter kit
- `.worklog/README.md`: decision log (D1, D2, ...), each decision linked to commits by a `Decision: Dn` trailer
- `AGENTS.md`: rules for coding agents (`CLAUDE.md` imports it); `.claude/` holds the hooks and the `/decision` skill
- `.githooks/`: secret scan and `make check` before every commit
- `docs/python-notes.md`: Python idioms, explained for a JS/PHP developer
