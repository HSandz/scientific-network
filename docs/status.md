# Current status

**Updated** 2026-12-08 ([WORK-2026-12-06-003](work-log/2026-12-06-003-ask-improvement.md))
**Deadlines:** Track A report submitted 11 Nov 2026 (v4 frozen). Final exam (D042) due 20 Dec 2026.

## Phase checklist

- [x] **Frozen v4 release (D040):** `release-d3c788c3114a` in `neo4j-five-year` (Bolt 7689); unchanged.
- [x] **Enrichment & K1 model selection (E1–E4):** `enriched-cb371912e308` (graph v3) in `neo4j-enriched` (Bolt 7690); course model **Qwen3.5-4B**.
- [x] **Network analysis & GraphRAG (S1–S3, K2–K3):** `analysis-final-exam-v2`, `rag-v1`, `qa-eval-v1` (69 test questions, final, bound to commit `36f0a65`).
- [x] **Local close-out, licences, graph-first app merge.**
- [x] **Production Navigator (D043):** API image `sha-4657675` and Pages at `f9fb53c` per the R21 review. Hosted Qwen3.5-9B uses Prime Intellect flex.
- [x] **Ask correctness (D046) and general Ask loop (D047):** per-paper attribution, whole-population counts, evidence views and one checked writer and tool loop.
- [x] **D049 Ask improvement evidence:** W8 measured the frozen runtime. R19 closed W7 at 16/18 follow-ups with a failed dev gate. Ask local search uses `rag-v1`.
- [x] **D046 + D047 + D049 release:** R21 deployed affiliation index v2 and demo cache v4. [Production receipt](reference/navigator-ask-v2-production-2026-12-08.json)
- [x] **R22d Ask scope & limitation guard (`ask-w5` `12b645b`):** adopted locally after all-round offline parity (0/149 R1, 0/133 R2+, 0/86 writer diffs), capability 34/36 (0 sub), confirm-v3 10/12 (0 sub, 36/36 replay identity), dev 48/67 (4.33 s median), dialogue 6/18.
- [ ] **Chat-first redesign** ([brief](prompts/navigator-chat-first-redesign.md)): some 29 Nov acceptance checks still fail (item 3).
- [x] **GitHub data release:** [`data-v1`](https://github.com/HSandz/scientific-network/releases/tag/data-v1) is public.
- [ ] **Zenodo data deposit:** [draft](https://zenodo.org/uploads/24746940) has manifest and reserved DOI; archive transfer pending.
- [ ] **Final deliverables (M5–M6):** arXiv report, slides, demo fallback video, Q&A sheet.

## Open items and next step

1. **Ask evidence (`ask-w5`, D049):** R22d (`12b645b`) is adopted locally on `ask-w5` (`main` remains at `f9fb53c`). Reviewer owns fast-forward/push and API-path deployment after checking deployment prerequisites.
2. **Redesign acceptance checks still failing:** contrast on analysis pages; `/network/release` and Explore-to-Table load 1.9–2.5 s (limit 2 s); first recorded-demo node 1.33–1.41 s (limit 1 s); Enter on citation opens Papers; Paths/Compare/Caveats drop focus on close; clipped phone text; intermittent `explore-mode` (1024 px) and `focus-labels`.
3. **Prompt files need separate approval to commit.**
4. **Production model:** OpenRouter `qwen/qwen3.5-9b` exceeds course ≤9B limit (D043); course evidence stays on Qwen3.5-4B.
5. **M5 & M6:** arXiv endorsement/submission, paper, slides, video, Q&A, Zenodo transfer.

## Local run notes

R22d passed `uv run pytest -q` (1,030 passed, 1 skipped) and `make test-quick` (5/5). Two 8,192-token slots were restored. See [test commands](../apps/research-explorer/README.md).
