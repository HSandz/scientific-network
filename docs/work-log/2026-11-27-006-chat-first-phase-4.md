# WORK-2026-11-27-006 — Chat-first redesign, Phase 4: the live canvas

| Field | Value |
| --- | --- |
| Status | complete |
| Recorded | 2026-11-27 +07:00 (Asia/Bangkok) |
| Work performed | 2026-11-27 |
| Contributor | Agent (Claude Code, Claude Sonnet 5.5) |
| Related task | WORK-2026-11-27-005 |
| Git state | Branch `main`, base `3e869b3`; unrelated uncommitted files left untouched |

## Objective

User said "continue phase 4": the canvas follows the answer live (step-by-step walk, layered layout
on Sigma, labels, real or marked walk edges, citation and node linking, canvas tabs, inspector as an
overlay with "Ask about this"). "Continue" is taken as accepting mock-up defaults 2–6.

## Changes and findings

- Finding: live `subgraph` events are cumulative per step with real relation names; recorded replays
  send every step before the single `subgraph`, so early stages come from step rows (capped at 50
  rows a step). Share-growth and ranking steps provide no links.
- Canvas: new `WalkCanvas` (its own Sigma view; the Explore canvas is tied to the Explore store and
  cannot dash links) with layout in `lib/walkLayout.ts`; replaces `EvidenceGraph.tsx`. SVG links,
  HTML node buttons with names, status line, key, entrance motion only without reduced motion.
  It never writes the Explore store.
- A running step shows at most 30 strongest nodes and says so; the finished walk keeps the evidence
  view's cap of 18 per side (demo: 31 then 37 nodes; the live check: 31 then 19). Below about
  520–560 px of canvas the layers stack and the walk scrolls.
- Links: stored predicates solid, "appear in the same papers" dotted, other Ask links dashed "Ask
  walk". The walk sent to Explore keeps real relations, edge IDs and direction; never `RELATED_TO`.
  Explore dashes non-graph links, names all nodes of walks up to 60, drops the "N of M labelled"
  notice, fits walks clear of the toolbar and no longer waits for the overview query.
- Pointing at or focusing a citation highlights its nodes and paper; a node marks citing sentences.
- Inspector is a card over the canvas from 1024 px, with "Ask about this" (composer chip, sent as
  `resolved_overrides`; the question gains "About <name>:" when it lacks the name, so no cached
  answer). It shows the projection or graph version; the score only with computed metrics; PageRank
  only above zero (the organization projection stores 0.0).
- Frontend only. No backend, database, answer-format or cached-answer change.

## Checks

All against enriched Neo4j (7690), own API on 8001 and Vite on 5175.

- `npm run build` passed; contracts 17/17; `uv run pytest -q` 796 passed, 1 skipped.
- `walk-canvas.spec.ts` (new) 7/7; `conversation.spec.ts` 16/16.
- Navigator 9/9 (includes live model) and API guards 5/5, run as separate files. Run together at the
  end they gave 13/14 twice: 209 requests, 26 rejected 429 (limit 180 per 60 s), failing the
  Organizations test; it passed 3/3 alone. The same pair had passed 14/14 earlier in this task.
- Demo screenshots at 1920, 1440, 1024 and 390 px: 37 nodes, no overlapping names, no horizontal
  overflow; canvas 1,440 px wide at 1920.
- Timing (one run each; varies with machine load). Live non-test question ("Which organizations
  collaborate most with the University of Alberta?", name absent from the benchmark file): first
  `step` event to walk nodes 0.59 s on Chrome's default graphics, 2.4 s with software rendering.
  Recorded demo: the kept replay delays (450 ms plan + 800 ms step) come first; nodes appeared
  1.5–2.8 s after the bytes arrived, and the status line had changed by 0.82 s. So the 1 s criterion
  is met live on default graphics, not met from byte arrival on the recorded replay.
- Not run: v4 suites on 7689 (not started), including the focus-label baselines although Explore's
  label code changed (walk scope only); Safari, a real phone, a screen reader.

## Limitations

- Headless Chrome's default graphics left the top of a tall phone walk without Sigma dots (software
  rendering drew all). Tall walks now also draw SVG dots beneath; no real device was tried.
- The empty-state canvas overview comes with Phase 5; the phone preview strip with Phase 7.

## Next step

Phase 5 (Explore). Check its Enter handlers for input-method composition. Run the v4 suites with
`neo4j-five-year` up before closing the redesign.
