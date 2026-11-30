# WORK-2026-11-30-001 — One general agent loop for Ask

| Field | Value |
| --- | --- |
| Status | completed |
| Recorded | 2026-11-30 (Asia/Bangkok, +07:00) |
| Work performed | 2026-11-30 |
| Contributor | Claude Code (Claude Sonnet 5.5) with the repository owner |
| Related task | [WORK-2026-11-29-005](2026-11-29-005-ask-stabilization.md) |
| Git state | from `main` at `bb04a16`; pre-existing line-ending changes, `docs/README.md`, four untracked prompts and WORK-003 left untouched |

## Objective

User task "Simplify and Generalize the Ask / Chatbot Architecture": replace the parse, link,
route, plan-repair, template-answer and view-specific chains with one bounded tool-use loop,
one grounded writer and one result contract, and fix the remaining correctness issues.
No push or deployment authorized.

## Changes and findings

- **Architecture (D047).** New [`rag/agent.py`](../../src/scientific_network/rag/agent.py) (one loop) and
  [`rag/catalog.py`](../../src/scientific_network/rag/catalog.py) (11 tools). One writer in `rag/answer.py`.
  Removed `planner.py`, `executor.py`, `answer_format.py`, the scope and follow-up calls, plan repairs
  and per-question-type answers. The old grounding checker moved to `evaluation/legacy_grounding.py`
  for the frozen benchmark code. No new dependency or agent framework.
- **Correctness items (a)–(l).** Paper-specific affiliation edges are typed and carry their papers; computed
  edges count only their own two ends and name joint restrictions; trends use the requested period; the
  count-growth filter uses counts; zero-denominator shares are undefined; organization-scoped researcher
  shares are consistent; nodes keep their own kind, metric and label; truncation keeps connecting nodes;
  trend and community results carry graph evidence; one verifier serves every language; citations are read
  only when needed. Tests: `tests/test_rag_evidence_contract.py` and `frontend/tests/ask-evidence.spec.ts`.
- **Frontend.** Tables, charts and graphs are built from `columns`, `chart` and node roles. Per-tool and
  per-layout branches are gone. Replayed demos grow step by step from the recorded final graph.
- **Argument repairs** found while recording the demos (listed in D047): copied preview rows meaning the
  whole result, a venue nobody named, a growth split written as `year_min`, and arguments one level off.
  Without the first two the worked example compared 8 of 222 collaborators and searched AAAI only.
  A check now rejects an answer that uses none of the rows it was given.
- **One planning sentence** was added to the prompt (get a related set, then query it). A run with and
  without it gave the same wrong follow-up ("Show me what the second one published in 2024"), so that
  miss is not caused by it.
- **Size (lines).** `rag/` files measured before: 6,820; the same roles after: 5,552 (`tools.py` grew by
  340 for the result contract and fixes), plus 344 benchmark-only lines in `legacy_grounding.py`. Five Ask
  frontend model files: 2,205 to 1,620 (`askModel.ts` 1,929 to 1,364). Components almost unchanged.

## Verification

| Command/check | Outcome and exit code | Evidence/artifact |
| --- | --- | --- |
| Baseline `uv run pytest -q` before changes | 858 passed, 2 skipped | historical, same day |
| `run_tests.py quick browser live` on final code | exit 0; 9/9 steps: pytest 873 passed, 2 skipped; backend 54/36 skipped (quick) and 81/9 skipped (Bolt 7690); CLI, build; contracts 32; browser 96; live 1 | `reports/runs/WORK-2026-11-30-001/final-all.log` |
| First browser run after the frontend change | 85 passed, 11 failed: expectations tied to the old demo and token reserve, plus two real regressions fixed here (replay canvas empty until the last step; Explore walk nodes all at one point) | `browser-1.log` |
| Tier `v4` (Bolt 7689) | not run: v4 pages and graph were not changed | |
| Live questions, local Qwen3.5-4B, LLM cache off | set A (17 turns): 0 errors; set B (18 turns, other wording): 0 errors. Answers read by Claude, not independently judged; no accuracy score | `final2-set-a.json`, `final2-set-b.json` |
| Same 17 turns, before → after | calls 3.00 → 3.06; mean tokens 2,093 → 5,847; median 3.5 → 6.9 s; slowest 6.8 → 30.8 s. Research turns: tokens 2,294 → 6,680; median 3.9 → 8.8 s. Set B: mean 5,185 tokens, max 17,154, slowest 40.1 s | `live-before.json` |
| Demo recording `dev_eval --demos-only --no-llm-cache` | 7 recorded; two final runs gave the same steps and answers | `reports/final-exam/rag-v1/demo-cache-v3.json` |

Set A was last run before the token reserve rose from 16K to 20K, which does not enter a prompt. Graph
`enriched-cb371912e308`, config `configs/rag-v1.yaml`.

## Decisions

[D047](../decisions.md).

## Open issues and limitations

- Prompts and repairs were adjusted against the development questions and the seven demos; they are not
  independent evidence of how well unseen questions work.
- Seen with the 4B model: "show more" asks what to show; "what the second one published" counted instead of
  listing and then misworded the result; "How is Carnegie Mellon University connected to contrastive
  learning?" gives a loosely worded path summary; a broad overview (multi-agent RL) used all 8 calls,
  repeated one, took 40 s and wrote claims the lexical checks cannot verify; the communities demo repeats
  "10 of 12 rows shown" in its prose; a year outside the corpus is answered from the prompt without a query;
  "Why do papers say…" asks for clarification where a text search could have been tried.
- The checks verify numbers, names, citations and row pairing, not the meaning of a sentence.
- The argument repairs can misread an unusual intent; each is stated in the step note.
- Not run on the production Qwen3.5-9B. Expect higher cost per question. Not pushed or deployed.
- An Ollama server that Claude started during early testing was stopped at the user's request; its
  files are only in the session scratchpad.

## Next step

Decide on the combined D046 + D047 release (`ops/azure/navigator-deployment.md`, section 5). Acceptance:
the smoke questions there pass on the production model before the release is kept.

## Corrections

None.
