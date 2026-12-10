# WORK-2026-12-09-002 — Deterministic data recovery Phase 2

| Field | Value |
| --- | --- |
| Status | completed |
| Recorded | 2026-12-09 23:00 +07:00 (Asia/Bangkok) |
| Finalized | 2026-12-09 23:19 +07:00 (Asia/Bangkok) |
| Contributor | Codex |
| Related task | User-authorized Phase 2 |
| Git state | f69bc3f with pre-existing Phase 1, documentation, prompt and slide work |

## Objective

Produce separate evidence-bound candidate changes and coverage projections.

## Baseline checkpoint

Verified 789 Phase 1 input pins and byte equality with its accepted replay. Recounted 50,437 frozen and 50,414 candidate authored positions, 48,259 frozen and 48,236 candidate affiliated positions, and the 525 affiliation targets across 147 papers. Inventoried 10,143 protected files before implementation.

## Changes and findings

- A checked all 525 targets against historical guard decisions and raw
  authorships. Publisher metadata supports 29 new affiliation triples at 26
  positions. The other 499 need stronger position-specific institution evidence.
- B confirmed all 1,668 omissions in the original raw OpenAlex data. The newer
  exact-work responses support 473 authorship proposals, with 247 links to
  existing researchers and 226 positions supporting 217 new IDs. Two paper
  ORCIDs remain external-only. The 462 mapped affiliation leads are unverified.
- C evaluated 2,047 frozen organizations and supports 17 sector patches.
  All 202 historical identifier disagreements retain their original crosswalks.
- D reproduced 63 historical type conflicts and 16 cross-type shared QID groups.
  No evidence warranted a role or identifier change.
- The Phase 1 matcher and projection were preserved. Position validation and
  source/configuration/runtime provenance were hardened. Supplementary acquisition
  produced 93 descriptors across publisher HTML, Crossref, DBLP, OpenAlex and ROR.
  DBLP returned HTTP 202 and supplied no usable evidence.

## Verification

| Check | Result |
| --- | --- |
| `uv run --locked python -m scientific_network.quality.phase2 --output data/processed/data-quality-phase2-v1-final` and `PYTHONHASHSEED=17` replay with the `-final-replay` output | Exit 0 on both runs. Recursive diff exited 0 for all 24 files. |
| `uv run --locked python -m scientific_network.quality.phase1 --output data/processed/data-quality-phase1-provenance-v3` | Exit 0. All six non-receipt outputs matched accepted Phase 1 v2 byte for byte. |
| `uv run --locked pytest -q tests/test_data_quality_phase1.py tests/test_data_quality_phase2.py tests/test_release_acquisition.py` | Exit 0, 70 passed. |
| `uv run --locked pytest -q -rs` | Exit 0, 1,046 passed, two skipped, one existing igraph warning. Skips were the empty CLI parameter set and unavailable Neo4j 7690 integration. |
| Independent JSONL and raw-object check | Exit 0, 23 output hashes, 65,507 positions, ten strata, 473 authorship proposals and 29 unique affiliation triples. |
| Pre/post preservation inventory and `git diff --check` | 10,139 protected files matched. Four intentional edits recorded. HEAD stayed at `f69bc3f`. Diff check exited 0. |

An initial diagnostic run exposed the historical `@page2` work-locator suffix,
which the parser now handles. An independent verification script initially
passed a dictionary to its cache key and was corrected before the successful
check. Raw working results and preservation inventory remain under
`reports/runs/WORK-2026-12-09-002/`.

## Decision and next step

[D052](../decisions.md#d052--phase-2-evidence-bound-data-recovery-candidate-2026-12-09)
records the rules. The [aggregate report](../../reports/data-quality-phase2-v1/data-quality-report.md)
lists reproducibility and preservation receipts. The manifest in
`data/processed/data-quality-phase2-v1-final/` can feed a separately authorized
graph builder. The Phase 1 review exclusions remain in force. No graph rebuild,
database mutation, deployment, model evaluation, commit or push ran.
