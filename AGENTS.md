# AGENTS.md

Instructions for any coding agent working in this repository. Humans: this is also the shortest tour of the project.

## Project goal

Skipwise takes a developer's profile and a goal, and shows the bridge between them. The goal is free text (a job post, a project idea, or "move to Go") plus a goal kind: role, project or stack. It is an entry for the Proxify "Go beyond your stack" hackathon (brief: `docs/brief.md`).

Five capabilities must work and be demoable in a 3 minute video:

1. **Skill profile**: a user's skills, levels, years of experience and goal.
2. **Gap analysis**: the skills missing for the goal, from `skills.json`, showing what transfers from skills the user already has. The user can add or remove skills.
3. **Learning path**: an ordered path with hour estimates.
4. **Progress check**: mark a step done, show what comes next, and show what changes when the path changes.
5. **Agent feature**: an LLM extracts skills from the goal text and coaches each step ("bridge coach"). The app **still works when the LLM call fails** (timeout, error, bad output, no key) and shows which source produced each result and why.

Judges score: all five shown working, how idiomatic the Python is, and how well the agent feature handles LLM failure.

## Hard rules (never break these)

- **Python only.** No JavaScript build step, no Node tooling. HTMX from a CDN (pinned, with an integrity hash) is the only JavaScript.
- **Never commit secrets.** No keys, tokens or `.env` values in code, logs, tests, fixtures or stored data. Read secrets only through settings (`SecretStr`).
- **No client code, client names or client data** anywhere. Presets and examples are fictional.
- **Never squash, rebase, amend or force-push.** History stays as it is. A mistake gets a new commit.
- **Every decision is logged** in `.worklog/README.md` with an ID (`D1`, `D2`, ...) in the same commit as the first code that carries it out, or earlier.
- **Every commit that carries out a decision ends with a trailer**, one line per decision: `Decision: D5`.
- **Ask the human which option to pick before each decision**, and log their reasoning, not yours.
- **No personal details** (names, emails, local paths, account ids) in the work log or any committed file.
- **Ask before adding a dependency** outside this list: fastapi, uvicorn, pydantic v2, pydantic-settings, sqlmodel, jinja2, anthropic, httpx; dev: pytest, pytest-asyncio, ruff, mypy. Add a listed one only in the commit that first uses it.

## Commands

| Command | What it does |
|---|---|
| `make install` | `uv sync` and point git at `.githooks/` |
| `make run` | dev server on http://127.0.0.1:8000 (no API key needed) |
| `make test` | pytest |
| `make lint` | `ruff format --check` and `ruff check` |
| `make typecheck` | `mypy` (strict) |
| `make check` | lint + typecheck + test |

**Run `make check` before every commit.** The pre-commit hook runs it too, after a secret scan, and blocks on failure.

## Layout

```
src/skipwise/
  domain/   pure functions and frozen Pydantic models: skill graph, profile, goals, gaps, path, progress
  data/     curated JSON shipped with the package (transfer pairs, fictional goal presets)
  db/       SQLModel tables and the repository (rows never leave it)
  services/ use cases: the only place where domain logic meets storage and the LLM (analysis.py runs the panel)
  web/      FastAPI routes, Jinja2 templates and partials, static CSS; HTMX from a CDN
  agent/    LLM boundary (llm.ask), the analysis panel (three analysts, rule fallbacks, reviewer), build kits, failure simulator
tests/      domain tests need no database or network
```

## Python style rules

- **Type hints everywhere**, including tests. `mypy --strict` must pass with no new `type: ignore`.
- **Small pure functions for domain logic.** `domain/` never does I/O beyond loading its own data files, and never imports web, database or LLM libraries.
- **Pydantic at every boundary**: `skills.json`, data files, LLM output, settings, requests. Never pass raw dicts across layers.
- Prefer immutable models (`frozen=True`) and tuples for domain values.
- Raise specific exceptions (`UnknownSkillError`), never bare `Exception`; never swallow errors silently.
- No `print` in shipped code; use `logging`. Never log secrets or prompts containing user data.
- Tests: plain `assert`, fixtures over setup methods, `parametrize` over copy-paste.
- Name things for the domain: `SkillGap`, `LearningPath`, `PathStep`, not `Data`, `Info`, `Manager`.
- When code uses an idiom that differs from JavaScript or PHP, add one line to `docs/python-notes.md` in the same commit.

## LLM failure handling (scored by judges)

Every LLM call goes through `skipwise.agent` and must:

- have a timeout and a bounded retry count;
- validate the output with a Pydantic schema and drop anything not in the skill graph;
- fall back to a deterministic result on any failure (no key, disabled, timeout, API error, invalid output);
- report which source produced the result (`llm` or `fallback`) and why, so the UI can show it.

## Decision log workflow

1. Before a real choice (architecture, data, interface, tooling, agent setup), ask the human which option they pick and why.
2. Run `/decision <title>`: it adds the next `Dn` entry from the template in `.worklog/README.md`. Keep the file under 200 lines.
3. Commit the entry with (or before) the first code that carries it out, ending the message with `Decision: Dn`.
4. Under "Agent's role", write only what really happened.

## Commits

- Small commits, one concern each, imperative subject (`Add gap analysis for free-text goals`).
- Stage explicit paths. Never `git add -A` or `git add .`.
- No `Co-Authored-By` lines.
