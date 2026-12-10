# WORK-2026-12-10-002 — Ask multi-hop: replan a broken chain

| Field | Value |
| --- | --- |
| Status | partial |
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

None. The adoption conditions agreed with the user were not met.

## Open issues and limitations

Small AI-written check on one model. Speed under 16 parallel questions says nothing about what a user waits.

## Next step

User decides whether to try one more change: treat an answer that says data is missing as a reason to replan once. It
needs new questions, since v1 and v2 are spent.

## Corrections

None.
