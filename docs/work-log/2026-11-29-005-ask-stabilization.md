# WORK-2026-11-29-005 — Ask correctness, evidence graph and stabilization

| Field | Value |
| --- | --- |
| Status | complete locally; committed, not pushed, not deployed |
| Recorded | 2026-11-29 (Asia/Bangkok, +07:00) |
| Work performed | 2026-11-29 |
| Contributor | Claude Code (Claude Sonnet 5.5) with the repository owner |
| Related task | [WORK-2026-11-29-002](2026-11-29-002-chat-history-and-token-limit.md), [WORK-2026-11-29-004](2026-11-29-004-tiered-tests.md) |
| Git state | from `main` at `0494396`; pre-existing line-ending changes, `docs/README.md`, four untracked prompts and WORK-003 left uncommitted |

## Objective

User task "Comprehensive Ask / Chatbot Improvement and Stabilization": correctness (P0),
evidence graphs, charts and tables (P1), UI, performance and safety (P2), an Ask acceptance
suite. No push or deployment was authorized. Rules and scope: [D046](../decisions.md).

## Root causes

Baseline on production (hosted Qwen3.5-9B, cache off), before changes:

| Seen | Cause |
| --- | --- |
| Top organization "840" (per-paper triples give 576) | counted through `AFFILIATED_WITH`→`AUTHORED` |
| "How many AAAI 2023 papers" answered "one"; check passed | `papers(limit=1)`; the count was the list length |
| Counts could miss matches | aggregation over a list capped at 200; Neo4j dropped venue, organization, researcher filters |
| "papers of the top organization" failed | `find("top organization")`; generic words treated as a name |
| Betweenness ranking empty; metric ignored | measure not read; other measures substituted |
| No graph, single-bar chart, follow-ups lost | rankings returned no subgraph or entity names |
| Vietnamese question answered in English | no language handling; synthesis used for plain facts |
| One failed step ended the answer | no per-step status or dependency tracking |

## Changes

- Backend: new `rag/affiliations.py`, `graph_evidence.py`, `answer_format.py`; rewritten tool,
  executor and planner logic; follow-up context; request-size and history validation;
  sanitized errors on `/api/ask`.
- Frontend: evidence graph with roles, graph tools, metric-aware charts, sortable tables with
  CSV, answer-source labels, result-based follow-ups, accurate empty states; on phones the
  scroll area now ends above the tab bar.
- Deployment files moved to index v2; steps in
  [navigator-deployment.md](../../ops/azure/navigator-deployment.md) section 5.
- Found late, by live use, screenshots and checks against the previous API, then fixed and
  covered by tests: restricted single-organization answers claiming "the most"; unsupported
  `$step1.ids[1]`; a dropped paper list; community answers rejected over `N1:87`; translated
  names; "0.0%" for no earlier papers; venue filter in the in-memory backend; zero rows in
  multi-hop; unknown measure shown as empty; venue written with its year refused; "since 2023"
  answered as "in 2023"; "the second one" read as the first, then the third; new pages sending
  three history questions to an API that accepts one.

## Verification

| Command/check | Outcome | Evidence |
| --- | --- | --- |
| Before changes: `uv run pytest -q`; backend tests (7690) | 818 passed, 1 skipped; 82 passed, 9 skipped | this session |
| `uv run pytest -q -p no:cacheprovider`, final | 859 passed, 1 skipped | this session |
| `run_tests.py quick browser live`, final code | all 9 steps pass: pytest 858/2 skipped (one needs a database the tier blocks), backend 55/36 skipped, CLI, build with `tsc -b`, contracts 34; backend 82/9 skipped, RAG tools 2, browser 96; live 1 | `reports/runs/tests/` |
| `run_tests.py v4` after the last CSS change, `--workers 2` | backend 9, browser 50 | same |
| v4 earlier, 4 workers | one `focus-labels` test timed out; suite passed 6/6 with 1 worker | same |
| Lint | none configured; not run | — |
| Reference counts, counted separately from tool code | CAS 576, Zhejiang 570, Tsinghua 485; AAAI 2022 UCAS 51, CAS 50; IJCAI 2022 Zhejiang 37, CAS 30; match | session scripts |
| Organization collaboration from index v2 | matches all 13,031 `COLLABORATED_WITH` support counts | session script |
| Index v1 on the enriched graph | same organization counts; co-author breakdown disclosed (2,006 against 1,014); filtered collaboration unsupported | session script |
| Live, local Qwen3.5-4B, bounded set of questions | rankings, counts, papers, follow-ups, Vietnamese, comparison, multi-hop, path, themes, local, off-topic, unknown topic; limits below | agent-read, not a benchmark |
| Browser screenshots, 1440 and 390 px | 0 console errors, 0 px horizontal overflow | session screenshots |

Test expectations changed on purpose: recorded demo walk 37→32 nodes (v2 lists 10 of 43
qualifiers), the attribution wording, and context entries marked `next`. The demo growth test
now records every canvas state, because step one is visible for under a second.

Performance, one timed browser session (3 uncached counted questions, local 4B): server
`final` at 3.4–6.4 s, mostly three model calls; on screen 0.1–0.9 s later. The screenshot
session showed 8–12 s for other questions; the difference was not explained. Earlier uncached
community synthesis took about 30–40 s. Counted answers use no synthesis call. No comparable
before measurement was made, so no speed-up is claimed.

## Decisions

[D046](../decisions.md). It records the new demo recording, and that `qa-eval-v1` describes
commit `36f0a65`, not this code.

## Open issues and limitations

- Production Qwen3.5-9B has not run the new prompts. Live behaviour was checked only on the
  local 4B, on questions the agent chose and in places fixed against.
- "What about 2025?" after a ranking ranks again within 2025; it does not keep the same leader.
- "Who do they collaborate with?" after a top-1 answer means that one organization.
- "Compare it with the third one" after a paper list was read as papers and was unsupported.
- Vietnamese community summaries can fall back to rows: the older checker splits accented words.
- Local-search prose is checked for names and numbers only. Auto mode answered "main research
  themes" with topic counts. A 2030 question got an off-topic reply instead of an empty result.
- The swapped-organization path error in the old status is avoided by construction (paths are
  written from rows); the original Megvii question was not rerun.
- `evaluation/qa_references.py` and an Explore preset still use researcher-level affiliation.
- `demo-cache-v2.json` predates the last plan and follow-up fixes.
- Not fixed: analysis-page contrast, load-time and replay-timing checks, Enter on a citation,
  focus return on Paths, Compare and Caveats. No real phone, Safari or screen reader.
- Safety: validated and capped inputs, parameterized read-only queries, generic errors. No
  penetration or prompt-injection test; the existing rate limit and token limit are unchanged.
- Pages publishing on push was not verified; the API cannot activate without approval.

## Next step

Owner decides on the coordinated release: push, then follow deployment section 5, including
the bounded production smoke test.

## Corrections

None.
