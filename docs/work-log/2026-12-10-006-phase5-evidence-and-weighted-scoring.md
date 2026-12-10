# WORK-2026-12-10-006 — Phase 5.2 evaluation evidence and weighted scoring preparation

| Field | Value |
| --- | --- |
| Status | completed |
| Recorded | 2026-12-10 17:05 +07:00 (Asia/Bangkok) |
| Finalized | 2026-12-10 17:27 +07:00 (Asia/Bangkok) |
| Work performed | 2026-12-10 |
| Contributor | Antigravity (Gemini 4 Neon planner + Gemini 4 Hydrogen executor) |
| Related task | [Phase 5.1 preparation review](2026-12-10-005-phase5-preparation-review.md) |
| Git state | main, fe2e710a4fa2f36ca22af2b42bdf3dbaa55dbc52 |

## Objective

Complete Phase 5.2 evaluation-readiness gaps (preparation-only, `evaluation_status=NOT_STARTED`, `real_review_labels=0`, `real_semantic_metrics=not_measured`, `pilot_status=NOT_RUN`, `targeted_risk_sample=none`) without executing any semantic evaluation or altering v1/v2 freezes or graphs.

## Changes and findings

- **Evidence acquisition & two-level packager:** Implemented [phase5_evidence.py](../../src/scientific_network/evaluation/phase5_evidence.py) (`acquire_independent_evidence` bounded to 350 requests; `EvidenceBundleBuilder` offline packager). Acquired 328 unique public URLs (260 `ok`, 68 `ojs.aaai.org` `HTTPError:520` `unavailable`, 0 `blocked`) into gitignored mode-`0700`/`0600` `data/raw/data-quality-phase5-v3-evidence/`. Enriched all 527 main + 22 pilot claim packets with `construction_source_fidelity` (527/527 main, 22/22 pilot) and `independent_corroboration` (`organization_sector` 40/40 main & 2/2 pilot, `cites` 40/40 main & 2/2 pilot, `affiliation_observation` 59/80 main & 1/2 pilot, `author_identity_assignment` 49/80 main & 1/2 pilot).
- **Blind packets & stage-separated comparators:** Updated [phase5_packets.py](../../src/scientific_network/evaluation/phase5_packets.py) with immutable `annotation_text`/`annotation_text_sha256`, `blind_reference_presentation_order.jsonl`, stage-separated `prediction_comparator_inputs.jsonl` (100/100 exact offset alignment for `raw_encoder_mentions` and `slm_verified_mentions` via `merge_entities(..., threshold=0.4)`), and recursive `0700`/`0600` permissions.
- **Occurrence & weighted metrics:** Updated [phase5_metrics.py](../../src/scientific_network/evaluation/phase5_metrics.py) with `score_occurrence_entity_mentions`, `validate_paper_sample_design`, `score_weighted_paper_entities`, `score_weighted_paper_topics`, `_stratified_srswor_ratio_estimate` (withholding CIs for singleton noncensus strata), and `has_accessible_content=True` enforcement in `validate_verdict_records`.
- **Contracts, CLI, & configs:** Added [phase5_contracts.py](../../src/scientific_network/evaluation/phase5_contracts.py), updated [phase5_protocol.py](../../src/scientific_network/evaluation/phase5_protocol.py) and [phase5_cli.py](../../src/scientific_network/evaluation/phase5_cli.py), and created [evaluation-phase5-v3.yaml](../../configs/evaluation-phase5-v3.yaml), [evaluation-phase5-e4-extension-v2.yaml](../../configs/evaluation-phase5-e4-extension-v2.yaml), schemas, synthetic fixtures, and [data-quality-report.md](../../reports/data-quality-phase5-v3/data-quality-report.md).

## Verification

| Command/check | Outcome and exit code | Evidence/artifact |
| --- | --- | --- |
| `acquire-evidence` (bounded <=350) | Passed (exit 0): 328 HTTP requests (260 ok, 68 unavailable, 0 blocked) | `data/raw/data-quality-phase5-v3-evidence/acquisition-receipt.json` |
| `UV_OFFLINE=1 PYTHONHASHSEED=17 ... prepare` & `validate` | Passed (exit 0) | `reports/data-quality-phase5-v3/` & `data/processed/data-quality-phase5-v3/` |
| Offline replay (`PYTHONHASHSEED=42`) | Passed (exit 0); 5/5 report JSONs & 33/33 local files byte-identical | `reports/runs/WORK-2026-12-10-006/report-replay/` |
| Sample conservation & `protected-before.sha256` | Passed (v3 == v2 == v1; 18/18 protected hashes OK) | `reports/runs/WORK-2026-12-10-006/protected-before.sha256` |
| `UV_OFFLINE=1 uv run --locked pytest -q -rs tests/test_phase5_review.py tests/test_data_quality_phase5.py` | Passed (exit 0, 22 passed in 0.09s) | `tests/test_data_quality_phase5.py` |
| Full offline `pytest` (`tests` + `apps/research-explorer/backend/tests`, `-k "not test_neo4j_live"`) | Passed (exit 0, 1,162 passed, 38 skipped, 2 warnings in 40.67s) | Task `task-164` |
| `run-review` hard gate & `git diff --check` | `run-review` blocked (exit 3); `git diff --check` clean (exit 0) | `phase5_cli.py` |

## Decisions

- [D059](../decisions.md#d059--phase-52-evidence-preparation-and-weighted-scoring-readiness-2026-12-10)

## Open issues and limitations

- `evaluation_status=NOT_STARTED`, `real_review_labels=0`, `real_semantic_metrics=not_measured`, `pilot_status=NOT_RUN`, `targeted_risk_sample=none`.
- 68 `ojs.aaai.org` pages returned `HTTPError:520` (`unavailable`); 7 paper-reference strata, 3 `cites` strata, and 1 `uses_dataset` stratum are singleton noncensus (CIs withheld); `slm-only-test.jsonl` covers 2/100 main papers without offsets.

## Next step

When separately authorized, execute the 30-case calibration pilot on `data/processed/data-quality-phase5-v3/packets/pilot/` using two independent reviewer model families.
