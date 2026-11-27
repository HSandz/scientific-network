# Chat-first Explorer: design reference (for approval)

Static mock-ups for `docs/prompts/navigator-chat-first-redesign.md`, Phase 1. Nothing here
is app code, and nothing is built yet beyond the Phase 0 API guards.

Open `index.html?screen=<name>&theme=<light|dark>` in a browser, from this checkout after
`npm install` (the font loads from the frontend's `node_modules`). At 700px and below the
same page renders the phone layout.

| `screen` | Shows |
| --- | --- |
| `empty` | Ask workspace before a question |
| `running` | Step 1 of the walk on the canvas while step 2 runs |
| `done` | Finished answer, walk settled, citation 2 highlighted |
| `explore` | Explore mode: one toolbar row, inspector card, connected default view |
| `trends` | An analysis tab with the docked conversation |
| `canvas` | Phone only: the canvas sheet opened from the preview strip |

## Data

`data.js` holds real values captured on 2026-11-27 from `enriched-cb371912e308`: cached
demo-01, its walk model from `askModel.ts`, the `/api/pulse` and `/api/subjects` responses,
and read-only counts for the Explore overview. Layouts are mock-up code, not the Sigma
canvas. The thread title, the composer chip with its question, and the helper copy are
invented interface text. Row actions and the highlighted citation are drawn as static states.

The brief asks for "step 2 of 3". The cached demos have at most two steps, so the running
screen shows step 2 of 2 and does not invent a third step.

## System (`tokens.css`)

- **Type:** Atkinson Hyperlegible Next only (already installed); 12 / 13 / 14 / 16 / 20 / 28;
  answers 15px at 1.6; tabular numbers in tables. The serif goes.
- **Surfaces:** page, surface and one subtle step. One card, radii 6 / 10 / 14.
- **Controls:** primary, secondary, ghost, icon.
- **Entity colours:** eight, with Venue now distinct from Organization. Text contrast is at
  least 4.5:1 on all three surfaces in both themes (computed from the hex values).
- **Rising / falling:** the only warm/cool pair. Stable cells are neutral.

## Decisions to confirm

1. **Accent is graphite (ink), not a hue.** The eight entity colours and the warm/cool pair
   already use the distinct hues, so a coloured accent would read as data.
2. **Explore default view is a new aggregation.** Top 12 methods by papers; up to two tasks
   and one dataset each (at least 2 shared papers); method–method links at 3 or more shared
   papers; largest connected component (38 nodes, 46 links here; 6 methods on phones). The
   links mean "papers that mention both". They are not graph predicates, are labelled as
   such, and need one additive read-only endpoint. The 2 / 3 cut-offs are new display
   thresholds. Counts are small (many links rest on 2–5 papers).
3. **While a step runs, a large step is capped at 30 nodes,** strongest first, and the status
   line says "100 collaborators found, 30 strongest shown". When the answer arrives, the
   canvas settles to the same 37-node walk the evidence view draws today.
4. **Dashed "Ask walk" links** join ranked results to the method: an aggregate step has no
   graph edge. Solid links are real predicates from the step rows.
5. **Explore collapses the conversation to a 48px rail,** so the canvas gets the full width.
6. **Phone walk layout is stacked** (question, ranked results, method, other collaborators)
   and scrolls, so each node keeps a label. Phone Explore opens the inspector on tap.

## Not mocked

Topics, Organizations, Communities, Network and the v4 analysis (they follow the Trends
treatment), the filter panel, the settings popover, ambiguity choices, error states, and
widths other than 1440 and 390. Long names are truncated with "…"; the app must show the
full name in a tooltip.
