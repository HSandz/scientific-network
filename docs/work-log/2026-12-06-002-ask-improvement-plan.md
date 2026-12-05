# WORK-2026-12-06-002 — Detailed Ask improvement plan

| Field | Value |
| --- | --- |
| Status | completed |
| Recorded | 2026-12-06 (Asia/Bangkok, +07:00) |
| Work performed | 2026-12-06 |
| Contributor | Claude (Claude Code, Opus 5.5) |
| Related task | [WORK-2026-12-06-001](2026-12-06-001-ask-audit.md) |
| Git state | `main` at `dcae706`; uncommitted; pre-existing user changes untouched |

## Objective

User request: a detailed plan to improve Ask, covering GraphRAG, generation, prompts,
instructions and pipeline. The plan is a proposal. No code was changed.

## Changes and findings

- New [`docs/final-exam/ask-improvement-plan.md`](../final-exam/ask-improvement-plan.md). It sets
  out the target pipeline, nine workstreams (W0–W8) with files and acceptance checks, targets,
  risks, a cut order and a day-by-day schedule to 15 December.
- New GraphRAG facts measured for the plan:
  - `rag-v1` abstract chunks cover 5,893 of 13,617 papers (43%); 2025 has 17.3% of chunks and
    29.7% of papers.
  - Global search maps over the 14 reports nearest the query, not over a whole community level.
    The index has 16 Level-1 research reports.
  - `RAGToolset.vector_search_fn` is never wired, so `find` has no embedding fallback.
  - The frontend has no graph-layout package.

## Verification

| Command/check | Outcome | Evidence |
| --- | --- | --- |
| Chunk coverage query on `data/processed/rag-v1/vectors.sqlite` | 12,000 chunks, 5,893 papers, median 187 characters | console |
| Report count in `reports/final-exam/rag-v1/community-reports.json` | 228 (research L1 16, L0 111; N1 89; N2 12) | console |
| `grep vector_search_fn` | defined in `tools.py`, never passed by a caller | console |
| Tests | not run: documentation only | |

## Decisions

None yet. The plan proposes D049 if the user adopts it.

## Open issues and limitations

- The targets in plan §5 are goals, not measurements.
- Grammar support on OpenRouter for the 9B model is unverified.

## Next step

The user approves or trims the plan; then W0 (regression runner and a frozen held-out set) on 7
December.

## Corrections

### 2026-12-06, same session (user request)

The user asked that the plan neither set nor mention working days, dates or a deadline. The plan
was revised:

- the deadline row in §2 and the day labels on the workstream headings were removed;
- the "if time runs out" wording and the cut-order risk were removed;
- the dated schedule in §9 became an order of work by dependency, with exit checks.

The "day-by-day schedule to 15 December" and "W0 on 7 December" above are superseded.

### 2026-12-06, same session: implementation brief (user request)

The user asked for a prompt for their coding agent to implement and verify the plan. The plan is
now approved for implementation. Added
[`docs/prompts/implement-ask-improvement-plan.md`](../prompts/implement-ask-improvement-plan.md):
it gives the stage order, a ban on phrase routing with allowed alternatives, notes for each stage,
the machine setup (model on 8081, the three known `test-v4` failures), the verification list and
the actions that need the user. The plan's status line now says approved. Still no code changed.
Next step: hand the brief to the coding agent; D049 is written when its W1 starts.
