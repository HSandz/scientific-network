# WORK-2026-11-27-007 — Chat-first redesign, Phase 5: Explore mode

| Field | Value |
| --- | --- |
| Status | complete (v4 suites on `7689` not run) |
| Recorded | 2026-11-27 +07:00 (Asia/Bangkok) |
| Work performed | 2026-11-27 |
| Contributor | Agent (Claude Code, Claude Sonnet 5.5) |
| Related task | WORK-2026-11-27-006 |
| Git state | Branch `main`, base `48949bf`; unrelated uncommitted files left untouched |

## Objective

User said "continue phase 5": one-row Explore toolbar, filter panel over the canvas, segmented
Enriched | v4 control, a connected labelled default view and one floating status line. Includes the
empty-state canvas overview on `/` deferred from Phase 4. Follows mock-up decisions 2 and 5,
accepted with the earlier "continue".

## Changes and findings

- **Overview endpoint** `GET /api/graph/overview` (additive, read-only, 404 without the enriched
  graph). Decision 2 cut-offs, display only: top 12 methods by papers; up to 2 tasks and 1 dataset
  each with at least 2 shared papers; method pairs with at least 3; largest connected part. Phones
  ask for 6 methods and 1 task. Links are counts of papers that mention both, not graph predicates;
  the legend, Scope note and inspector say so, and no evidence record is requested for them.
- Live result: 37 nodes, 46 links (phones 16/18). The mock-up had 38 nodes: ties at 2 shared papers
  are now broken by ID (reinforcement learning's dataset; attention mechanism's second task, where
  the live choice is a node already shown).
- It is the default enriched slice (`subject_overview`). The former default stays as "Papers with
  methods, tasks and datasets". Switching to v4 shows the core ecosystem and switching back restores
  the overview. Explore waits for health before requesting it, so a v4-only server gets no 404.
- **Core v4 ecosystem** names only its 25 highest-degree nodes at fit view (23–25 placed at
  1024–1920, 7 on a phone). The first version let quiet edge nodes take hubs' places (12 of 25 were
  hubs). General zoom label budgets are unchanged.
- **Toolbar:** view menu (4 projections and slices), Enriched | v4 radio group with node and link
  totals, Layout, Filters, Paths, Compare, Graph | Table, `…` (caveats, save, share, exports). Below
  1280 Paths and Compare move to `…`; below 640 Layout and Graph | Table do too. A Details button
  appears with a selection.
- **Filters** slide over the canvas, start closed, and hold the former "links shown" select.
  The overview hides the node limit. Widening the window no longer reopens the panel.
- **One status line** replaces the floating rows. Walks no longer show the underlying view's totals
  or scope note. Zoom stays as a small corner stack (the mock-up put it in `…`). The phone's
  floating layout/link toolbar is gone.
- Empty Ask canvas (wide screens, enriched only) draws the overview; a node fills the question chip.
- Search picker Enter handlers (`UnifiedSearchModal`, `EntityPicker`) now ignore input-method
  composition. `NavigatorSearchModal` and `SearchCommandModal` are not imported anywhere.
- Canvas labels now use the page font (they named a font the app no longer loads).
- Correction to WORK-2026-11-27-006: its inspector "card" style never took effect, because the
  panel's utility classes loaded later; the panel stayed flush and 400 px wide. Fixed here.

## Checks (enriched Bolt 7690, own API 8001, Vite 5175)

- `npm run build` passed; contracts 17/17; `uv run pytest -q` 796 passed, 1 skipped.
- `backend/tests`: 69 passed, 9 skipped (live 7689 not running); includes 3 new overview tests, one
  of which recounts a link directly in the database.
- Playwright, final runs: `explore-mode` (new) 7/7, walk-canvas 7/7, Navigator 9/9, api-guards 5/5,
  conversation 16/16. Navigator and guards run separately (API rate limit). Conversation ran before
  the last two Explore-canvas edits.
- Failures fixed on the way: walk named 35/37 in Explore (two-line status line covered two nodes);
  one guard watched only `/api/views/` for the default view's request (now also the overview, plus a
  switch-state assertion).
- Test edits for moved controls: helpers `pickProjection`, `openFilters`, `openExploreTab`; Navigator
  returns to enriched with the Enriched button.
- Screenshots at 1920, 1440, 1024, 390 (`reports/runs/WORK-2026-11-27-007/screens/`, ignored):
  overview all named, no label overlaps, no horizontal scroll; Table and Network release checked.
- **Not run:** v4 suites (`7689`; running it with `sn-llm` exceeds the memory rule, and the user's
  containers were not stopped). Their edits only passed `playwright test --list`. Visual baselines
  will differ. Safari, a real phone and a screen reader were not tried.

## Limitations and next step

- The inspector card covers the right part of the graph while open; the camera does not shift.
- On phones the toolbar hides the v4 totals; they are in the Scope note.
- No database writes; no analysis number, threshold, answer format or cached answer changed.
- Next: run the v4 suites on `7689`, then Phase 6. The user's API on 8000 must be restarted to serve
  the new endpoint.
