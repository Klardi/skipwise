# Stress-test sheet

What to test, and how: logic, UI and the agent feature. Automated rows run with `make test`
(the seeded random ones on their own with `uv run pytest -m stress`); manual rows take about
ten minutes in a browser on `make run`. A seed in a failing test id reproduces the failure.

## 1. Automated invariants (seeded random, `tests/test_stress.py`)

| # | Scenario | Volume | Invariant checked |
|---|---|---|---|
| A1 | Random profiles, goals and gap edits | 40 seeds × 10 | A skill is never both a gap and met; removed skills stay out; every gap has one step; prerequisites come first; each step ≥ 1 h and never above its base hours; readiness 0-100; ready-by not in the past |
| A2 | Random replans with random ticks | 40 seeds × 15 | No skill twice in the path; finished work is never lost (kept done, or resumed from the level reached); `kept_done` and hours left add up |
| A3 | Random user sessions through the planner | 8 seeds × 200 actions | After every action: the path is valid; every ticked step's skill is at its target in the profile (D11); readiness in range |
| A4 | HTTP barrage: valid and invalid input, with and without HTMX | 300 requests | Never a 5xx |
| A5 | Hostile text in the name and goal (`<script>`, `onerror=`, `{{ 7*7 }}`, long Unicode) | 4 inputs | Escaped everywhere, never evaluated as a template |
| A6 | A 20 000-character goal and a 40-skill profile | 1 | Matcher under 1 s, dashboard under 1.5 s |

## 2. Automated agent failure handling (`tests/test_agent.py`, `tests/test_web.py`)

| # | Failure | How it is produced | Expected |
|---|---|---|---|
| F1 | No API key / disabled | `connect()` without a key, or `SKIPWISE_LLM_ENABLED=false` | Fallback, reason "no API key" or "disabled" |
| F2 | Timeout | Mock transport raises a read timeout; simulator | Fallback, "no answer within N s" |
| F3 | API error 500 / 401 / 429 | Mock transport | Fallback, "answered 500", "key was rejected", "rate limited" |
| F4 | Refusal | `stop_reason: refusal` | Fallback, "declined"; the text is never parsed |
| F5 | Cut off | `stop_reason: max_tokens` | Fallback, "cut off" |
| F6 | Invalid output | Not JSON, wrong fields, too-short prompt | Fallback, names the failing fields |
| F7 | Off-topic kit | A valid kit whose prompt never names the skill | Fallback, "never names <skill>" |
| F8 | Made-up skills | LLM reading with a name not in the graph | Dropped and reported; all made up means fallback to the matcher |
| F9 | Failed rewrite after a good kit | AI kit stored, then a simulated timeout | Template shown with the reason; the AI kit is kept |
| F10 | Every skill without the LLM | Template kit for all 100 skills | Complete kit, names the skill, no `$placeholder` left |
| F11 | Secrets | Every client failure path | The API key never appears in logs |
| F12 | Panel, every failure mode (`tests/test_panel.py`) | All three analysts fail | Each falls back to its rule-based analyst with "AI unavailable (...)"; path, plan and transfer still shown |
| F13 | Made-up quote | The AI quotes words not in the goal | Skill demoted to a bonus; reviewer warns |
| F14 | AI misses a named skill | Goal names AWS, AI leaves it out | Kept as a must-have; reviewer notes it |
| F15 | Unknown names | AI names skills, pairs or steps outside the graph, profile or path | Dropped and listed; never reach the path |
| F16 | Strategist picks a locked first step | Start builds on an open prerequisite | Reviewer disagrees; path order kept |
| F17 | Parallel round | Transfer and strategy calls | Run in worker threads; no DB session crosses a thread |

## 3. Manual UI checks (browser)

Load the demo from the home page, then:

| # | Action | Expected |
|---|---|---|
| U1 | Search "typ", click S on TypeScript | Result list live, no page reload; search clears; readiness and path update |
| U2 | Change a level pill on a skill the goal needs | Headline, gaps, path and "What changed" update together; a covered skill reads "now covered" |
| U3 | Tick the next step, then untick it | "Done", hours left fall, next step moves; untick reads "reopened" and restores the level |
| U4 | Remove a ticked skill from the profile | Its step reopens (A3 found this bug) |
| U5 | Remove a gap, then restore it | Card leaves the group; restore brings it back |
| U6 | Click a preset chip, then Switch in "How close are you?" | Goal form and kind change; first path reads "Your first path: N steps" |
| U7 | Set pace to 0 | Toast "Please check: hours_per_week", nothing else changes |
| U8 | Build kit on a step | Kit swaps in under the step with a badge and reason; prompt can be selected and copied |
| U9 | Top bar simulator: each mode, then Build kit / Try the AI again and Analyse goal | Warning pill and toast; every result falls back and names the failure; Live restores |
| U10 | Export plan | `skipwise-plan.md` downloads: headline numbers, then every open step with project, prompt in a fence, checklist |
| U11 | Turn JavaScript off and repeat U2, U3, U8 | Every form still works through redirects |
| U12 | With `ANTHROPIC_API_KEY` set | Pill says "AI live"; goal reading badge "AI read it"; kits badge "AI · model" |
| U13 | Narrow the window to phone width (390 px) | Nav becomes a scrolling row; no horizontal overflow |
| U14 | Paste a job post with "Nice to have:" bullets and "No PHP needed" | Must-haves, Bonuses and Not needed columns, each with its quote and "✓ in your words" |
| U15 | "+ Add to my path" on a bonus | It joins the gaps and path; the analysis is marked out of date |
| U16 | Tick a step | The analysis is *not* marked out of date |
| U17 | Analysis tabs and the simulator popover | Tabs switch without JS; popover radios switch modes and toast |
| U18 | Copy prompt in a build kit | Button shows "✓ Copied"; clipboard holds the prompt |
| U19 | Dark and light system themes | Both readable; ring, badges and toasts use tokens |

## 4. Infrastructure checks

| # | Check | How |
|---|---|---|
| I1 | Cross-site POST refused | `curl -X POST -H "Origin: https://evil.example" localhost:8000/demo` gives 403 (`tests/test_app.py`) |
| I2 | Health reflects the database | `curl localhost:8000/health` |
| I3 | Unexpected error | Logged with a traceback, shown as a toast without internals (`tests/test_app.py`) |
| I4 | Pre-commit checks the staged tree | An untracked broken test file doesn't block a commit and is restored afterwards |
| I5 | CI | GitHub Actions runs `uv sync --locked` and `make check` on every push |
