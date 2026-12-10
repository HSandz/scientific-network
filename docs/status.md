# Current status

**Updated** 2026-12-10 ([WORK-2026-12-10-001](work-log/2026-12-10-001-slide-13-figure-options.md))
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

## Open items and next step

1. **Ask R29 (D049):** general fixes only, question-tuned prompt lines removed (user constraint). Hosted 9B AI-assessed at `1df1ecd` vs R28: paraphrase subset 12/12 vs 11/12, dev first 15 12/15 vs 13/15, fresh-v1 4/6 vs 4/6 (5/6 at `4ae401e`). Known gaps: "top N universities" sector restriction, "who" read as organizations, multi-entity per-year comparison sometimes merged, Tsinghua∩Microsoft (several Microsoft records), RL-vs-CV themes (community matcher). Next: conversation follow-ups (weakest area).
   Multi-hop on `feature/multihop-reasoning`: 4/30 -> 12/30 on 40 fresh questions (4B); model reasoning on adds 62 -> 95 of 131 on seen questions at 3-5x the time. On the agreed benchmark ([`multihop-benchmark-v1`](../reports/final-exam/multihop-benchmark-v1/README.md), test, 4B) thinking gives no overall gain: all 0.749 -> 0.754, multi-hop 0.604 -> 0.684; it stays an option, off by default, UI not yet checked. Both question sets together ([combined](../reports/final-exam/multihop-combined-v1/README.md), 275 seen questions): 165 -> 206 right, mostly from the chain part. Not merged or deployed ([experiments](../reports/final-exam/multihop-experiments-v1/README.md)).
2. **Redesign acceptance checks still failing:** contrast on analysis pages; `/network/release` and Explore-to-Table load 1.9–2.5 s (limit 2 s); first recorded-demo node 1.33–1.41 s (limit 1 s); Enter on citation opens Papers; Paths/Compare/Caveats drop focus on close; clipped phone text; intermittent `explore-mode` (1024 px) and `focus-labels`.
3. **Prompt files need separate approval to commit.**
4. **Production model:** OpenRouter `qwen/qwen3.5-9b` exceeds course ≤9B limit (D043); course evidence stays on Qwen3.5-4B.
5. **S3 core in the app (D050):** the Navigator still reads `analysis-final-exam-v2`; showing the core is open.
6. **M5 & M6:** arXiv endorsement/submission, paper, slides, video, Q&A, Zenodo transfer. Slide 13 now has four figure concepts and an insertion-ready chart for the next slide assembly.

## Local run notes

R29 passed `uv run pytest -q` (1,013 passed, 1 skipped), `make test-quick` (5/5) and `make test-browser` (3/3, 97 browser tests). Two 8,192-token slots are configured locally. See [test commands](../apps/research-explorer/README.md).
