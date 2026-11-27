# WORK-2026-11-27-008 — Chat-first redesign, Phase 6: analysis tabs and v4 analysis

| Field | Value |
| --- | --- |
| Status | in_progress |
| Recorded | 2026-11-27 +07:00 (Asia/Bangkok) |
| Work performed | 2026-11-27 |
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
