# Current status

**Updated** 2026-12-11 ([WORK-2026-12-11-003](work-log/2026-12-11-003-commit-phase5-and-slide-outputs.md))
**Deadlines:** Track A report submitted 11 Nov 2026 (v4 frozen). Final exam (D042) due 20 Dec 2026.

## Phase checklist

- [x] **Frozen v4 release (D040):** `release-d3c788c3114a` in `neo4j-five-year` (Bolt 7689); unchanged.
- [x] **Enrichment & K1 model selection (E1–E4):** `enriched-cb371912e308` (graph v3) in `neo4j-enriched` (Bolt 7690); course model **Qwen3.5-4B**.
- [x] **Network analysis & GraphRAG (S1–S3, K2–K3):** `analysis-final-exam-v2`, `rag-v1`, `qa-eval-v1` (69 test questions, final, bound to commit `36f0a65`).
- [x] **Local close-out, licences, graph-first app merge.**
- [x] **S3 network core, "hạt nhân" (D050), analysis only:** `analysis-final-exam-v3` adds k-core and rich club ([README](../reports/final-exam/analysis-v3/README.md)), merged from `feature/s3-network-core`; not in the app. N1's innermost core is one paper's author list (see WORK-2026-11-30-002).
- [x] **Production Navigator (D043):** API image `sha-4657675` and Pages at `f9fb53c` per the R21 review. Hosted Qwen3.5-9B uses Prime Intellect flex.
- [x] **Ask correctness (D046) and general Ask loop (D047):** per-paper attribution, whole-population counts, evidence views and one checked writer and tool loop.
- [x] **D049 Ask improvement evidence:** W8 measured the frozen runtime. R19 closed W7 at 16/18 follow-ups with a failed dev gate. Ask local search uses `rag-v1`.
- [x] **D046 + D047 + D049 release:** R21 deployed affiliation index v2 and demo cache v4. [Production receipt](reference/navigator-ask-v2-production-2026-12-08.json)
- [x] **R24 Ask remaining capability dimensions (`ask-w5` `a64ba08`):** code-side executors for `author_position`, `team_size`, `citing_direction`, `multi_country`, `co_sector`, and `venue_compare`; offline parity 0 diffs (`dev`, `conversation`, `global`); live `cap-dev-v2` 49/52 (0 sub), `confirm-v4` 11/12 (0 sub), `dev-v1.1` 48/67 (`pass_gate: true`, 5.2487 s median).
- [x] **R28 Ask without rule-based parsing:** released from `ask-w5` (see work log R28 checkpoint and production receipt).
- [x] **R29 Ask general fixes:** wording regexes removed, writer context and `series` fixes, all-of filters; released (`1df1ecd`, image `sha-15934e7`; [receipt](reference/navigator-ask-r29-production-2026-12-09.json), smoke 6/6).
- [ ] **Chat-first redesign** ([brief](prompts/navigator-chat-first-redesign.md)): some 29 Nov acceptance checks still fail (item 3).
- [x] **GitHub data release:** [`data-v1`](https://github.com/HSandz/scientific-network/releases/tag/data-v1) is public.
- [ ] **Zenodo data deposit:** [draft](https://zenodo.org/uploads/24746940) has manifest and reserved DOI; archive transfer pending.
- [ ] **Final deliverables (M5–M6):** arXiv report, slides, demo fallback video, Q&A sheet.

- [x] **Deterministic data quality Phase 1 (D051):** offline matching candidate, position ledger and coverage for all ten strata. [Aggregate report](../reports/data-quality-phase1-v2/data-quality-report.md)

- [x] **Deterministic data quality Phase 2 (D052):** verified offline candidate and replay. [Aggregate report](../reports/data-quality-phase2-v1/data-quality-report.md)

- [x] **Data quality Phase 2.1 (D053):** corrective offline candidate and separate frozen-observation decisions. [Report](../reports/data-quality-phase2-corrective-v1/data-quality-report.md)

- [x] **Data quality Phase 3 (D054):** validated offline base and enriched candidates, network comparison, deterministic replay and offline suite. [Report](../reports/data-quality-phase3-v1/data-quality-report.md)

- [x] **Data quality Phase 4 (D055):** candidate-bound sources, full S1–S3, real local vectors and isolated Neo4j, API and frontend verification. [Report](../reports/data-quality-phase4-v1/data-quality-report.md)

- [x] **Data quality Phase 4.1 (D056):** graceful staging stop, verified stopped state and literal-bound evidence ledger. [Review](../reports/data-quality-phase4-review-v1/data-quality-report.md)

- [x] **Data quality Phase 5.1 (D057, preparation only):** evaluation protocol, reconciled scorecard, probability sample freeze (527 claims, 100 papers, 30 pilot), unlabeled packets and metric engine (`evaluation_status=NOT_STARTED`). [Report](../reports/data-quality-phase5-v1/data-quality-report.md)

- [x] **Phase 5 Main LLM evaluation:** 1,881 accepted independent reviewer records across 527 claims and 100 papers; majority-reference scoring and weighted metrics. [Aggregate report](../reports/data-quality-phase5-main-parallel-v1/main-report.md). Reference is model-majority, not human-verified gold.

- [x] **Topic assignment verification:** 99 existing graph assignments reviewed by three model families (297 accepted reviews); majority and unanimous sensitivity, weighted precision, coverage and agreement. [Aggregate report](../reports/data-quality-phase5-topic-verification-v1/topic-verification-report.md). This verifies existing assignments, not topic recall.

## Open items and next step

1. **Ask R29 (D049):** general fixes only, question-tuned prompt lines removed (user constraint). Hosted 9B AI-assessed at `1df1ecd` vs R28: paraphrase subset 12/12 vs 11/12, dev first 15 12/15 vs 13/15, fresh-v1 4/6 vs 4/6 (5/6 at `4ae401e`). Known gaps: "top N universities" sector restriction, "who" read as organizations, multi-entity per-year comparison sometimes merged, Tsinghua∩Microsoft (several Microsoft records), RL-vs-CV themes (community matcher). Next: conversation follow-ups (weakest area).
2. **Redesign acceptance checks still failing:** contrast on analysis pages; `/network/release` and Explore-to-Table load 1.9–2.5 s (limit 2 s); first recorded-demo node 1.33–1.41 s (limit 1 s); Enter on citation opens Papers; Paths/Compare/Caveats drop focus on close; clipped phone text; intermittent `explore-mode` (1024 px) and `focus-labels`.
3. **Prompt files need separate approval to commit.**
4. **Production model:** OpenRouter `qwen/qwen3.5-9b` exceeds course ≤9B limit (D043); course evidence stays on Qwen3.5-4B.
5. **S3 core in the app (D050):** the Navigator still reads `analysis-final-exam-v2`; showing the core is open.
6. **M5 & M6:** arXiv endorsement/submission, paper, slides, video, Q&A, Zenodo transfer. The latest 51-slide deck and app share a [transparent Navigator icon](work-log/2026-12-10-010-transparent-navigator-icon.md), verified locally.
7. **Graph staging/promotion:** separate from the completed Phase 5 LLM evaluations. Candidate remains subject to independent staging review using the v3 bundle and retained database; disabled Ask and unmeasured live answers block full production feature parity. Promotion requires separate authorization.

## Local run notes

R29 passed `uv run pytest -q` (1,013 passed, 1 skipped), `make test-quick` (5/5) and `make test-browser` (3/3, 97 browser tests). Two 8,192-token slots are configured locally. See [test commands](../apps/research-explorer/README.md).

### Phase 5.2 preparation (2026-12-10)

Preparation v3 is verified offline (`evaluation_status=NOT_STARTED`, `real_review_labels=0`, `real_semantic_metrics=not_measured`, `pilot_status=NOT_RUN`); see [the v3 report](../reports/data-quality-phase5-v3/data-quality-report.md) and `configs/evaluation-phase5-v3.yaml`. Sample membership, strata, and weights remain identical to v1/v2. Two-level evidence packaging (328/350 HTTP requests), occurrence-level entity scoring, design-weighted paper metrics, and future contract validators are ready for separately authorized pilot execution.
