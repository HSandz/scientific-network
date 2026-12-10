# Phase 5.1 Data Quality Evaluation Protocol (PREPARATION ONLY)

**Protocol version:** `phase5-eval-v1`
**Config:** [evaluation-phase5-v1.yaml](../../configs/evaluation-phase5-v1.yaml)
**Optional E4 extension:** [evaluation-phase5-e4-extension-v1.yaml](../../configs/evaluation-phase5-e4-extension-v1.yaml)
**Status:** `evaluation_status=NOT_STARTED`, `real_review_labels=0`, `real_semantic_metrics=not_measured`, `targeted_risk_sample=none`, `pilot_status=NOT_RUN`

## 1. Four-Part Evaluation Architecture

1. **Part A — Full-Corpus Deterministic Metrics (`scorecard.json`):** Reconciles all 17 candidate reference totals, 10 venue×year strata conservation, structural integrity (uniqueness, endpoint/evidence closure, version binding), and optional paired ID alignment against frozen `enriched-cb371912e308`. Computed purely in code; zero AI judgment.
2. **Part B — Source-Grounded Sampled Semantic Evaluation of Accepted Claims (527 claims):** Probability-sampled across 13 distinct claim tasks without replacement using `sha256_hash_rank_v1` (seed `20261210`). Each task defines its own sampling unit, frame, stratification, estimand, and design-appropriate uncertainty estimator. Units are never pooled into a single global graph percentage.
3. **Part C — Paper-Level Blind Reference Annotation (100 official papers):** Stratified across all 10 venue×year strata × `has_topic` (20 sub-strata), covering all 13,617 official papers (including 0-topic, 0-entity, and 19 quarantined `official_title_only` papers). Reference annotators see only approved text, the frozen 20-topic taxonomy (`configs/topics-release-v1.yaml`), and entity type definitions—never graph predictions or confidence scores.
4. **Part D — Future Evaluator Reliability, Human Validation & Optional Comparisons:** Dual independent reviewers (A & B from distinct model families in fresh contexts) + distinct Adjudicator C; future probability-sampled human validation subset (60–100 items); optional paired frozen/candidate and 3-variant ablation comparisons on common IDs. All unexecuted in Phase 5.1.

## 2. Data Dictionary & Per-Task Estimands

| Task | Target n | Frame (N) | Unit | Stratification | Estimand |
| --- | ---: | ---: | --- | --- | --- |
| `author_identity_assignment` | 80 | 50,887 | Accepted `AUTHORED` edge | 10 venue×year | Share supported by position-aligned byline & compatible author identity |
| `affiliation_observation` | 80 | 56,280 | Unique `(researcher, paper, org)` observation | 10 venue×year | Share supported by paper-specific byline & institution identity |
| `cites` | 40 | 7,281 | Accepted directed `CITES` edge | 10 citing venue×year | Share verified in citing paper's reference list / source metadata |
| `organization_sector` | 40 | 2,047 | Base `Organization` node | `known_sector` (32) / `unknown_sector` (8) | Share of known-sector orgs accurately classified (`unknown` = abstention) |
| `entity_linking` | 50 | 230 | Linked `Method`/`Task`/`Dataset` | `Dataset` census (7), `Method` (27), `Task` (16) | Share whose Wikipedia URL & Wikidata QID match canonical concept |
| `uses_method` | 30 | 7,910 | Accepted `USES_METHOD` edge | 10 venue×year | Share supported by paper's approved text sentence |
| `uses_dataset` | 30 | 2,730 | Accepted `USES_DATASET` edge | 10 venue×year | Share supported by paper's approved text sentence |
| `addresses_task` | 30 | 4,591 | Accepted `ADDRESSES_TASK` edge | 10 venue×year | Share supported by paper's approved text sentence |
| `part_of` | 40 | 783 | Accepted `PART_OF` edge | SRS without replacement | Share supported by valid Wikidata P749/P361 org hierarchy |
| `member_of` | 30 | 85 | Accepted `MEMBER_OF` edge | SRS without replacement | Share supported by valid consortium/association membership |
| `applied_to` | 30 | 167 | Accepted `APPLIED_TO` edge | SRS without replacement | Share supported by ≥1 eligible supporting paper sentence |
| `evaluated_on` | 31 | 31 | Accepted `EVALUATED_ON` edge | Complete census | Share supported by ≥1 eligible supporting paper sentence |
| `related_to` | 16 | 16 | Accepted `RELATED_TO` edge | Complete census | Share supported by valid Wikipedia link & ≥3 co-occurring papers |
| `paper_reference` | 100 | 13,617 | Official `Paper` node | 10 venue×year × `has_topic` | Blind entity mention P/R/F1 (`Method`/`Task`/`Dataset`) & 20-topic P/R/F1 |

Separate residual **pilot/calibration sample**: 30 items (2 per each of the 11 non-census claim tasks = 22, plus 8 residual official papers = 30), `pilot_seed=20261211`, strictly disjoint from all main-sample unit IDs. `pilot_status=NOT_RUN`.

## 3. Task Rubrics & Evidence Requirements

- **Verdicts:** `CORRECT` (claim fully supported by supplied/verifiable evidence), `INCORRECT` (contradicted by evidence), `UNVERIFIABLE` (evidence insufficient, ambiguous, or inaccessible). Missing/invalid/not-run records remain separate states (`MISSING`, `INVALID`, `NOT_RUN`).
- **Author Identity & Affiliation:** Require paper-specific byline position alignment and institution/person identity evidence. Normalized name equality, coauthor overlap, or topic similarity alone is insufficient.
- **CITES:** Distinguish exact citing reference list vs OpenAlex provider metadata; construction-source match is source fidelity, not independent external corroboration.
- **Organization Sector:** Classify applicable sector (`academia`, `industry`, `government`, `nonprofit`, `unknown`). `unknown` is abstention, not an error. Funding or parent status alone does not override direct legal/institutional status.
- **Entity Linking:** Compare canonical concept name + context surfaces against Wikipedia lead and Wikidata QID.
- **Paper-Entity & Multi-Support Relations (`USES_*`, `ADDRESSES_TASK`, `APPLIED_TO`, `EVALUATED_ON`):** Verify against approved text (`official_title_only` for the 19 quarantined papers; `title_and_approved_abstract` for eligible works), using `raw_surface_parts` separately from acronym-expanded `canonical_surface`. For `APPLIED_TO` / `EVALUATED_ON`, all supporting papers are shown under the `>=1 supporting paper` estimand.
- **Blind Paper Reference (100 papers):** Annotators extract all `Method`/`Task`/`Dataset` mentions from the approved text and assign applicable leaves from the frozen 20-topic taxonomy (empty set = `no_applicable_topic`). Mention extraction F1 is scored separately from `>=3`-paper graph admission coverage.

## 4. Planned Acceptance Criteria & Coursework E4 §4.5 Mapping

- **Preserved E4 §4.5 targets (AI-assessed, conditional on matching definitions):** Entity precision ≥ 0.85, Relation precision ≥ 0.80, Linking accuracy ≥ 0.85.
- **Discrepancy documentation:** `docs/final-exam/specification.md` §4.5 specifies up to 100 mentions/type from 200 test papers, 50 test abstracts for recall, 100 linked entities, 100/extracted predicate, 50 `PART_OF`, and a 3-variant ablation. The Phase 5.1 core design uses 527 corpus-wide claims + 100 corpus-wide stratified papers. Neither design is silently conflated: `configs/evaluation-phase5-e4-extension-v1.yaml` records the optional extension if exact E4 sample counts are requested later.
- **Ablation interface:** `ablation-availability.json` records exact coverage of `mentions-relex.jsonl` (13,617), `slm-verified.jsonl` (13,617), and `slm-only-test.jsonl` (200 test papers only). Ablation remains `not_measured` in Phase 5.1.
