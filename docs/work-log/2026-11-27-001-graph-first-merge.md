# WORK-2026-11-27-001 — Graph-first Explorer and Navigator merge

| Field | Value |
| --- | --- |
| Status | completed |
| Recorded | 2026-11-27 16:29 +07:00 (Asia/Bangkok) |
| Work performed | 2026-11-27 |
| Contributor | Agent (Antigravity) |
| Related task | WORK-2026-11-26-003 (`2026-11-26-003-ui-redesign.md`) |
| Git state | Branch `main`; commits `77af28a`, `20613f7`, `72db6e5`, `31976ff`, `f51ddcc`, plus Phase 6 test/doc commit |

## Objective

Merge the Research Trend Navigator into the Graph Explorer as one graph-first workspace (`/` defaults to the enriched graph canvas with a `"Frozen release v4"` switch backed by `?graph=v4|enriched` filtering on the same Neo4j instance), unify the shell and visual system, widen analysis tabs to 1,680 px, embed a persistent Ask drawer with canvas walk highlighting, remove AI-slop copy and dead-end errors, and verify across both Neo4j `7690` (enriched + live LLM `8080`) and Neo4j `7689` (frozen v4).

## Changes and findings

- **Phase 1 (`77af28a`):** Full-width top header (`Graph`, `Trends`, `Topics`, `Organizations`, `Communities`, `Network`, `⌘K` unified search, `Ask`, theme toggle, `About` overflow menu), 5-item phone bottom tab bar + `More` sheet, canonical legacy redirects (`/explore` -> `/`, `/pulse` -> `/trends`, `/groups` -> `/organizations`, `/map` -> `/communities`, `?tab=analytics` -> `/network/release`), per-route `document.title`, and Ask drawer shell.
- **Phase 2 (`20613f7`):** Enriched graph default (`enriched-cb371912e308`) with backend additive `?graph=v4|enriched` parameter across summary, schema, view, neighbor, search, and table routes; excludes `Method`, `Task`, `Dataset`, enrichment predicates, and 265 `layer='enrichment'` parent organizations in `v4` mode (`47,875` vs `50,144` nodes), and locks to `v4` on Bolt `7689`. Added 1-row `ExploreToolbar` + `v4-switch`, AA colors & legend for enriched labels, enriched presets, rich `RightInspector` snapshot with `Open full page` and paper title resolution, and `"Show in graph"` on entity pages.
- **Phase 3 (`72db6e5`):** Fluid 12-column `1680px` centered workspace (`sans` headings across data UI), `Trends` absorbing `Pulse` thermal strip and leaderboards alongside sticky `LineChart`, sortable `Topics` table, 3-pane `Organizations` at `>=1600px`, metric-leading `Network`, 2-column `About`, and restyled `AnalyticsView` (`/network/release` pinned to v4 summary).
- **Phase 4 (`31976ff`):** Live streaming `AskDrawer` (`useAskTurn` + `useConversations` + cached/live modes), `"Show this walk in the graph"` projecting answer subgraphs into `ExplorePage` via `enterWalkView` (`"walk"` scope), and `askModel` / `ask.css` center-node label offset + 6 px halo separating hub labels from radial edges.
- **Phase 5 (`f51ddcc`):** Declarative headings on `AskPage`, standardized `"Methods and caveats"` trigger/title, `"Net gain"` / `"Net drop"` replacing `"Grew, not consistently"` / `"Fell, not consistently"`, `"Core Research Ecosystem"` preset label, structured `ErrorLine` recovery card with contextual back links, and `320px`/`390px` horizontal overflow CSS fixes.
- **Phase 6:** Fixed responsive `<LeftSidebar>` hook-ordering crash when shrinking from `1440px` to `<=1024px`, removed blocking `aria-modal` from `<RightInspector>` mobile wrapper, fixed `navigator_service.get_subject_detail` so unknown non-trend subjects return `404` immediately instead of loading the N4 igraph, updated E2E suites (keeping all `database_verified` / `release-d3c788c3114a` guards), added offline `?graph=v4|enriched` tests, and regenerated 17 affected v4 visual baselines.

## Verification

| Check | Scope / database | Outcome and exit code | Notes / evidence |
| --- | --- | --- | --- |
| `uv run pytest -q` | Repo core suite | Exit 0: 796 passed, 1 skipped | Verified after final Python edits |
| `PYTHONPATH=apps/research-explorer:src uv run pytest apps/research-explorer/backend/tests/test_unit.py apps/research-explorer/backend/tests/test_navigator_api.py -q` | Backend offline unit + Navigator API | Exit 0: 30 passed | Includes `test_graph_mode_parameter_filters_enriched_and_locks_on_v4_only` |
| `npm --prefix apps/research-explorer/frontend run build` | TypeScript + Vite production build | Exit 0 (`4.17s`) | Clean `tsc -b` + bundle |
| `EXPLORER_NEO4J_URI=bolt://127.0.0.1:7690 PLAYWRIGHT_API_PORT=8001 PLAYWRIGHT_UI_PORT=5175 npx playwright test tests/navigator.spec.ts` | Enriched Neo4j `7690` + `sn-llm` `8080` | Exit 0: 8 passed (`52.9s`) | Includes v4 switch, rich inspector, Trends/Topics/404 recovery, Ask drawer walk-in-graph, live LLM Ask (`8.3s`), and `320px`/`390px` zero-overflow across 7 routes |
| Multi-viewport screenshot matrix (`capture_after.mjs`) | Bolt `7690` (`2560`, `1920`, `1440`, `1024`, `390` light+dark, `320` light) | Exit 0: `87` PNGs, `0` overflows, `0` console errors | `reports/runs/WORK-2026-11-27-001/screens/after/` (before in `screens/before/`) |
| `EXPLORER_NEO4J_URI=bolt://127.0.0.1:7689 ... pytest backend/tests/test_integration.py -q` | Frozen v4 `neo4j-five-year` (`7689`) | Exit 0: 9 passed (`7.36s`) | Preserves frozen v4 contracts |
| `EXPLORER_NEO4J_URI=bolt://127.0.0.1:7689 ... npx playwright test tests/focus-labels.spec.ts tests/visual.spec.ts --update-snapshots` | Frozen v4 `neo4j-five-year` (`7689`, API `8002`, UI `5175`) | Exit 0: 9 passed (`53.7s`) | Deliberately regenerated 17 PNG baselines (see below) |
| `EXPLORER_NEO4J_URI=bolt://127.0.0.1:7689 ... npx playwright test tests/contracts.spec.ts tests/explorer.spec.ts tests/dashboard.spec.ts tests/analytics-layout.spec.ts tests/reproducibility.spec.ts tests/focus-labels.spec.ts tests/visual.spec.ts` | Full v4 + contracts verification WITHOUT `--update-snapshots` | Exit 0: 54 passed (`2.9m`) | `database_verified: true` & `release-d3c788c3114a` guards intact |

### Regenerated v4 visual baselines (deliberate, Bolt 7689)

Cause: unified full-width top header (replacing old left app rail), single-row `ExploreToolbar` with `v4-switch`, floating canvas status pill, and restyled sans-serif `AnalyticsView` on `/network/release`. Verified visually after regeneration via PNG inspection and clean pass without `--update-snapshots`:

- `apps/research-explorer/frontend/tests/focus-labels.spec.ts-snapshots/hover-neighborhood-chromium-linux.png`
- `apps/research-explorer/frontend/tests/visual.spec.ts-snapshots/analytics-overview-{desktop,mobile}-chromium-linux.png` (2 files)
- `apps/research-explorer/frontend/tests/visual.spec.ts-snapshots/analytics-{robustness,sectors,trajectories}-{1440,390}-{dark,light}-chromium-linux.png` (12 files)
- `apps/research-explorer/frontend/tests/visual.spec.ts-snapshots/graph-{close,overview}-chromium-linux.png` (2 files)

## Decisions

- Implemented `"Frozen release v4"` as an additive backend `?graph=v4|enriched` label/predicate filter (`coalesce(n.layer, '') <> 'enrichment'`) on the enriched database rather than running a second Neo4j runtime.
- Pinned `/network/release` (`AnalyticsView`) to `explorerApi.getSummary("v4")` so frozen release v4 counts (`47,875` / `225,731`) are displayed accurately even when connected to Bolt `7690`.

## Open issues and limitations

- Existing open policy/deliverable items remain unchanged (`docs/status.md`): organization attribution choice (`AFFILIATED_WITH` vs triples), hosted deployment prep, and M5–M6 deliverables (`data-v1` release, arXiv report, slides).

## Next step

Proceed with M5–M6 deliverables and hosted deployment preparation when ready (no further UI merge changes pending).
