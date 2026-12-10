# Phase 5.2 preparation review — v3

**Status: preparation-only, verified offline; not authorized to evaluate.**

- `evaluation_status`: `NOT_STARTED`
- `real_review_labels`: `0`
- `real_semantic_metrics`: `not_measured`
- `targeted_risk_sample`: `none`
- `pilot_status`: `NOT_RUN`

## Scope and preservation

Preserves Phase 1–5.1 artifacts (`configs/evaluation-phase5-v1.yaml`, `configs/evaluation-phase5-v2.yaml`, `configs/evaluation-phase5-e4-extension-v1.yaml`, `reports/data-quality-phase5-v1/`, `reports/data-quality-phase5-v2/`) unchanged. Versioned protocol: [evaluation-phase5-v3.yaml](../../configs/evaluation-phase5-v3.yaml). Local restricted packets and raw HTTP cache are stored in gitignored mode-`0700`/`0600` directories (`data/processed/data-quality-phase5-v3/` and `data/raw/data-quality-phase5-v3-evidence/`).

Sample conservation is exact: the same **527 main claim units**, **100 main official papers**, and **30 disjoint residual pilot units** (22 claims + 8 papers) as v1/v2, in identical order with identical strata, inclusion probabilities, and design weights. All 18 protected Phase 1–5.1 SHA-256 hashes passed.

## Independent evidence preparation (two-level census)

Bounded read-only HTTP acquisition (`acquire-evidence`) issued **328 new HTTP requests** (hard cap 350, `max_retries=0`, no CAPTCHA/paywall bypass, 0 blocked domains):

| Domain | Planned | `ok` | `unavailable` | Notes |
| --- | ---: | ---: | ---: | --- |
| `api.ror.org` | 42 | 42 | 0 | ROR v2 organization records (40 main + 2 pilot) |
| `www.wikidata.org` | 42 | 42 | 0 | Wikidata EntityData JSON with P31 claims & references |
| `api.crossref.org` | 42 | 42 | 0 | Publisher-deposited Crossref reference lists (40 main + 2 pilot `cites`) |
| `www.ijcai.org` | 55 | 55 | 0 | Official IJCAI proceedings landing pages |
| `ojs.aaai.org` | 147 | 79 | 68 | Official AAAI OJS pages; 68 returned `HTTPError:520` |

### Main sample availability (527 claims + 100 papers)

| Task | `n` | Construction-source fidelity | Independent corroboration | Notes |
| --- | ---: | ---: | ---: | --- |
| `organization_sector` | 40 | 40/40 | 40/40 | ROR v2 + Wikidata EntityData; `unknown` (8/40) stays abstention |
| `author_identity_assignment` | 80 | 80/80 | 49/80 (31 unavailable) | Proceedings byline ≠ unique identity without ORCID/profile |
| `affiliation_observation` | 80 | 80/80 | 59/80 (21 unavailable) | Author-aligned raw affiliation only; no current-profile assertion |
| `cites` | 40 | 40/40 | 40/40 | Crossref + proceedings; missing ref list ≠ negative citation |
| `entity_linking` | 50 | 50/50 | N/A (local frame) | Frozen Wikipedia lead snapshot |
| `part_of` | 40 | 40/40 | N/A (local frame) | Wikidata P749/P361 + `org-wikidata.json` |
| `member_of` | 30 | 30/30 | N/A (local frame) | Wikidata P749 consortium/association |
| `related_to` | 16 | 16/16 | N/A (local frame) | Wikipedia links + both leads + all `support_paper_ids` |
| `uses_method` / `uses_dataset` / `addresses_task` | 30 each | 30/30 each | N/A (local frame) | Approved text + literal spans |
| `applied_to` / `evaluated_on` | 30 / 31 | 30/30 / 31/31 | N/A (local frame) | Approved text + all `support_paper_ids` |
| `paper_reference` | 100 | 100/100 `title_and_approved_abstract` | N/A (declared frame) | Immutable `annotation_text` + `annotation_text_sha256` |

### Pilot sample availability (22 claims + 8 papers)

- Construction-source fidelity: **22/22** claims and **8/8** papers (`title_and_approved_abstract`).
- Independent corroboration: `organization_sector` **2/2**, `cites` **2/2**, `affiliation_observation` **1/2** (1 `ojs.aaai.org` HTTP 520), `author_identity_assignment` **1/2** (1 `ojs.aaai.org` HTTP 520).

## Occurrence, weighted scoring, and remaining gaps

- **Occurrence-level entity scoring (`score_occurrence_entity_mentions`)**: Primary exact `(type, start, end)` character-offset matching (`unicode_codepoint_half_open`) plus separate greedy one-to-one relaxed/normalized matching. Stage-separated comparator inputs verify 100/100 main papers have exact offset alignment for `raw_encoder_mentions` (`mentions-relex.jsonl`) and `slm_verified_mentions` (`merge_entities(..., threshold=0.4)` + `slm-verified.jsonl`).
- **Design-weighted paper scoring (`score_weighted_paper_entities`, `score_weighted_paper_topics`)**: Ratio-of-totals micro P/R/F1, per-type/per-leaf, macro over predeclared labels (listing undefined-denominator labels), coverage/abstention, and stratified SRSWOR Taylor linearization CIs.
- **Singleton noncensus strata**: The frozen 100-paper design has **7 singleton noncensus strata** (`AAAI_2022__topic_0`, `AAAI_2023__topic_0`, `IJCAI_2021..2025__topic_0`), `cites` has **3** (`IJCAI_2021`, `IJCAI_2024`, `IJCAI_2025`), and `uses_dataset` has **1** (`IJCAI_2023`). Design-based CIs are explicitly **withheld** (`ci_withheld_reason="singleton_noncensus_stratum"`) rather than merging strata post hoc.
- **E4 ablation gap**: `slm-only-test.jsonl` covers **2/100** main sampled papers and lacks character offsets; `ablation_status` remains `not_measured` (see [evaluation-phase5-e4-extension-v2.yaml](../../configs/evaluation-phase5-e4-extension-v2.yaml)).
- **Future contracts**: `phase5_contracts.py` validates verdict provenance, A/B session/family independence, disagreement-only adjudication (including `UNVERIFIABLE`), 16-leaf-only paper reference annotations with support spans, and human-subset records. Decided verdicts require `has_accessible_content=True` evidence refs.

## Verification

- `acquire-evidence`: exit 0 (`328` new HTTP requests <= `350`, `260` ok, `68` unavailable, `0` blocked).
- `prepare` & `validate` (`PYTHONHASHSEED=17`): exit 0.
- Offline deterministic replay (`UV_OFFLINE=1 PYTHONHASHSEED=42`): exit 0; **5/5** report JSONs and **33/33** local restricted files byte-identical; all `0700`/`0600` permissions verified.
- `run-review`: blocked (`exit 3`).

## Reproduce without overwriting

```sh
UV_OFFLINE=1 PYTHONHASHSEED=17 uv run --locked python -m scientific_network.evaluation.phase5_cli prepare --config configs/evaluation-phase5-v3.yaml --local-output data/processed/data-quality-phase5-v3-new --report-output reports/runs/phase5-v3-new
UV_OFFLINE=1 uv run --locked python -m scientific_network.evaluation.phase5_cli validate --config configs/evaluation-phase5-v3.yaml --local-output data/processed/data-quality-phase5-v3-new --report-output reports/runs/phase5-v3-new
```
