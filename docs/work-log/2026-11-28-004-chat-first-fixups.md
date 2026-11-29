# WORK-2026-11-28-004 — Chat-first redesign: review fixes and acceptance pass

| Field | Value |
| --- | --- |
| Status | complete (acceptance run; some checks failed) |
| Recorded | 2026-11-28 (Asia/Bangkok, +07:00); finished 2026-11-29 |
| Work performed | 2026-11-28 to 2026-11-29 |
| Contributor | Claude Code (Claude Sonnet 5.5) |
| Related task | [WORK-2026-11-28-002](2026-11-28-002-chat-first-phase-8.md), [WORK-2026-11-28-003](2026-11-28-003-ask-starter-questions.md) |
| Git state | `main`, base `b3b96e5` (WORK-003, committed at the start of this task); unrelated edits to `docs/README.md` and report CSVs left alone; nothing pushed |

## Objective

Fix the seven items from the 28 November review of the chat-first redesign, then run the
acceptance pass in the redesign brief. No redesign, deployment or data change.

## Changes and findings

- `dd76e11` (item 1): path walks are ordered from the question's source to its target; walks
  that form no single route are marked. `d6fe970` (2): the node card uses plain words, omits
  PageRank and betweenness when not computed (a computed betweenness of 0 still shows) and
  names the Communities cluster through `GET /api/communities/of/{node_id}`; both community
  partitions are shown and labelled.
- `ad0519a` (3): a walk name appears only when its dot is in place (stepped replay:
  overlapping names in 44 of 221 frames before, none after). `066b7b8` (4): leaving the Graph
  tab closes the node card.
- `888ed7b` (5): dock and rail stay on the right, the empty docked conversation is
  top-aligned, conversations have one name, "Back to explore" is "Show overview", and "Try
  again" shows only for network, 429 and server errors. `4c93296` (6): the release v4 page
  matches the other analysis tabs; Paths, Compare and Graph/Table moved to its "…" menu.
  `ba9401c` (7): removed four unused components and their CSS.

## Verification

Run 2026-11-29 on `ba9401c` plus the new baselines; evidence under
`reports/runs/WORK-2026-11-28-004/` (ignored).

| Acceptance check | Outcome |
| --- | --- |
| Before/after screenshots, items 1–6 | Done (`before-after/`) |
| Screenshot matrix (113) and scroll sweep | **Fail**: clipped text (below). No page errors, page-level horizontal scroll or overlapping text; canvas 1440 px at 1920 |
| One second, live non-benchmark question (Liverpool collaborators) | Pass: 896, 99, 98 ms |
| One second, recorded demo-01 | **Fail**: 1409, 1334, 1347 ms; the kept replay delays total 1,250 ms |
| v4 version control | Pass: 47,875 / 225,731; Method, Task, Dataset hidden |
| Load under 2 s, production build | Dashboards pass (1.0–1.7 s). **Fail**: `/network/release` and Explore then Table, 1.9–2.5 s |
| Contrast AA, both themes | **Fail** (below) |
| `/` and Esc | Pass: 20 route/width pairs; 14 overlays |
| Citations reach canvas nodes | **Partial**: focus highlights them and they are focusable (17 Tabs from citation 1); Enter opens Papers |
| Focus visible (1,694 stops, 26 states; long pages capped at 90 Tabs) | **Fail** at phone width |
| `uv run pytest -q`; `npm run build`; `tsc`; contracts | 796 passed, 1 skipped; pass (chunk-size warning); pass; 29/29 |
| Backend tests, 7690 / 7689 | 71 passed, 9 skipped / 53 passed, 27 skipped (each skip needs the other database) |
| Navigator Playwright, 7690 | 86/86 |
| v4 Playwright, 7689 | 50/50 after 12 of 17 baselines were regenerated |

Failures, none among items 1–7, so not fixed:

- Clipping: the 320 px "Compare portfolios & supporting papers" button (12 px); a phone
  Network axis label; the 1920 Organizations unit list (23 px sideways scroll); phone
  sideways strips (Topics and Network tables, release section nav, Explore chips). Names cut
  with "…" and a checked full-name tooltip were not counted; bubble tooltips were not checked.
- Contrast: heatmap labels `10956` and `101` (3.02 light, 1.62 dark); dimmed partnership bar
  values (2.1, 2.66); default dark axis titles (3.51); one-topic heatmap from screenshot
  pixels (down to 4.31, 3.91); one dark organization matrix cell (4.31), the only failure in
  10,176 DOM text runs. Sigma labels were not sampled per pixel (their ink token passes).
  Organization and Paper dots pass 3:1 on the canvas but are close to each other (1.3:1,
  CIEDE2000 8).
- Focus: at 390 px the bottom tab bar hides focused rows (6–20 of 90 stops on Trends, Topics,
  Organizations and Network). Also, though Esc passes: after Paths, Compare and Caveats focus
  falls to `body` (the background turns `inert` before the lazy dialog saves its opener;
  `inert` and lazy dialogs predate the redesign); the community panel returns it to `main`.
- Load time: the pages' API calls take about 30 ms or less. In a resource trace, the main
  data request on Topics and `/network/release` started 1.0–1.4 s after navigation, just as
  web font downloads ended; the cause was not isolated. A separate timing run of Explore then
  Table once reached 2.7 s. Alternating runs of the release page before and after this task
  match (about 2.0–2.4 s).
- Baselines: ten release-page images changed by item 6, and `graph-overview` and
  `graph-close` by item 5 (rail moved right). Each old/new pair was viewed; chart bodies and
  numbers match.

## Decisions

No change to `docs/decisions.md`. `OPEN_BY_DEFAULT` is kept: pages whose rows can be asked
about (Trends, Topics, Organizations, Communities) open the conversation on wide screens;
Network has no such rows and its tables need the width. Demo replay delays are kept because
the brief requires them.

## Open issues and limitations

- Live Ask answer (28 Nov, `megvii-live-before.sse`) to "How is Megvii connected to Zhejiang
  University through shared papers?": "Megvii is connected to Zhejiang University through a
  single shared paper [step 1]. The path shows Megvii (I20231570) collaborating with an
  intermediate organization that shares one paper with Zhejiang University (I4401726805)."
  It passed the "Every number is checked" badge. The rows are Peking (I20231570) to Megvii
  (I4401726805), 1 paper, and Peking to Zhejiang (I76130692), 9. The answer gives Peking's ID
  to Megvii and Megvii's to Zhejiang, and calls two steps one shared paper. The generator
  (`rag-answer-v5`), verifier and cached answers were not changed.
- Four prompt files stay untracked, so links to the brief are broken on GitHub until the user
  decides. A first "commit all four" answer was followed by a declined commit command.
- Not tried: a real phone, Safari, a screen reader.
- The backend changed (item 2): an API started before it must be restarted.

## Next step

The user decides on the failed checks (chart colours, phone focus and clipping, load time,
demo one-second rule), dialog focus return, the prompt files and the answer item.

## Corrections

None.
