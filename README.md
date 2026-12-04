# Skipwise

**Paste a goal, see the bridge.** Skipwise takes a developer's skill profile and a goal (a job post, a project idea, or "move to Go") and shows the bridge between them: which skills are missing, which ones you already have that transfer, and an ordered learning path with hour estimates that updates as you make progress.

Built for the Proxify "Go beyond your stack" hackathon ([brief](docs/brief.md)).

**Stack:** Python 3.12+ (developed on 3.13), managed with [uv](https://docs.astral.sh/uv/). Built by a JavaScript/PHP developer working in Python, their Close-tier stack.

## Status

Day 1: project setup and the domain logic (skill graph, gap analysis, learning path, progress). The interface, storage and LLM features come next. Decisions and their reasons are in the [work log](.worklog/README.md).

## Run it locally

Requirements: [uv](https://docs.astral.sh/uv/getting-started/installation/) and `make`. uv installs the right Python version on its own.

```sh
git clone https://github.com/Klardi/skipwise.git
cd skipwise
make install   # installs dependencies and enables the git hooks
make check     # lint, strict type check and tests
```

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

- `src/skipwise/`: the application package
- `tests/`: pytest suite
- `skills.json`: the skill graph from the hackathon starter kit
- `.worklog/README.md`: decision log (D1, D2, ...), each decision linked to commits by a `Decision: Dn` trailer
- `AGENTS.md`: rules for coding agents (`CLAUDE.md` imports it); `.claude/` holds the hooks and the `/decision` skill
- `.githooks/`: secret scan and `make check` before every commit
- `docs/python-notes.md`: Python idioms, explained for a JS/PHP developer
