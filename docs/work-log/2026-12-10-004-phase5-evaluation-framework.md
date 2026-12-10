# WORK-2026-12-10-004 — Phase 5.1 data quality evaluation framework (preparation only)

| Field | Value |
| --- | --- |
| Status | completed |
| Recorded | 2026-12-10 16:40 +07:00 (Asia/Bangkok) |
| Finalized | 2026-12-10 16:46 +07:00 (Asia/Bangkok) |
| Work performed | 2026-12-10 |
| Contributor | Antigravity (Gemini 4 Neon planner + Gemini 4 Hydrogen executor) |
| Related task | [Phase 4.1 review](2026-12-10-003-phase4-review.md) |
| Git state | main, f69bc3f, with existing uncommitted Phase 1–4.1 work |

## Objective

Design, implement, and verify a preparation-only systematic data quality evaluation framework (Phase 5.1) bound to the offline candidate (`release-phase3-candidate-558997c42d8162bd9d87c503` / `enriched-eb4276f1526b`), Phase 4 source package, and Phase 4.1 literal-surface sidecar/v3 bundle, with zero live evaluation runs, zero real labels, and zero targeted risk sampling.

## Changes and findings

- **Configs:** Created [evaluation-phase5-v1.yaml](../../configs/evaluation-phase5-v1.yaml) (pinned candidate SHA-256 hashes, 4-part design, probability sampling spec, hard execution gate) and [evaluation-phase5-e4-extension-v1.yaml](../../configs/evaluation-phase5-e4-extension-v1.yaml) (`NOT_EXECUTED`).
- **Evaluation modules:** Implemented `phase5_protocol.py`, `phase5_scorecard.py`, `phase5_sampling.py`, `phase5_packets.py`, `phase5_metrics.py`, and `phase5_cli.py` under `src/scientific_network/evaluation/`.
- **Tracked outputs:** Generated protocol, JSON Schemas, synthetic demo fixture, reconciled `scorecard.json` (all 17 reference totals verified), `sample-manifest.json` (527 claims, 100 papers, 30 disjoint residual pilot items), `historical-inventory.json`, `source-availability.json`, `ablation-availability.json`, `artifact-manifest.json`, and [data-quality-report.md](../../reports/data-quality-phase5-v1/data-quality-report.md).
- **Local restricted outputs:** Generated 30 private files (mode `0600` inside mode `0700` `data/processed/data-quality-phase5-v1/`), gitignored, containing frozen sample IDs, unlabeled claim packets, blind paper reference packets, and separate comparator inputs.
- **Tests:** Added [test_data_quality_phase5.py](../../tests/test_data_quality_phase5.py) (11 tests covering risk-sampling refusal, hard execution gate, hash mismatch, quarantine/forbidden-field guards, sampling determinism/weights/disjointness, verdict validation, CI/kappa/mention/topic/paired metrics, and real artifact invariants).

## Verification

| Command/check | Outcome and exit code | Evidence/artifact |
| --- | --- | --- |
| `UV_OFFLINE=1 PYTHONHASHSEED=17 uv run --locked python -m scientific_network.evaluation.phase5_cli prepare ...` & `validate ...` | Passed (exit 0) | `reports/data-quality-phase5-v1/` & `data/processed/data-quality-phase5-v1/` |
| Deterministic replay (`PYTHONHASHSEED=42`) | Passed (exit 0); 6/6 report JSONs and 30/30 local files byte-identical | `reports/runs/WORK-2026-12-10-004/report-replay/` & `data/processed/data-quality-phase5-v1-replay/` |
| `UV_OFFLINE=1 uv run --locked pytest -q -rs tests/test_data_quality_phase5.py` | Passed (exit 0, 11 passed in 0.07s) | `tests/test_data_quality_phase5.py` |
| Full offline `pytest` (`tests` + `apps/research-explorer/backend/tests`, excluding live Neo4j) | Passed (exit 0, 1,151 passed, 1 skipped, 2 deselected in 40.98s) | Task `task-106` |
| `sha256sum -c reports/runs/WORK-2026-12-10-004/protected-before.sha256` & `git diff --check` | Passed (exit 0, all 15 hashes OK, 0 whitespace errors) | `reports/runs/WORK-2026-12-10-004/protected-before.sha256` |

## Decisions

- [D057](../decisions.md#d057--phase-51-systematic-data-quality-evaluation-framework-preparation-only-2026-12-10)

## Open issues and limitations

- Preparation-only handoff: `evaluation_status=NOT_STARTED`, `real_review_labels=0`, `real_semantic_metrics=not_measured`, `targeted_risk_sample=none`, `pilot_status=NOT_RUN`.
- `slm-only-test.jsonl` covers 2/100 sampled papers; full 100-paper ablation requires authorized future SLM-only inference.

## Next step

When separately authorized, run the 30-case calibration pilot on `data/processed/data-quality-phase5-v1/packets/pilot/` using two isolated reviewer model families before executing main evaluation.

## Corrections

None.
