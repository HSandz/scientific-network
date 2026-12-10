# WORK-2026-12-10-001 — Phase 3 offline candidate

| Field | Value |
| --- | --- |
| Status | completed |
| Recorded | 2026-12-10 00:15 +07:00 (Asia/Bangkok) |
| Finalized | 2026-12-10T01:02+07:00 (Asia/Bangkok) |
| Contributor | Codex |
| Related task | User-authorized Phase 3 |
| Git state | f69bc3f with pre-existing Phase 1 through 2.1, documentation and slide edits |

## Objective

Reconcile projected metrics and build, validate and analyze separate offline base and enrichment candidates.

## Baseline checkpoint

Phase 2.1 matched 3,180 input hashes, 43 code hashes, 14 output hashes and all 15 replay files. Phase 2 final matched 3,381 input hashes, 42 code hashes, 23 output hashes and all 24 replay files. Phase 1 matched 789 input and six output hashes and all seven replay files. The historical Phase 1 code pin for phase1.py differs from the working file. The documented provenance-v3 run pins the current file and records the same six substantive output hashes. Both inherited manifest hashes and the inherited eligibility and authorship records agreed. The pre-work preservation inventory is under the ignored run directory.

## Materialization checkpoint

The position ledger reproduced the independent corrected counts across all four scenarios. Base candidate and enriched candidate were built and validated in separate ignored versioned directories. The independent reconciliation matched every derived base support set and the full enrichment layer's base linkage. Citation quarantine removed 27 incident edges, preserved 11 official-title topic edges and removed two abstract topic edges. The migration retained two verified title-only extractions and withheld two abstract supports. TCGA fell below the frozen threshold, so its two remaining paper edges were also removed.

During development the base builder failed closed on the manifest's new-researcher action spelling, the sole eligible-source gap for York University, and a sector evidence note without a sector field. York University's existing independent ROR/Wikidata link established the isolated institution's identity. The enrichment builder initially rejected acronym-expanded surfaces, then verified those exact transformations through the frozen E2 text rule.

## Network checkpoint

Fresh release and Explorer comparisons completed at 00:31 +07:00. Their
input hashes match the intended graphs. The first two final-exam wrapper runs
failed before numerical work because YAML dates in the configuration needed
ISO serialization. At 00:38 the third wrapper run was stopped after identifying
that a private RNG bypassed the existing Louvain and rewiring stage seeds.
The corrected wrapper uses the existing shared Python RNG and produces results
under the fresh `final-exam-analysis-v4` path. The candidate replay and tests
are queued behind that process so large stages run sequentially.

## Changes and measured outcome

The [Phase 3 report](../../reports/data-quality-phase3-v1/data-quality-report.md)
binds all candidate paths, exact counts, source decisions and run commands.
The base candidate is `release-phase3-candidate-558997c42d8162bd9d87c503`
and the enriched candidate is `enriched-eb4276f1526b`. Derived records and
their support reconcile in both directions. The corrected position ledger
and materialized factual sets agree. Release, Explorer and final-exam
comparisons used equal frozen projection parameters. The two real-graph
small-world input measures were rebuilt. The full null-model and tail-fit
sweep was omitted for runtime.

## Verification

| Command or check | Outcome |
| --- | --- |
| Four offline modules `phase3`, `phase3_base`, `phase3_enriched`, `phase3_verify` | Exit 0 for both builds. Zero base or enrichment validation errors. Thirteen byte-identical files across the candidate and replay directories. |
| `research-network analyze`, `analysis.explorer_derived`, `quality.phase3_analysis` | Exit 0 for frozen and candidate comparisons. Release replay exact after timestamp, Explorer replay byte-identical, 43 final-exam replay files agree after metadata normalization. |
| `UV_OFFLINE=1 uv run --locked pytest -q -rs tests/test_data_quality_phase3.py` | Exit 0, 10 passed. |
| `UV_OFFLINE=1 uv run --locked pytest -q -rs -k 'not live_neo4j_tools_integration'` | Exit 0, 1,062 passed, one empty-stage skip, one live test deselected, one existing igraph DAG warning. |
| Analysis reference check | Exit 0, no foreign graph IDs. |
| `git diff --check` and pre/post SHA-256 inventory | Verification and the exact file inventory summary are recorded in the Phase 3 report. |

## Decisions and limitations

[D054](../decisions.md#d054--offline-phase-3-materialization-2026-12-10)
governs the candidate action. Semantic quality is `not_measured`.
The database, hosted evaluation and production workflows were outside
the offline operation. No commit or push ran.

## Next step

Independent review of the offline candidate ledgers, validation and analysis.
A release needs a separate authorization.

## Corrections

None.
