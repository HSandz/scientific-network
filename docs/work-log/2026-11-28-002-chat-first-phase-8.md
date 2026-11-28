# WORK-2026-11-28-002 — Chat-first redesign, Phase 8: tests and v4 baselines

| Field | Value |
| --- | --- |
| Status | completed |
| Recorded | 2026-11-28 20:25 +07:00 (Asia/Bangkok) |
| Work performed | 2026-11-28 |
| Contributor | Claude Code (Claude Sonnet 5.5) |
| Related task | [WORK-2026-11-28-001](2026-11-28-001-chat-first-phase-7.md) |
| Git state | `main` at `a27f25f`; unrelated edits to `docs/README.md` and report CSVs left alone |

## Objective

Phase 8 of the [redesign brief](../prompts/navigator-chat-first-redesign.md): move the browser
suites to the new navigation keeping each assertion's intent, add the listed tests that are
missing, and regenerate the v4 screenshot baselines with a stated cause for each.

## Changes and findings

- Most listed tests already existed from phases 1–7 (demo node counts, node names, citation
  hover, inspector text, stale-API notice, enriched-server v4 switch counts, phone strip).
- Added: `walk-edges.spec.ts` (every recorded demo, step by step; relations come from the data;
  every node named; `RELATED_TO` only on the row that says so; no browser), walk checks for
  demo-03 and demo-05, a v4-server version-control test, and release-toolbar tests at 320, 390
  and 1440 px. Reintroducing the old `RELATED_TO` fallback failed both walk-edge tests.
- v4 suites now open the current routes (23 `goto` calls); legacy-redirect tests keep old URLs.
- Reviewing the new phone baselines found a lone "More" button on a second toolbar row, a stray
  background stripe (also in the old images) and, after the first fix, a 320 px overflow into
  the toolbar's padding. Fixed in `styles/shell.css`; all visual baselines regenerated after.

- Two things missing from the new images are moved, not removed: **Quality and caveats** is in
  the More menu (Graph | Table too on phones), and the canvas link selector is in the Filters
  panel since Phase 5 (`canvas-edge-filter`, still used by `explorer.spec.ts`).
- No backend, data, recorded-answer or frozen-artifact change. Neither database was written to.
- Web guidance applied to the CSS fix: `form-factor-adaptation` (nothing cut or pushed out down
  to 320 px). The `toolbar` guide covers editor-style control groups; this bar was not rebuilt.

### Regenerated v4 screenshot baselines (17)

Shared causes, all from the redesign (phases 1–7): **S** shell (Ask and Explore in the top bar,
new search box, Ask moved from a button to the side rail, or to the phone tab bar with
Explore) and the new colour tokens; **A** analysis toolbar (title now "Release v4 analysis",
Caveats in the More menu, "v4" text removed). **P** is this phase's phone toolbar fix.

| Baseline | Cause beyond a plain re-render |
| --- | --- |
| `analytics-overview-desktop` | S, A; Graph and Table moved to the right of the toolbar |
| `analytics-overview-mobile` | S, A, P; Graph and Table in the More menu; new phone tabs |
| `analytics-robustness-1440-{light,dark}` (2) | S, A; main bars in count panels now neutral (black or white), not blue |
| `analytics-sectors-1440-{light,dark}` (2) | S, A |
| `analytics-trajectories-1440-{light,dark}` (2) | S, A |
| `analytics-robustness-390-{light,dark}` (2) | S, A, P |
| `analytics-sectors-390-{light,dark}` (2) | S, A, P |
| `analytics-trajectories-390-{light,dark}` (2) | S, A, P |
| `graph-overview` | S; one-row toolbar, sidebar behind Filters, status line and zoom controls moved to the bottom, busiest nodes labelled, new entity colours |
| `graph-close` | As `graph-overview` |
| `hover-neighborhood` | As `graph-overview`; node card moved top-left, neighbour count in the status line, highlighted links now white; size 1168×749 → 1392×754 because the sidebar is closed |

Old images and side-by-side sheets: `reports/runs/WORK-2026-11-28-002/` (local, ignored).
Every old/new pair was looked at before acceptance; the light 1440 and the 390 images were
regenerated again after the CSS fix.

## Verification

| Command/check | Outcome | Evidence |
| --- | --- | --- |
| v4 browser suites on 7689, screenshot comparison on | passed: explorer 7, reproducibility 13, dashboard 11, focus labels 6, analytics layout 10, visual 3 (50/50) | `v4/run.sh`, final code |
| Backend tests on 7689 | 78 passed | final code |
| Enriched browser suites on 7690 (recorded demos; model server up) | passed: phone 10, analysis pages 9, Explore 7, canvas 9, Navigator 9, guards 5, conversation 16 (65/65) | `run-enriched.sh`, final code |
| `npm run build` | passed (existing chunk-size warning) | same run |
| Contract tests | 19 passed | same run |
| `uv run pytest -q` | 796 passed, 1 skipped | same run |
| Backend tests, enriched run | 69 passed, 9 skipped (v4 database stopped; covered by the 7689 run) | same run |
| Walk-edge tests with the old fallback reintroduced | both failed, then code restored | shell run, 2026-11-28 |

## Decisions

None.

## Open issues and limitations

- Dark theme, sectors heatmap: the `10956` label is faint on its light-blue cell. The old
  baseline shows it too; to be measured in the acceptance contrast check.
- Organization and Paper dots are close in colour, most in dark theme. This follows the mock-up
  tokens (`docs/design/chat-first/tokens.css`); names and the legend still tell them apart.
- Three recorded demos draw a walk (01, 03, 05). Path walks have only an invented-data check
  in the new tests; no recorded demo draws one or a fallback subgraph walk.
- Not tried: a real phone, Safari, a screen reader.
- The suite scripts pause 70 s before each browser suite for the 180 requests/60 s API limit;
  not yet made adaptive.

## Next step

Acceptance pass from the brief: screenshot matrix for `/`, `/explore` and the analysis tabs,
the one-second canvas check on a recorded and a live non-test question, data checks, AA
contrast and keyboard-only checks, then the finish report.

## Corrections

- 2026-11-28, found while choosing starter questions: `demo-07-local-gnn` also draws a walk
  (10 nodes in the app, from its subgraph). The statements above that three recorded demos draw
  a walk and none draws a subgraph walk are wrong. `walk-edges.spec.ts` read `subgraph` from
  the cache, but the cache stores `subgraph_nodes` and `subgraph_edges`, so demo-07's walk was
  never built or checked. The test now maps the fields as the API does and requires demo-07;
  contract tests rerun: 19 passed. No recorded demo draws a path walk.
