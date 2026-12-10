# Phase 5.4 preparation review — v5

**Status: preparation-only, verified offline; not authorized to evaluate.**

- `evaluation_status`: `NOT_STARTED`
- `real_review_labels`: `0`
- `real_semantic_metrics`: `not_measured`
- `targeted_risk_sample`: `none`
- `pilot_status`: `NOT_RUN`

## Scope and preservation

Preserves Phase 1–5.3 artifacts (`configs/evaluation-phase5-v1.yaml` through `v4`, `reports/data-quality-phase5-v1/` through `v4/`, `data/processed/data-quality-phase5-v1/` through `v4/`, `data/raw/data-quality-phase5-v3-evidence/`, and candidate/frozen graphs) unchanged. Versioned protocol: [evaluation-phase5-v5.yaml](../../configs/evaluation-phase5-v5.yaml) and [evaluation-phase5-e4-extension-v4.yaml](../../configs/evaluation-phase5-e4-extension-v4.yaml). Local restricted packets and sample freezes are stored in gitignored mode-`0700`/`0600` `data/processed/data-quality-phase5-v5/`.

Sample conservation is exact: the same **527 main claim units**, **100 main official papers**, and **30 disjoint residual pilot units** (22 claims + 8 papers) as v1–v4 (`frozen-sample-ids.json` SHA-256 `a8058afd2381f6405e4e9d79904572ff97f1b7c72b7657f158111c89bc811e9f`). Zero new HTTP requests were issued.

## Five Phase 5.4 validation fixes

1. **Strict manifest required fields (`phase5_cli.py`, `phase5_protocol.py`)**: `cmd_validate --mode strict` now requires non-empty `manifest_version`, `protocol_version`, `config_path`, valid 64-hex `config_sha256`, `sample_freeze_sha256` matching `frozen-sample-ids.json` and `local_restricted_outputs_sha256`, non-empty `candidate_inputs_sha256` matching protocol config, `provenance` with exact AST-walked `source_modules_sha256`, `configs_sha256`, `uv.lock`, and required `report_outputs_sha256`. Historical inspection remains explicitly separated under `--mode historical` (`strict_executable_verification=false`).
2. **Topic text binding (`phase5_metrics.py`)**: `score_weighted_paper_topics` (`strict=True` default) now fails closed unless `texts_by_paper` and/or manifest-bound `expected_text_hashes_by_paper` (with valid `expected_text_hashes_manifest_sha256`) are supplied, and enforces valid matching 64-hex `annotation_text_sha256` on both gold and compatible predictions (including valid empty `topics: []`).
3. **Reviewer run binding (`phase5_contracts.py`, `phase5_cli.py`)**: Added `ResolvedRunBinding` and `resolve_run_binding(...)` from actual non-symlinked config, sample-manifest, evidence-manifest, and prompt files. Strict `validate_verdict_provenance`, `validate_reviewer_independence`, `validate_adjudication_records`, and CLI commands (`import-validated-labels`, `validate-verdicts`, `validate-adjudications`) fail closed without a trusted run binding and enforce common `config_sha256`, `sample_manifest_sha256`, and `evidence_manifest_sha256` across A/B and adjudicator.
4. **Library verdict validator & in-source content (`phase5_metrics.py`, `phase5_contracts.py`)**: `validate_verdict_records(strict=True)` enforces all 12 provenance fields, 4 64-hex hashes, within-batch uniformity, and shared `_validate_verdict_evidence_refs` checking `has_accessible_content is True`, `task_evidence_usable is True`, concrete content (`excerpt`, `literal_surface`, `wikidata`, or `wikipedia`), and recorded lineage (shared across verdict, adjudication, and human-subset validators).
5. **Affiliation estimand distinction (`phase5_evidence.py`, `phase5_packets.py`, `phase5_metrics.py`)**: Preserves **59/80** main (**1/2** pilot) publisher paper-author attribution availability (`partial_attribution_available=59`, `task_evidence_usable=59`) while setting `org_identity_alias_country_corroborated=0` and `eligible_for_factual_correctness=0` (`full_triple_factual_correctness_eligible=0`). Strict full-triple `affiliation_observation` decided verdicts require `org_identity_alias_country_corroborated=True`.

## Verification summary

- **Focused pytest** (`tests/test_data_quality_phase5.py` and `tests/test_phase5_review.py`, offline, no cache): **29 passed, 0 failed**. Full test suite was deliberately NOT run per user instruction.
- **Canonical prepare & offline replay**: Byte-identical across all **6** report JSONs and **33** local restricted files; `frozen-sample-ids.json` SHA-256 unchanged from v4.
- **Strict validation & gates**: Canonical v5 `validate --mode strict` exited `0`; temporary manifest missing required keys failed strict `validate` (exit `1`); `run-review` remained hard-blocked (exit `3`); v4 `validate --mode historical` exited `0` (`strict_executable_verification=false`).
- **Remaining independent source coverage gaps**: `cites` **0/40**, `author_identity_assignment` unique person identity **0/80**, `organization_sector` independent legal/about docs **0/40**, `affiliation_observation` partial attribution **59/80** vs full-triple independent org linkage **0/80**. Implementation is ready for a separately authorized 30-item pilot where reviewers record `UNVERIFIABLE` when independent full-triple/source evidence is absent.
