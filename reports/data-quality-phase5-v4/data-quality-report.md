# Phase 5.3 preparation review — v4

**Status: preparation-only, verified offline; not authorized to evaluate.**

- `evaluation_status`: `NOT_STARTED`
- `real_review_labels`: `0`
- `real_semantic_metrics`: `not_measured`
- `targeted_risk_sample`: `none`
- `pilot_status`: `NOT_RUN`

## Scope and preservation

Preserves Phase 1–5.2 artifacts (`configs/evaluation-phase5-v1.yaml`, `configs/evaluation-phase5-v2.yaml`, `configs/evaluation-phase5-v3.yaml`, `reports/data-quality-phase5-v1/`, `reports/data-quality-phase5-v2/`, `reports/data-quality-phase5-v3/`, and `data/raw/data-quality-phase5-v3-evidence/`) unchanged. Versioned protocol: [evaluation-phase5-v4.yaml](../../configs/evaluation-phase5-v4.yaml) and [evaluation-phase5-e4-extension-v3.yaml](../../configs/evaluation-phase5-e4-extension-v3.yaml). Local restricted packets and sample freezes are stored in gitignored mode-`0700`/`0600` `data/processed/data-quality-phase5-v4/`.

Sample conservation is exact: the same **527 main claim units**, **100 main official papers**, and **30 disjoint residual pilot units** (22 claims + 8 papers) as v1/v2/v3, in identical order with identical strata, inclusion probabilities, and design weights. Zero new HTTP requests were issued (`0` new requests; all `260` cached objects and `328` request records from `data/raw/data-quality-phase5-v3-evidence/` verified by SHA-256 and byte length).

## Corrected source availability census (zero-HTTP, non-inflated)

| Task | `n` | Construction / In-source | Same-source refresh | Transport OK | Independent usable | Factual-correctness eligible | Actual availability & gaps |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `cites` | 40 | 40/40 | 0/40 | 40 CR, 25 proc | **0/40** | **0/40** | `0/40` Crossref ref lists present; `0/25` proceedings refs extracted (`reference_list_absent`) |
| `author_identity_assignment` | 80 | 80/80 (79 frozen + 1 supp) | 0/80 | 49 proc | **48/80** byline | **0/80** unique ID | `48/80` aligned bylines (`1` name mismatch); `0/80` matched author ORCID (`byline_only_unique_identity_unavailable`); `1` recovered author resolved via pinned supplementary raw JSON |
| `affiliation_observation` | 80 | 80/80 | 0/80 | 59 proc | **59/80** | **59/80** (raw paper-author) | `59/80` aligned author-specific institutions; `0/80` org-ID/alias/country corroborated from publisher alone |
| `organization_sector` | 40 (32 known, 8 unknown) | 40/40 (no leaked decisions) | **40/40** (ROR + WD) | 40 ROR, 40 WD | **0/40** | **0/40** | `0/40` independent legal/about docs; `8/40` `unknown` remains abstention; base graph ontology verified (`academia` 1261, `industry` 270, `government` 56, `nonprofit` 40, `unknown` 420) |
| `entity_linking` | 50 | 50/50 | N/A | N/A | N/A (in-source) | N/A | Frozen Wikipedia lead snapshot |
| `part_of` / `member_of` | 40 / 30 | 40/40 / 30/30 | N/A | N/A | N/A (in-source) | N/A | Declared Wikidata P749/P361 frame |
| `related_to` | 16 | 16/16 | N/A | N/A | N/A (in-source) | N/A | Wikipedia links + leads + all `support_paper_ids` |
| `uses_method` / `uses_dataset` / `addresses_task` | 30 each | 30/30 each | N/A | N/A | N/A (in-source) | N/A | Approved text + literal spans |
| `applied_to` / `evaluated_on` | 30 / 31 | 30/30 / 31/31 | N/A | N/A | N/A (in-source) | N/A | Approved text + all `support_paper_ids` |
| `paper_reference` | 100 | 100/100 `title_and_approved_abstract` | N/A | N/A | N/A (declared frame) | N/A | Immutable `annotation_text` + `annotation_text_sha256` |

Pilot availability (`22` claims + `8` papers): `cites` `0/2` ref lists (`2/2` Crossref/proc transport ok); `author_identity_assignment` `1/2` byline aligned, `0/2` unique identity; `affiliation_observation` `1/2` author-specific institution; `organization_sector` `2/2` same-source refresh, `0/2` independent legal/about doc; `paper_reference` `8/8` `title_and_approved_abstract`.

## Corrective fixes in v4

1. **Neutral packets & honest provenance**: Removed leaked `phase2_org_sector_decisions` (`proposed_sector`, `decision_reason`) and `projected-position-ledger` (`scenarios`, `recovered_provider_id`) from reviewer packets; expanded `_FORBIDDEN_REVIEWER_KEYS`; eliminated hardcoded timestamps and excerpt hashes in `raw_response_sha256`; resolved the 1 recovered author (`edge:4d0225fe255f7ecb14566c1375f71740088315f25dfc745f9f81784612a2fcba`) from pinned supplementary raw JSON (`results[2].authorships[0]`); fixed `nonprofit` (replacing erroneous `research_institute`) in `sector_crosswalk_notes`.
2. **Fail-closed scoring & validation**: `score_weighted_paper_entities`, `score_weighted_paper_topics`, and `score_occurrence_entity_mentions` now enforce allowlisted prediction statuses, 64-hex `annotation_text_sha256` verification on both gold and predictions against actual text, and fail closed on missing prediction papers or absent hashes.
3. **Strict reviewer/adjudicator/reference provenance**: `validate_verdict_records`, `validate_adjudication_records`, and `validate_human_subset` never default `has_accessible_content` to `True`, reject construction/same-source-only decided factual verdicts, enforce 64-hex SHA-256 provenance, enforce distinct `reviewer_id`/`run_id`/`session_id`/`model_family` for A/B and a third distinct identity/session/family for adjudicator, and reject duplicate blind packets or matching false digests.
4. **Strict artifact/code binding**: `phase5_cli.py validate` (`--mode strict` default) verifies `protocol_version`, `config_sha256`, every module in `provenance.source_modules_sha256`, `uv.lock`, every candidate input, exact report/local file sets, and `0700`/`0600` permissions (historical v3 `phase5_packets.py` hash mismatch is preserved untouched and documented).

## Known limitations & pilot readiness

- **Implementation readiness**: All preparation, packet, contract, scoring, and strict validation checks pass offline (`run-review` remains hard-blocked with exit code `3`).
- **Evidence availability limitations**: External independent corroboration is `0/40` for `cites` (missing reference lists), `0/80` unique person identity for `author_identity_assignment`, and `0/40` independent legal/about docs for `organization_sector`. When a later pilot is separately authorized, reviewers should record explicit `UNVERIFIABLE` where independent eligible evidence is absent rather than forcing `CORRECT`/`INCORRECT`.
- **Sample & ablation limits**: `7` paper-reference, `3` `cites`, and `1` `uses_dataset` singleton noncensus strata withhold CIs; `slm-only-test.jsonl` covers `2/100` main papers without offsets (`ablation_status=not_measured`).
