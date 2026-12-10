# WORK-2026-12-10-002 — Ask multi-hop: replan a broken chain

| Field | Value |
| --- | --- |
| Status | completed |
| Recorded | 2026-12-10 17:29 +07:00 (Asia/Bangkok) |
| Work performed | 2026-12-10 |
| Contributor | Claude Opus 5.5 (Claude Code) |
| Related task | R29 (WORK-2026-12-06-003), open item 1 |
| Git state | `feature/multihop-reasoning` from `f69bc3f`; `d0943ed` and `4020593` (locked questions), `e4ddd34` (change) |

## Objective

Make Ask answer questions that need a chain of steps, with a small check of at most five GPU minutes.

## Changes and findings

- **Tried** (`src/scientific_network/rag/agent.py`, prompt `ask-agent-v3`): (A) one replan when a step found several
  entities, no later step used them and a later step of another tool went back to the same start; (B) a worked two-hop
  example in the planner prompt. Not adopted: the branch is not merged and nothing is deployed.
- **Check:** [v1](../../data/manifests/multihop-check-v1/cases.jsonl) (12 questions and the Tsinghua demo question) and
  [v2](../../data/manifests/multihop-check-v2/cases.jsonl) (60), AI-written, references counted from the raw graph and
  locked before any model run. Both are now spent for tuning.
- **Result, Qwen3.5-4B Q4_K_M, `main` -> branch:** multi-hop 20/53 -> 21/53 (6 better, 5 worse), controls 18/19 -> 18/19,
  demo 3/3 -> 0/3. Temperature 0, so the three demo runs are close to one sample. No improvement.
- **By shape:** top-partner-subject 4/8 -> 8/8, leader-partner 5/5 -> 2/5; "which partner has most papers using X" and
  "which partners raised their share" 0/8 in both versions.
- **The replan fired 8 times; 2 of those answers were right.** It missed most failures, because they have other causes:
  in 13 of 32 wrong answers on the branch the text itself says data is missing, in 8 the subject became a filter on the partner
  lookup, in 6 "collaborator" was read as people or methods.
- The word "collaborator" in eight v2 questions can also mean a person, so that shape is partly a question-wording problem.
- The released public graph (`data-v1`) differs from the local copy in redacted evidence text only; nodes, edges and
  affiliations are equal.

## Verification

| Command/check | Outcome and exit code | Evidence/artifact |
| --- | --- | --- |
| `uv run pytest -q` | 1,021 passed, 5 failed; the same 5 (`test_azure_deployment`, `test_release_package`) fail on `main` | - |
| v2 references against the correct tool chain | 60/60 agree | scratch script, not kept |
| `modal run apps/research-explorer/scripts/ask_multihop_modal.py` (L4, 16 parallel) | 4B: 75/75 answered per version in 172 s and 192 s | `reports/runs/WORK-2026-12-10-002/` (ignored) |
| Same, Qwen3.5-9B | stopped on the user's request; no result saved | - |
| Colab T4 | setup only, llama.cpp did not find the GPU libraries; stopped | - |
| Neo4j, live site, browser tests | not run | - |

## Decisions

The first version was not adopted. The later version (see Continuation) met a fresh test; merging is the user's decision.

## Open issues and limitations

Small AI-written check on one model. Speed under 16 parallel questions says nothing about what a user waits.

## Next step

User decides on merging `feature/multihop-reasoning` into `main`. Next idea: say in an empty partner lookup that its subject
filter means papers written together. It needs a new question set.

## Continuation, 18:35 +07:00

All attempts, code and per-question results: [multi-hop experiments](../../reports/final-exam/multihop-experiments-v1/README.md).

- **Kept:** answer from the finishing call (`41779b8`), paper total of the given set (`19cb3ed`), missing-data mark read
  anywhere (`10c1ea0`), step origin shown to the writer (`e83dc88`). Every plan-first version was dropped.
- **Final test, Qwen3.5-4B, 40 locked questions run once (v5), `main` -> `39f4ac9`:** multi-hop 4/30 -> 12/30 (8 better,
  0 worse), controls 9/10 -> 8/10. References 40/40 agree with the correct tool chain.
- `uv run pytest -q`: 1,029 passed, 5 failed, 3 skipped; the same 5 need `flock` or a Linux font. Modal L4: no container left.
- Not run: 9B, Neo4j, live site, browser tests. Nothing pushed or deployed.

## Corrections

- The scores above this section use the first scoring rule, which accepted answers that said the data was missing. Strictly
  the first run is 17/53 -> 15/53.
- The message of `8070836` ("never used, 0 of 113") is wrong: the mark was written mid-text and the code missed it.

## Addendum, 19:05 +07:00: model reasoning on

Evaluation option only (`258c35a`, `73245dc`); Ask is unchanged. Qwen3.5-4B, 193 seen questions, reasoning off -> on:
multi-hop 62/131 -> 95/131 (46 better, 13 worse), controls 45/49 -> 49/49, 12 multi-hop questions unfinished. Median time
31 s -> 90 to 154 s under 16 parallel. Details and limits: attempt 11 in the experiments README.
Two Modal runs; no container left. The GPU cost of all runs in this entry is about 2 to 3 USD (estimate from machine seconds).
Next: the user decides whether to confirm on a new question set. Ask the user before any further GPU run.

## Addendum, later on 10 December: one benchmark, thinking option

- The user chose the existing Plan-on-Graph sets over the `multihop-check` sets: `multihop-benchmark-v1`, 42 dev (`qa-benchmark-v2`)
  and 41 test (`qa-benchmark-v3`), both regenerated identically from the graph. Main metric: mean score (set F1 or exact).
- Ask has an optional "Think before answering", off by default (`ed9f08f`, `8eced8e`, `d9d3238`). Python tests pass apart from the 5
  known failures. The front-end type check and browser tests were **not run** (packages not installed). Hosted 9B not tried.
- Dev, 4B, off -> on: all 0.736 -> 0.869 (40 questions), multi-hop 0.635 -> 0.830 (25); both intervals include zero; two
  questions unfinished. Details: `reports/final-exam/multihop-benchmark-v1/README.md`. Test set not run.
- Test, run once (41 questions, two of them finished in a second run): all 0.749 -> 0.754, multi-hop 0.604 -> 0.684, one hop
  1.000 -> 0.876, three hops 0.700 -> 0.400. No overall gain, so thinking stays off by default.
- Modal cost of this whole entry: 2.67 USD billed so far on 10 December. No container left.
- Next: type check and browser test of the new setting; the user decides on merging.
- The user then asked for one combined set: `multihop-combined-v1`, 275 questions, one right/wrong rule, stored answers only:
  165 -> 206 right (multi-hop 93 -> 130 of 196). Reported with its two parts, because the gain comes mostly from the chain part.
- The first push was refused by GitHub (the commit email is private). With the user's approval the author and committer email of
  this branch's unpushed commits became the GitHub noreply address. Contents, dates and messages are unchanged; commit IDs changed, and the
  IDs in the documents were updated in the commit after that. No other branch was touched and nothing was force-pushed.
- **State at the end:** thinking is an option, off by default; not merged or deployed; set `multihop-benchmark-v1` carries the
  conclusion and `multihop-combined-v1` the joint table. Open: front-end type check and browser test of the setting, hosted 9B, merge.
