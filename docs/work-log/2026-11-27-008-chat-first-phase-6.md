# WORK-2026-11-27-008 — Chat-first redesign, Phase 6: analysis tabs and v4 analysis

| Field | Value |
| --- | --- |
| Status | complete |
| Recorded | 2026-11-27 +07:00 (Asia/Bangkok) |
| Work performed | 2026-11-27 to 2026-11-28 |
| Contributor | Agent (Claude Code, Claude Sonnet 5.5) |
| Related task | WORK-2026-11-27-007 |
| Git state | Branch `main`, base `5476cce`; unrelated uncommitted files left untouched |

## Objective

User: "restarted, and you can pause the sn-llm; continue next phase". First run the v4 suites on
`7689` (unrun since Phase 0) with `sn-llm` paused and fix Phase 5 breakage, then Phase 6: restyle
the analysis tabs and v4 analysis, row actions, the docked conversation and the Communities width.

## Changes and findings

- User restarted the API on 8000; health and `/api/graph/overview` answered 200.
- Paused `sn-llm` (permitted) and started the existing `neo4j-five-year` container.

### v4 suites on 7689 (first run since Phase 0; own API 8002, Vite 5176)

First run: reproducibility 13/13 and analytics-layout 7/7 passed. Eight tests failed in the other
four suites:

| Failure | Cause | Action |
| --- | --- | --- |
| focus-labels, citations (timeout) | **Phase 5 regression:** the inspector card covered the legend / Top entities row, so "Sample edge" could not be clicked | CSS: the row ends before the card at ≥1024 px (`canvas-legend-strip`) |
| explorer 1, projection title | First v4 view query on a cold database took longer than 5 s; passed unchanged on rerun | Timeout 20 s on that assertion |
| explorer 4, dark background | Intended (Phase 2 tokens: `--page` `#0E1217`) | Expected colour updated |
| dashboard heterogeneous; focus-labels heterogeneous | Intended (Phase 5: core ecosystem names hubs at overview zoom; screenshot shows 22) | That view: 8 to 25 non-overlapping names, only ordinary ones when unfocused; other views still require none |
| visual (3) and focus-labels `hover-neighborhood.png` | Saved images predate the redesign | Left for Phase 8 |

After the changes: explorer 6/6, dashboard 11/11, reproducibility 13/13 and analytics-layout 7/7
(first run). focus-labels 6/6 and visual 3/3 with `--ignore-snapshots`, so their screenshot
comparisons are **not** passing and no baseline was regenerated. Backend tests on 7689: 78 passed,
none skipped. Reproducibility and analytics-layout were not rerun after the one-line CSS fix.
Afterwards the v4 database was stopped and `sn-llm` started again.

### Phase 6 — analysis tabs and v4 analysis

Screenshots first showed that Phase 2 had already applied type and colour, and Phase 3 the docked
conversation. Changed in this phase:

- **Row actions** (`ui/RowActions.tsx`): one menu per row on the Trends lists and share heat table,
  the Topics table and the Communities detail lists: "Ask about this", "Show on canvas" and, on the
  Trends lists, "Add to chart" / "Remove from chart". A colour mark by the name shows which
  subjects are on the chart. Subject, organization and node profiles have the first two as buttons.
- `ToolbarPopover` now draws in the top layer (`popover="manual"`) and follows scrolling.
- **Communities:** the list of all clusters sits beside the map and the chosen cluster's detail
  replaces it, when the page is at least 860 px wide; below that they stack.
- **Organizations:** three columns depend on page width (1,400 px) instead of window width; the
  compact matrix shows all 12 topic columns at 1920 with the conversation open.
- **Heat table:** the chart sits beside it only when the page is at least 1,100 px wide. Before,
  momentum labels spilled out of the card at 1440 with the conversation open.
- Topics keeps its menu column pinned when the table scrolls sideways (phones).
- Headings that were questions or slogans renamed, including "Topic specialisation", "Research
  clusters" and "Release v4 analysis". Page titles are all 28 px.
- Empty docked conversation: added one line on how to ask from a row. Starter questions kept.

Deviation from the mock-up: rows have a menu only; no buttons appear on hover (the brief allows
either, and the menu does not shift the row and works by touch and keyboard).

### Phase 6 checks on 7690 (own API 8001, Vite 5175)

- New `tests/analysis-pages.spec.ts` 9/9; explore-mode 7/7, walk-canvas 7/7, Navigator 9/9,
  api-guards 5/5, conversation 16/16.
- `npm run build` passed (existing chunk-size warning); contracts 17/17; `uv run pytest -q` 796
  passed, 1 skipped.
- Backend tests: 69 passed, 9 skipped (need 7689). A first run with `EXPLORER_NEO4J_URI` set to
  7690 had one failure, a v4 inventory assertion pointed at the enriched graph.
- Screenshots of Trends, Topics, Organizations, Communities, Network and the v4 analysis at 2560,
  1920, 1440, 1024 and 390, light and dark, plus 320 light, under
  `reports/runs/WORK-2026-11-27-008/screens/` (`final-*`). No page-level horizontal scroll was
  reported at 2560 to 1024 light or at 390 and 320. Only some images were reviewed by eye: the
  1024 and 390 light sheets, 2560 Trends and 1440 dark Communities.
- Known limit: at 390 px the Topics, Network metric and similar wide tables scroll sideways inside
  their card, so a column header can be cut at the card edge.

### v4 suites on 7689 after Phase 6

explorer 5/6 on the first pass: after switching to the organization view, the title still showed
its placeholder at 5 s. The unchanged suite then passed 6/6. A slow first query is **not
confirmed**: on a restarted database that request took 0.77 s (0.19 s repeated), although the OS
cache may not have been cold. Treat it as intermittent with unknown cause. reproducibility 13/13,
dashboard 11/11 and analytics-layout 7/7 passed; focus-labels 6/6 and visual 3/3 passed with
`--ignore-snapshots` only. Backend tests on 7689: 78 passed. `sn-llm` was paused for each v4 run and
started again; the v4 database was stopped afterwards.

## Limitations and next step

- Saved v4 screenshots are out of date and were not regenerated (Phase 8, with causes listed).
- While any view loads, the canvas title reads "Knowledge Graph", whichever view was chosen (seen
  in the failure above; not changed).
- The dark and 2560 px screenshots were captured but mostly not reviewed by eye.
- Not tried: Safari, a real phone, a screen reader.
- Next: Phase 7 (phone). Restarting the 8000 API is not needed for Phase 6 (frontend only).
