# UI/UX audit and redesign (D19)

A separate reviewer agent audited every template and the stylesheet element by element (read-only), and a second one audited the analysis logic. This page keeps the findings that drove the redesign, and what was done about each.

## Top findings and fixes

| # | Finding (severity) | Fix |
|---|---|---|
| 1 | Section order didn't match the numbering or the user's journey; on small screens the path landed below everything (high) | Guided workspace: section nav in journey order (Profile, Goal, Analysis, Path, Compare) with live summaries; one content column |
| 2 | Focus ring on fields nearly invisible (high) | `--ring` token at 40% accent; global `:focus-visible` outline |
| 3 | Goal textarea had no label (high) | Visually hidden label, `fieldset`/`legend` for the goal kind |
| 4 | No feedback while the goal is analysed (high) | `hx-indicator` busy panel with a skeleton, `hx-disabled-elt` on submit, spinners on kits and re-runs |
| 5 | Marking a step done was hidden behind a number (high) | Node shows a tick on hover and focus, with a title and an aria-label |
| 6 | Buttons styled inconsistently (high) | One button system: `btn`, `btn-secondary`, `btn-ghost`, `btn-soft`, `btn-sm`, `btn-icon` |
| 7 | Top bar overflowed on mobile; pill misplaced on the home page (high) | Spacer-based top bar, breadcrumbs, text hidden on small screens |
| 8 | Failure simulator was an unlabelled select (high) | Native `popover` with a labelled radio group and one line per failure mode |
| 9 | Toasts never went away; errors not announced (med) | CSS auto-dismiss; `role="alert"` for errors |
| 10 | Presets and Switch overwrote the goal without warning (med) | `hx-confirm` when a goal exists; "Or replace it with an example" |
| 12 | Contrast lost through opacity on locked and earlier steps (med) | Dashed borders and subtle surfaces instead of opacity |
| 13 | Level pills unclear, accessible names were single letters (med) | Full aria-labels, a hint row in search results, a visible legend |
| 14 | "What changed" took space when nothing changed (med) | A banner only when something changed, with signed hour deltas and three colour meanings |
| 15 | Readiness ring couldn't animate, white inner disc broke dark mode (med) | `@property --p` and surface tokens |

Also: light and dark themes from one token set; container queries for the gaps and the analysis; search results as a dropdown overlay; skills sorted by level; empty states with one next action; a copy button on build-kit prompts (D21); the edit form as a popover; a sticky summary bar with the next step.

## Checked in the browser

Desktop dark and light, and a 390 px wide viewport (no horizontal overflow); tabs, popovers, copy, add-to-path, re-run and the goal busy state; no console errors.
