# WORK-2026-12-10-011: Phase 5.4 minimal final validation patch (preparation only)

- **Work ID**: `WORK-2026-12-10-011`
- **Date / Time**: `2026-12-10T18:14:00+07:00` (Asia/Bangkok)
- **Status**: `done`
- **Base commit**: `38f3d231a719427292cf08dda1505a2b28820490`

## Objective

Implement only the five narrowly scoped validation/contract/estimand fixes from the Phase 5.3 independent review without expanding the framework, performing evaluation, issuing HTTP requests, or modifying v1–v4 artifacts or concurrent user edits.

## Changes

- [phase5_cli.py](../../src/scientific_network/evaluation/phase5_cli.py): Added strict required-field, non-empty pin-map, AST-walked `source_modules_sha256`, `configs_sha256`, `uv.lock`, `candidate_inputs_sha256`, and `sample_freeze_sha256` checks in `cmd_validate --mode strict`; separated `--mode historical` (`strict_executable_verification=false`); added `phase5-eval-v5` support; propagated `ResolvedRunBinding` across `import-validated-labels`, `validate-verdicts`, and `validate-adjudications`.
- [phase5_protocol.py](../../src/scientific_network/evaluation/phase5_protocol.py): Extended version checks to `phase5-eval-v5`.
- [phase5_metrics.py](../../src/scientific_network/evaluation/phase5_metrics.py): Enforced `texts_by_paper` and/or manifest-bound `expected_text_hashes_by_paper` in strict `score_weighted_paper_topics`; added shared `_is_usable_evidence_item` and `_validate_verdict_evidence_refs`; enforced full 12-field provenance, 64-hex hashes, within-batch uniformity, and org-linking requirement for full-triple `affiliation_observation` in `validate_verdict_records(strict=True)`.
- [phase5_contracts.py](../../src/scientific_network/evaluation/phase5_contracts.py): Added `ResolvedRunBinding` and `resolve_run_binding(...)`; required trusted run binding in strict `validate_verdict_provenance`, `validate_reviewer_independence`, and `validate_adjudication_records`; enforced cross-batch `config_sha256`/`sample_manifest_sha256`/`evidence_manifest_sha256` equality; reused `_validate_verdict_evidence_refs` in adjudication and human-subset validators.
- [phase5_evidence.py](../../src/scientific_network/evaluation/phase5_evidence.py) & [phase5_packets.py](../../src/scientific_network/evaluation/phase5_packets.py): Separated `eligible_for_partial_attribution` / `partial_attribution_available` (59/80 main, 1/2 pilot) from `org_identity_alias_country_corroborated` and `eligible_for_factual_correctness` (0/80 main, 0/2 pilot) in `affiliation_observation` packets and `source-availability.json`.
- [evaluation-phase5-v5.yaml](../../configs/evaluation-phase5-v5.yaml) & [evaluation-phase5-e4-extension-v4.yaml](../../configs/evaluation-phase5-e4-extension-v4.yaml): Versioned v5 preparation configs.
- [test_data_quality_phase5.py](../../tests/test_data_quality_phase5.py) & [test_phase5_review.py](../../tests/test_phase5_review.py): Updated strict synthetic fixtures and added Phase 5.4 regression tests for Findings 1–5.
- [data-quality-report.md](../../reports/data-quality-phase5-v5/data-quality-report.md) & [decisions.md](../decisions.md): Added v5 report and `D061`.

## Checks & Outcomes

- Focused pytest (`UV_OFFLINE=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PYTHONDONTWRITEBYTECODE=1 uv run pytest -p no:cacheprovider tests/test_data_quality_phase5.py tests/test_phase5_review.py`): **29 passed** in 0.27s (full test suite deliberately NOT run per user instruction).
- `phase5_cli prepare` (canonical `reports/data-quality-phase5-v5/` & `data/processed/data-quality-phase5-v5/`, plus offline replay in `reports/runs/WORK-2026-12-10-011/`): exited `0`; **6/6** report JSONs and **33/33** local restricted files byte-identical; `frozen-sample-ids.json` SHA-256 `a8058afd2381f6405e4e9d79904572ff97f1b7c72b7657f158111c89bc811e9f` (exact v4 conservation).
- `phase5_cli validate --mode strict` on canonical v5: exited `0`; tampered temporary copy missing required keys: exited `1`.
- `phase5_cli validate --mode historical` on v4: exited `0` (`strict_executable_verification=false`).
- `phase5_cli run-review` on v5: exited `3` (`BLOCKED`).
- Protected SHA-256s (`release-graph-v5-candidate-phase3-v1/graph.json`, `enriched-graph-phase3-v1-candidate/graph.json`, `acquisition-receipt.json`, `requests.jsonl`, v4 `artifact-manifest.json`, v4 `frozen-sample-ids.json`): all unchanged.

## Limitations & Next Step

- Implementation is ready for a separately authorized 30-item pilot (`evaluation_status=NOT_STARTED`, `real_review_labels=0`, `real_semantic_metrics=not_measured`, `pilot_status=NOT_RUN`).
- Independent source gaps remain: `cites` 0/40, `author_identity_assignment` unique identity 0/80, `organization_sector` 0/40, `affiliation_observation` attribution 59/80 vs full-triple org linkage 0/80.
