# WORK-2026-12-06-003 — Ask improvement implementation

| Field | Value |
| --- | --- |
| Status | in_progress |
| Recorded | 2026-12-06 00:39 +07:00 (Asia/Bangkok) |
| Work performed | 2026-12-06 |
| Contributor | Codex |
| Related task | [WORK-2026-12-06-002](2026-12-06-002-ask-improvement-plan.md) |
| Git state | `main` at `dcae706` with pre-existing worktree changes |

## Objective

Implement and measure the approved Ask improvement plan in stage order, beginning with a
regression runner, a frozen blind held-out set and an unchanged-code baseline.

## Changes and findings

- Enriched Neo4j on 7690 and the course model on 8081 are healthy. Both graph databases are read-only for this work.
- The held-out set was authored by an isolated GPT-5.6-Luna context with category names, schema
  and read-only graph lookup. It verified 16 distinct graph IDs across 40 turns in 20 categories.
- All 67 dev turns were recovered from the audit and their entity expectations were resolved in
  read mode against the enriched graph.
- Replayed the unchanged app in-process with the Neo4j repository and
  one llama.cpp slot. The actual live profile has a 16,384-token server context. The only
  container setting changed was the slot count.
- The historical audit was replayed through the new render harness, and before screenshots
  were captured in both themes at desktop and phone sizes.

## Verification

| Command/check | Outcome | Evidence |
| --- | --- | --- |
| `uv run pytest -q tests/test_ask_regression.py` | Exit 0, 4 passed | W0 structural and render checks |
| `.venv/bin/python -m scientific_network.cli validate --input tests/fixtures/synthetic_graph.json` | Exit 0, structural validation passed | Synthetic fixture only |
| `uv run pytest -q` | Exit 0, 881 passed and 1 skipped | `pytest-w0.log` |
| `make test-quick` | Exit 0, five steps passed | `test-quick-w0.log` |
| `make test-browser` | Exit 0, 96 browser tests, 81 backend tests and 2 graph tool tests passed | `test-browser-w0.log` |
| `make test-v4` | Make exit 2. Backend 9 passed. Browser 47 passed and the 3 known screenshot failures recurred | `test-v4-w0.log` |
| `npm run build` (frontend) | Exit 0, a chunk exceeded 500 kB | `npm-build-baseline.log` |
| `ask_regression.py --in-process --slots 1 --suite dev --runs 3` | Exit 0, 201 turns. Scored with the same renderer and assertions as the archive | `baseline-scored/summary.json` |
| `ask_regression.py --api http://127.0.0.1:8010 --slots 1 --suite holdout` | Exit 0, 8/40 structural passes. Aggregate only | `holdout-w0/summary.json` |
| `ask_regression.py --replay … --suite dev` | Reproduced archived 41 answered, 29/51 graphs with same-column edges and 624/1,457 same-column edges | Original audit payloads |

All artifact paths above are relative to `reports/runs/WORK-2026-12-06-003/` unless shown in full.
Source `dcae706`, graph `enriched-cb371912e308`, `rag-v1`, Qwen3.5-4B Q4_K_M
on llama.cpp, one slot and 16,384 tokens of context. The runner stored 125 answered,
37 partial, 12 chat replies, 19 clarifications, 3 unsupported, 3 ambiguous and 2 empty.
Structural assertions passed on **35, 38 and 38 of 67** versus **37 of 67** for the
archived audit. Answered counts were **41, 42 and 42** versus **41**. Row kinds
matched **139/177 (78.5%)**. Exactly **53/67 (79.1%)** repeated the same plan.
There were **1,668/4,089 (40.8%)** same-column edges versus **624/1,457 (42.8%)**.
69 turns had a view associated with a non-answer step under the automated test
and 3 had a chart-measure mismatch. The audit's 4 contradictory views were manually
assessed using a different definition. One-slot median/p95 were **5.12/13.43 s**
and **5,547/13,324 tokens**. Archive latency is **5.5/15.3 s** under the same p95
calculation, compared with the plan's approximate 25 s audit p95.

## Decisions

None. D049 begins at W1.

## Open issues and limitations

The baseline reproduced the audit within the W0 tolerance for structural passes and answered turns. An isolated GPT-5.6-Sol evaluator judged 31/53 correct and
complete in the first new run. A separate fresh GPT-5.6-Sol context using the
same rubric judged 28/53 on the archived inputs. Both are AI-assessed from
questions, answers and returned rows. The original audit's Claude assessment
was 25/53. The first renderer startup failed on Vite-only environment
metadata. The Node bundle now defines that metadata and renders without a dev server.

## Next step

W0 is complete. Begin W1 evidence views and record D049 when implementation starts.

## Corrections

None.
