# WORK-2026-11-27-003 — Chat-first redesign, Phase 2: tokens, shell and routing

| Field | Value |
| --- | --- |
| Status | completed (Phase 2); v4 browser suites not run |
| Recorded | 2026-11-27 +07:00 (Asia/Bangkok) |
| Work performed | 2026-11-27 |
| Contributor | Agent (Claude Code, Claude Sonnet 5.5) |
| Related task | WORK-2026-11-27-002 |
| Git state | Branch `main`, base `a655aee`; unrelated uncommitted report CSVs, `docs/README.md` and untracked `docs/prompts/` files left untouched |

## Objective

The user said "continue phase 2". Read as approval of the Phase 1 mock-ups with the proposed
defaults (graphite accent included). Deliver the visual-system tokens, header, routing,
redirects, document titles and phone bar.

## Changes and findings

- **Tokens.** `styles/tokens.css` is the single palette, type scale and radius scale, taken from the
  mock-ups; older variable names are aliases of it. Serif removed (dependency uninstalled). The
  "RTN Figures" digit patch is kept to avoid Atkinson's slashed zero. Canvas colours (`ENTITY_HEX`)
  now follow the theme and mirror the tokens; Venue no longer uses the Organization colour. The warm
  and cool pair is no longer used for actions.
- **Routes.** `/` is Ask and `/explore`, `/explore/table` are the graph. Redirects: `/ask` → `/`;
  `/ask/:id` → `/?thread=:id`; `/table` → `/explore/table`; `/?tab=graph|table` → `/explore[/table]`;
  `/?tab=ask` → `/`; `/?tab=analytics` → `/network/release`; `/` with graph query parameters
  (including shared `?view=` links) → `/explore` with the query kept; `/explore?tab=…` → that page.
- **Shell.** Header: Ask, Explore, Trends, Topics, Organizations, Communities, Network. The menu holds
  About and the v4 release analysis; Paths, Compare and Caveats stay on the Explore toolbar. Phone bar:
  Ask, Explore, Trends, Topics, More. `/` focuses the question box; Ctrl/⌘+K stays search.
- **Interim, until Phase 3.** `/` still renders the earlier Ask page. Elsewhere a 48px "Ask" strip on
  the right opens the existing drawer (hidden on phones). The mock-up puts it on the left in Explore.
- **Toolbar.** At 1440 it already overflowed by about 150px behind a hidden scrollbar (measured with
  the strip's 48px subtracted). It now wraps, so it takes two rows below about 1920px until Phase 5.
- **Bug found by the new test.** `/` could focus the hidden box of a page being replaced during a lazy
  page change; the box is now chosen by the current route.

## Verification (this session)

| Check | Result |
| --- | --- |
| `uv run pytest -q` | 796 passed, 1 skipped (no Python file changed) |
| `npm run build` | passed |
| Contracts, token and route tests (`playwright.contracts.config.ts`) | 17 passed |
| Navigator + API-guard Playwright (Bolt 7690, live local model, API 8001) | final run 14 passed |
| Toolbar at 320, 390, 768, 1024, 1280, 1440, 1920 | no control outside the toolbar |
| Screens: `reports/runs/WORK-2026-11-27-003/screens/` (ignored) | seven routes at 390 and 1440, three at four more sizes; light and dark (320 light only); script found no horizontal overflow, alerts or page errors; a subset was inspected by eye |
| v4 Playwright suites and v4 backend integration (Bolt 7689) | **not run**; `neo4j-five-year` was not running and memory was tight |

Earlier runs in this session: one had two failures (the `/` bug above; HTTP 429 from the API's
180-requests-per-minute limit after added full page loads, so the redirect table moved to a browserless
test). A later run had one failure: the unknown-topic page stayed on "Loading…" for 12 s. The API
answered that request in about 4 ms when timed afterwards; the test then passed 4/4 alone and in the
final full run. The cause is not established.

## Limitations and next step

- The v4 suites open old URLs, which should redirect; this is untested. Their screenshot baselines are
  expected to differ (palette, header, toolbar) and are due for deliberate regeneration in Phase 8.
- Seen in screenshots and left for later phases: the composer placeholder is clipped on phones
  (Phase 3); Explore still shows an unlabelled grid of fragments (Phase 5).
- Screens at 2560×1440 were not taken; the full acceptance set belongs to the final phase.
- **Next:** Phase 3, the conversation component. The Phase 1 decisions about the canvas and Explore
  (2–6) can still be changed before Phases 4 and 5.
