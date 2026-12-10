# Phase 5.1 Data Quality Evaluation Framework — Preparation Report

**Status flags:**
- `evaluation_status=NOT_STARTED`
- `real_review_labels=0`
- `real_semantic_metrics=not_measured`
- `targeted_risk_sample=none`
- `pilot_status=NOT_RUN`

## 1. Bound Candidate & Historical Reference

- **Base candidate:** `data/processed/release-graph-v5-candidate-phase3-v1/graph.json` (`release-phase3-candidate-558997c42d8162bd9d87c503`, SHA-256 `6b7f402b6b9e70d170d71237e40b1860468966556436fba0fb5c9e825bcadd6b`)
- **Enriched candidate:** `data/processed/enriched-graph-phase3-v1-candidate/graph.json` (`enriched-eb4276f1526b`, SHA-256 `43d87f4b40afcc84e138807306e5cddd2607bdcd7e87a5b0f552fe084beef648`)
- **Source & sidecar packages:** `data/processed/data-quality-phase4-v1/`, `data/processed/data-quality-phase4-review-v1/literal-surface-ledger.jsonl`, `data/processed/phase4-candidate-bundle-v3/manifest.json`, `data/processed/data-quality-phase3-v1/projected-position-ledger.jsonl`, `data/processed/data-quality-phase2-corrective-v1/candidate-change-manifest.json`
- **Historical inventory:** [historical-inventory.json](historical-inventory.json) records `reports/release-v4/audit-results-agent-v2.json`, `reports/release-v3/topic-eval-agent.json`, `reports/enrichment-{v1,v2,v3}/quality.json`, `reports/quality-v5/task2c-v1/semantic-evaluation.json`, `docs/agent-audit-workflow.md`, and `configs/evaluation-agent-release-{v1,v2}.yaml` with exact SHA-256 hashes, denominators, and limitations. Historical verdicts are never reused as candidate ground truth.

## 2. Reconciled Deterministic Scorecard

All 17 verified candidate reference totals reconciled exactly in [scorecard.json](scorecard.json) (`reconciliation_passed: true`):
13,617 official papers; 65,507 official author positions; 13,598 eligible OpenAlex works; 19 quarantined title-only papers; 50,356 application nodes; 243,343 application relations; 160,576 evidence records; 50,887 resolved author positions (`AUTHORED`); 8,726 ambiguous; 5,894 unresolved; 48,275 affiliated positions; 56,280 affiliation observations; 2,047 base organizations (420 unknown sector; 265 separate `wikidata_parent` organizations); 14,220 `HAS_TOPIC` edges; 15,467 extracted evidence records.

## 3. Probability Sample Freeze & Weights

Frozen in local-restricted `data/processed/data-quality-phase5-v1/frozen-sample-ids.json` (mode `0600`) and summarized in [sample-manifest.json](sample-manifest.json) (`rng_algorithm=sha256_hash_rank_v1`, `seed=20261210`, `pilot_seed=20261211`, zero targeted risk sampling):

| Task | Population (N) | Target (n) | Actual (n) | Census | Stratification |
| --- | ---: | ---: | ---: | --- | --- |
| `author_identity_assignment` | 50,887 | 80 | 80 | No | 10 venue×year |
| `affiliation_observation` | 56,280 | 80 | 80 | No | 10 venue×year |
| `cites` | 7,281 | 40 | 40 | No | 10 citing venue×year |
| `organization_sector` | 2,047 | 40 | 40 | No | `known_sector` (32) / `unknown_sector` (8) |
| `entity_linking` | 230 | 50 | 50 | No | `Dataset` census (7), `Method` (27), `Task` (16) |
| `uses_method` | 7,910 | 30 | 30 | No | 10 venue×year |
| `uses_dataset` | 2,730 | 30 | 30 | No | 10 venue×year |
| `addresses_task` | 4,591 | 30 | 30 | No | 10 venue×year |
| `part_of` | 783 | 40 | 40 | No | SRS without replacement |
| `member_of` | 85 | 30 | 30 | No | SRS without replacement |
| `applied_to` | 167 | 30 | 30 | No | SRS without replacement |
| `evaluated_on` | 31 | 31 | 31 | Yes | Complete census |
| `related_to` | 16 | 16 | 16 | Yes | Complete census |
| **Claim total** | — | **527** | **527** | — | — |
| `paper_reference` | 13,617 | 100 | 100 | No | 10 venue×year × `has_topic` |
| `pilot` (residual) | — | 30 | 30 | No | 2 per 11 non-census claims + 8 papers |

All 30 pilot items are strictly disjoint from main-sample unit IDs (`all_pilot_main_units_disjoint: true`).

## 4. Evidence & Ablation Availability

- **Claim & blind paper packets:** Generated in mode-`0700` gitignored `data/processed/data-quality-phase5-v1/packets/` (30 private files, mode `0600`). Quarantine and forbidden-field guards passed.
- **Local evidence coverage ([source-availability.json](source-availability.json)):** 12 of 13 claim tasks have 100% local evidence/lead coverage in Phase 5.1; `organization_sector` has 40 sampled base organizations carrying Wikidata/ROR metadata directly in `claim` with 0 `sector_evidence` rows in `ledger.sqlite` (those 5 rows cover only the 5 Phase 2.1 patched orgs). `author_identity_assignment`, `affiliation_observation`, and `cites` note official proceedings PDF / publisher verification as an optional future independent-corroboration step.
- **Ablation ([ablation-availability.json](ablation-availability.json)):** `ablation_status=not_measured`. `mentions-relex.jsonl` and `slm-verified.jsonl` cover 100/100 sampled papers; `slm-only-test.jsonl` covers 2/100 (restricted to the 200 historical test papers).

## 5. Verification, Replay, and Reproduction

- **Deterministic replay:** Re-running `prepare` with `PYTHONHASHSEED=42` into `data/processed/data-quality-phase5-v1-replay` and `reports/runs/WORK-2026-12-10-004/report-replay` produced **byte-for-byte identical SHA-256 hashes** across all 6 tracked JSON artifacts and all 30 local restricted files.
- **CLI validation & hard gate:** `phase5_cli validate` exited 0; `phase5_cli run-review` exited 3 (`ExecutionAuthorizationError`).

```bash
UV_OFFLINE=1 PYTHONHASHSEED=17 uv run --locked python -m scientific_network.evaluation.phase5_cli prepare \
  --config configs/evaluation-phase5-v1.yaml \
  --local-output data/processed/data-quality-phase5-v1 \
  --report-output reports/data-quality-phase5-v1

UV_OFFLINE=1 uv run --locked python -m scientific_network.evaluation.phase5_cli validate \
  --config configs/evaluation-phase5-v1.yaml \
  --local-output data/processed/data-quality-phase5-v1 \
  --report-output reports/data-quality-phase5-v1
```

## 6. Checklist for Later Authorized Phases

1. **Pilot calibration (30 items):** Obtain separate execution authorization; run Reviewer A & B in isolated fresh contexts on `packets/pilot/` to calibrate rubrics; verify `import-validated-labels`.
2. **Main blind paper reference (100 papers):** Annotate `blind_reference_packets.jsonl` BEFORE joining with `prediction_comparator_inputs.jsonl`.
3. **Main claim review (527 claims) & adjudication:** Run distinct model families A & B, adjudicate disagreements with C, and optionally draw a 60–100 probability-sampled human validation subset.
4. **Scoring & publication:** Run metric engine only on complete validated verdicts; report `evaluation_kind`, `human_validation`, and `reviewer_independence` disclosures alongside all estimates.
