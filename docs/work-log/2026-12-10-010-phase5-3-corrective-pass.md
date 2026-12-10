# WORK-2026-12-10-010 — Phase 5.3 corrective preparation pass

| Field | Value |
| --- | --- |
| Status | completed |
| Recorded | 2026-12-10 17:45 +07:00 (Asia/Bangkok) |
| Finalized | 2026-12-10 18:02 +07:00 (Asia/Bangkok) |
| Work performed | 2026-12-10 |
| Contributor | Antigravity (Gemini 4 Neon planner + Gemini 4 Hydrogen executor) |
| Related task | [Phase 5.2 evidence preparation](2026-12-10-006-phase5-evidence-and-weighted-scoring.md) |
| Git state | main, base `2ce1dd9f66239b5475c6afcd7619cab3fffe1284` |

## Objective

Address all Phase 5.2 independent review P0 findings (preparation-only, `evaluation_status=NOT_STARTED`, `real_review_labels=0`, `real_semantic_metrics=not_measured`, `pilot_status=NOT_RUN`, `targeted_risk_sample=none`, 0 new HTTP requests) without modifying v1/v2/v3 artifacts, frozen samples, or concurrent slide edits (`docs/status.md`, `docs/work-log/README.md`).

## Changes and findings

- **Evidence semantics & neutral packets ([phase5_evidence.py](../../src/scientific_network/evaluation/phase5_evidence.py), [phase5_packets.py](../../src/scientific_network/evaluation/phase5_packets.py)):**
  - Removed leaked `phase2_org_sector_decisions` (`proposed_sector`, `decision_reason`) and `projected-position-ledger` (`scenarios`, `recovered_provider_id`) from reviewer packets; expanded `_FORBIDDEN_REVIEWER_KEYS`; removed hardcoded timestamps and excerpt hashes in `raw_response_sha256`; resolved the 1 recovered author (`edge:4d0225fe255f7ecb14566c1375f71740088315f25dfc745f9f81784612a2fcba`) from pinned supplementary raw JSON (`results[2].authorships[0]`); fixed `nonprofit` in `sector_crosswalk_notes` from actual base graph counts (`academia` 1261, `industry` 270, `government` 56, `nonprofit` 40, `unknown` 420).
  - Separated `transport_success`, `parsed_record_available`, `has_accessible_content`, `task_evidence_usable`, and `eligible_for_factual_correctness`: `cites` `0/40` independent ref lists (`reference_list_absent`); `author_identity_assignment` `48/80` aligned bylines (`1` name mismatch), `0/80` matched author ORCID (`byline_only_unique_identity_unavailable`); `affiliation_observation` `59/80` author-specific institutions; `organization_sector` `40/40` `same_source_refresh`, `0/40` independent legal/about docs.
  - Audited all `549` claim packets, `108` blind paper packets, and `100` main comparator rows (`historical_text_sha256 == annotation_text_sha256`).
- **Fail-closed scoring & strict contracts ([phase5_metrics.py](../../src/scientific_network/evaluation/phase5_metrics.py), [phase5_contracts.py](../../src/scientific_network/evaluation/phase5_contracts.py)):**
  - Enforced allowlisted prediction statuses, 64-hex `annotation_text_sha256` verification on both gold and predictions, and fail-closed missing-paper handling.
  - Enforced explicit `has_accessible_content is True`, independent factual-correctness evidence eligibility, 64-hex SHA-256 provenance, distinct `reviewer_id`/`run_id`/`session_id`/`model_family` for A/B and a third distinct adjudicator, and blind-packet digest recomputation.
- **Strict artifact/code binding ([phase5_protocol.py](../../src/scientific_network/evaluation/phase5_protocol.py), [phase5_cli.py](../../src/scientific_network/evaluation/phase5_cli.py), [evaluation-phase5-v4.yaml](../../configs/evaluation-phase5-v4.yaml)):**
  - `validate` (`--mode strict` default) verifies `protocol_version`, `config_sha256`, every source module hash, `uv.lock`, candidate inputs, cached evidence objects, exact file sets, and `0700`/`0600` permissions (historical v3 `phase5_packets.py` hash mismatch preserved untouched and documented).

## Verification

| Command/check | Outcome and exit code | Evidence/artifact |
| --- | --- | --- |
| `UV_OFFLINE=1 ... phase5_cli prepare` (`PYTHONHASHSEED=17`) & `validate` | Passed (exit 0, 0 HTTP requests) | `reports/data-quality-phase5-v4/` & `data/processed/data-quality-phase5-v4/` |
| Offline replay (`PYTHONHASHSEED=42`) | Passed (exit 0); 6/6 report JSONs & 33/33 local files byte-identical | `reports/runs/WORK-2026-12-10-010/replay-*` |
| Sample conservation & 549+108 packet audit | Passed (v4 == v3 == v2: 527 claims, 100 papers, 30 pilot) | `source-availability.json` |
| Focused Phase 5 tests (`test_phase5_review.py`, `test_data_quality_phase5.py`) | Passed (exit 0, 25 passed in 0.20s) | `tests/test_data_quality_phase5.py` |
| `run-review` gate & strict synthetic CLI demos | `run-review` blocked (exit 3); synthetic demos exit 0 | `reports/data-quality-phase5-v4/synthetic-*.json` |
| Full offline `pytest` (`-k "not test_neo4j_live"`) & `git diff --check` | Passed (exit 0) | Recorded in final verification |

## Decisions

- [D060](../decisions.md#d060--phase-53-corrective-preparation-and-fail-closed-validation-2026-12-10)

## Open issues and limitations

- `evaluation_status=NOT_STARTED`, `real_review_labels=0`, `real_semantic_metrics=not_measured`, `pilot_status=NOT_RUN`, `targeted_risk_sample=none`.
- External independent corroboration remains `0/40` for `cites`, `0/80` unique person identity for `author_identity_assignment`, and `0/40` independent legal/about docs for `organization_sector`; when a later pilot is separately authorized, reviewers should record `UNVERIFIABLE` where independent eligible evidence is absent.

## Next step

Await explicit separate authorization before running the 30-case calibration pilot on `data/processed/data-quality-phase5-v4/packets/pilot/`.
