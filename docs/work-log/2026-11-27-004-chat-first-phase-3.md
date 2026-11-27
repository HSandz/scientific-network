# WORK-2026-11-27-004 — Chat-first redesign, Phase 3: the conversation component

| Field | Value |
| --- | --- |
| Status | completed (Phase 3); v4 browser suites not run |
| Recorded | 2026-11-27 +07:00 (Asia/Bangkok) |
| Work performed | 2026-11-27 |
| Contributor | Agent (Claude Code, Claude Sonnet 5.5) |
| Related task | WORK-2026-11-27-003 |
| Git state | Branch `main`, base `cc8fe17`; unrelated uncommitted report CSVs, `docs/README.md` and untracked `docs/prompts/` files left untouched |

## Objective

User said "continue phase 3": threads, composer, streaming, steps, citations, follow-ups,
ambiguity choices, stop, retry and the settings popover in one component, replacing the drawer and
the old `/ask` page.

## Changes and findings

- `components/ask/Conversation.tsx` (with `Turn`, `Composer`) is the only conversation. `/` is
  `AskWorkspace`: resizable pane (default 480px, 380–720px, pointer and arrow keys, remembered)
  beside the existing evidence panel. Other pages use `AskDock`: a 400px pane folding to a 48px rail,
  right on analysis pages, left on Explore; it overlays the page between 769 and 1199px and is hidden
  on phones. `AskDrawer.tsx` and `AskPage.tsx` are deleted.
- Dock default: open from 1440px on Trends, Topics, Organizations and Communities (the fold choice is
  remembered); folded on Explore, Network, node and About pages.
- `lib/askSession.ts` holds the thread, draft, settings and run; `components/ask/askRun.ts` replaces
  the `useAskTurn` hook. A run now survives page changes. The duplicate turn model in the old page is
  gone (`buildTurnModel` is the one model).
- Behaviour: one send button that becomes Stop; "Try again" reruns a turn in place after a stop,
  request or stream error, early end of stream, interruption, or a step error; partial results of a
  failed turn are stored and survive reload; each ambiguity or subject choice is sent with earlier
  ones; switching threads no longer stops an answer (a new question still stops the running one).
- Dock actions: "Show on canvas" and citation numbers open the answer on `/`. The canvas there is
  still the evidence panel until Phase 4; its "Show this walk in the graph" still loads Explore.
- Starters: six from `/ask/demos`. The seventh recorded question (causal inference by lift) and the
  card linking to Trends are no longer listed; the question still works when typed. Recorded answers,
  the answer format and the check-line wording are unchanged. The toggle label is now "Use recorded
  answers when available".
- Faults fixed, found by reading the replaced code: after Stop a turn stayed "running"; a stream that
  ended without a final event did too; raw stream error text (Python exception strings) was printed.
  Raw text now goes to the console only. The API still puts it in the SSE `error` event
  (`api/navigator_routes.py:231`); backend unchanged.
- The `modern-web-guidance` search was denied by the auto-mode permission check and was not retried.

## Verification (this session)

| Check | Result |
| --- | --- |
| `uv run pytest -q` | 796 passed, 1 skipped (no Python file changed) |
| `npm run build` | passed |
| Contract, token and route tests | 17 passed |
| Navigator + API-guard Playwright (7690, live local model, API 8001) | final run 14 passed |
| New `tests/conversation.spec.ts` (7690; `POST /api/ask` scripted where a state cannot be produced on demand) | final run 12 passed |
| Screens in `reports/runs/WORK-2026-11-27-004/screens/` (ignored) | Ask empty/running/done and dock pages at several of 320–1920px; script found no horizontal overflow, clipped controls or page errors; a subset inspected by eye |
| v4 Playwright suites and v4 backend integration (7689) | **not run** |

Earlier failures this session: dock tests expected a 1440px window while the `chromium` project runs
at 1280×720 (test now sets its size); one test clicked a correctly disabled "New thread" button; a
combined three-suite run hit the API's 180-requests-per-minute limit (suites now run separately).
A phone screenshot showed text behind the pinned question box; fixed.

## Limitations and next step

- The canvas does not yet follow the answer (Phase 4). Phone preview strip and sheet are Phase 7;
  phones still stack evidence under the conversation.
- The open thread is not restored by reloading a page other than `/?thread=…`; it stays in the list.
- **Next:** Phase 4, the live canvas. Mock-up decisions 2–6 can still change; decision 2 needs a new
  read-only endpoint (Phase 5), decisions 3, 4 and 6 apply to Phase 4.
