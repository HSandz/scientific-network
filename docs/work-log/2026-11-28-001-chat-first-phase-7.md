# WORK-2026-11-28-001 — Chat-first redesign, Phase 7: phone

| Field | Value |
| --- | --- |
| Status | completed |
| Recorded | 2026-11-28 09:35 +07:00 (Asia/Bangkok); finalized the same day |
| Work performed | 2026-11-28 |
| Contributor | Claude Code (Claude Sonnet 5.5) |
| Related task | [WORK-2026-11-27-008](2026-11-27-008-chat-first-phase-6.md) |
| Git state | `main` at `4f23cf1`; unrelated edits to `docs/README.md` and report CSVs left alone |

## Objective

Phase 7 of the [redesign brief](../prompts/navigator-chat-first-redesign.md): on phones the
conversation fills the screen, a live "Graph · N nodes" strip sits above the composer and
opens the canvas as a full-screen sheet, and every route is checked at 320px.

## Changes and findings

- At start, Docker Desktop was not running. The layout was built and tried against recorded
  demos (which replay without Neo4j); the user then started Docker for the remaining checks.
- Below 769px the Ask page holds only the conversation, which scrolls inside itself with the
  question box on the tab bar. 769–1000px keeps the stacked layout.
- New [`PhoneCanvas.tsx`](../../apps/research-explorer/frontend/src/components/ask/PhoneCanvas.tsx):
  a preview strip ("Graph · 31 nodes", or Chart/Table/Papers when an answer has no graph) built
  from the same walk model as the canvas, and a native modal sheet that is mounted only while
  open. The strip, "See the evidence" and citation taps open it; a citation opens Papers.
- Esc or a back request closes the node card first, then the sheet. The shared inspector now
  claims the Esc it uses and leaves Esc to any dialog opened above it.
- A new test caught that "Ask about this" from the sheet left the question box unfocused (the
  focus ran while the dialog was still open); fixed by focusing after the sheet has closed.
- Narrow-width fixes: the Explore view name takes two lines (its own row below 360px); segmented
  filters and the Network view switch wrap; below 360px the Topics kind sits under the name so
  paper counts stay visible; the Communities colour scale stays on one line.
- A review of the screenshots found the sheet heading cutting the question mid-word after two
  lines; it now shows the whole question. Phone tests were rerun after this change (10/10) and
  the build passed; the other suites ran before it (it styles only the sheet heading).
- Viewport meta gained `interactive-widget=resizes-content` so the Android keyboard resizes the
  page. Safari ignores it; keyboard behaviour was not tried on any device.

## Verification

| Command/check | Outcome and exit code | Evidence/artifact |
| --- | --- | --- |
| `reports/runs/WORK-2026-11-28-001/run-enriched.sh` (API on 7690, graph `enriched-cb371912e308`) | phone 10/10 (new), analysis pages 9/9, Explore 7/7, canvas 7/7, Navigator 9/9, guards 5/5, conversation 16/16 | `run-enriched.out` and per-suite logs |
| `npm run build`; contracts; `uv run pytest -q` | passed (existing chunk-size warning); 17/17; 796 passed, 1 skipped | same |
| Backend tests, enriched run | 69 passed, 9 v4-only skipped | same |
| `v4/run.sh` (API on 7689, `release-d3c788c3114a`) | explorer 6/6, reproducibility 13/13, dashboard 11/11, analytics layout 7/7; focus labels 5/6 and visual 0/3 on screenshot differences; both 6/6 and 3/3 with `--ignore-snapshots` | `v4/` logs |
| Backend tests on 7689 | 78 passed | console |
| Recorded demo at 390px, three runs | strip text changes 453–454 ms after the bytes arrive ("Running step 1 of 2"); first nodes at 1,263–1,266 ms, after the kept 450 + 800 ms replay delays | temporary probe |
| Same, reduced motion (no pacing) | first `step` to strip nodes 15–16 ms | `phone.spec.ts` |
| One live non-test question at 390px ("Which organizations collaborate most with the University of Alberta?", name absent from the tracked `qa-eval` files) | first `step` to strip nodes 18 ms; number check passed | `screens/live-*.png` |
| Every route at 390 and 320px, light | no page-level sideways scroll; screenshots viewed; after the fixes, remaining cut-offs seen are wide tables scrolling inside their card | `screens/route-*`, `screens/fixed-*` |

In earlier enriched runs this session, two Ask tests that need node details failed while Docker
was down; one Topics test timed out on the first load after the database started and passed
unchanged on rerun (cause assumed to be the cold first query, not confirmed); and the backend
inventory test failed because the run script pointed it at 7690 (script corrected).

## Decisions

None recorded in `decisions.md`.

## Open issues and limitations

- Not tried: a real phone, Safari, the on-screen keyboard, a screen reader, phone landscape.
- With the brief's recorded-replay delays, demo nodes appear about 1.27 s after the response
  arrives; the within-one-second rule is met by the strip's text there and by nodes live.
- On phones the Topics and Network metric tables still scroll sideways inside their cards, so a
  column header can be cut at the card edge.
- Five v4 browser tests fail with screenshot comparison on; baselines are Phase 8.

## Next step

Phase 8: finish the test list in the brief, regenerate v4 screenshot baselines with a cause for
each, then the acceptance screenshots and final report.

## Corrections

None.
