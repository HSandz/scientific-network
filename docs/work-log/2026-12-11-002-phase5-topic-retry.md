# WORK-2026-12-11-002 — Phase 5 topic verification recovery

| Field | Value |
| --- | --- |
| Status | completed |
| Recorded | 2026-12-11T10:20:17+07:00 (Asia/Bangkok) |
| Work performed | 2026-12-11 |
| Contributor | Codex |
| Related task | [Initial launch](2026-12-11-001-phase5-topic-verification.md) |

## Objective

Recover or retry incomplete evaluations from the initial run while preserving accepted reviews and the frozen rubric.

## Findings

- The initial run ended with 279 accepted results. The terminal schema failures comprised 14 Claude Markdown-wrapped JSON outputs, two Claude evidence-offset mismatches and one GPT evidence-offset mismatch.
- GPT's remaining attempt had an initial transport reconnect warning, one completed assistant message and a subsequent turn-completed event. Verified the raw receipts and the strict answer contract, and reconciled the existing result without a new request. Preserved the original receipt under the private operator audit directory.
- Started one new strict, same-model Low-effort request for each of the 17 schema failures using a formatting-only supplement. The operator recorded the supplement and effective prompt hashes for every attempted review. The initial run manifest and accepted results remain bound to their original hashes.

## Verification and outcome

- The first detached retry (PID 3578912) raised the run to 295 accepted reviews and 97 complete triplets. Both remaining Claude responses had exact quotes with incorrect offsets.
- A final offset-only retry (PID 3580269) recovered both. All three providers finished with 99 accepted reviews each and zero active or pending sessions.
- Re-parsed all 297 raw model responses and compared their validated payloads and session IDs with the persisted records. Verified every accepted attempt and result hash, the final aggregate report hashes and the original run manifest hash. Private receipts are under `reports/runs/phase5-topic-assignment-verification-v1/operator-{retry,offset-retry}-2026-12-11/`.
- No code or benchmark inputs changed. The finalized [aggregate report](../../reports/data-quality-phase5-topic-verification-v1/topic-verification-report.md) contains 99 complete triplets.

## Next step

Use the finalized aggregate report and its hash manifest for any interpretation or sharing.
