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
- [x] **D046 + D047 + D049 release:** R21 deployed affiliation index v2 and demo cache v4. CAS counted 576. The 2024 follow-up added a lifetime total. [Production receipt](reference/navigator-ask-v2-production-2026-12-08.json)
- [ ] **Chat-first redesign** ([brief](prompts/navigator-chat-first-redesign.md)): some 29 Nov acceptance checks still fail (item 3).
- [x] **GitHub data release:** [`data-v1`](https://github.com/HSandz/scientific-network/releases/tag/data-v1) is public.
- [ ] **Zenodo data deposit:** [draft](https://zenodo.org/uploads/24746940) has manifest and reserved DOI; archive transfer pending.
- [ ] **Final deliverables (M5–M6):** arXiv report, slides, demo fallback video, Q&A sheet.

## Open items and next step

1. **Ask evidence (`ask-w5`, D049):** 9B recorded 47/67 dev, with 7 writer fallbacks and one lost tool trace. The local holdout was 12/40. Ask v2's frozen course test scored 0.4405 factual overall on 54 factual items, against v1's 0.4273. Hop-3 score fell to 0.2030 from 0.6466.
2. **R22b capability work:** reverted because dialogue scored 5/18 against a fresh 6/18. The bounded retry passed capability development 32/36, confirmation 9/12, and both standard dev gates at 48/67. Both capability sets had zero substitutions. D049 records the evidence and the remaining country-ranking gap. The reviewer alone releases API-path changes after checking deployment prerequisites.
3. **Redesign acceptance checks still failing:** contrast on analysis pages; `/network/release` and Explore-to-Table load 1.9–2.5 s (limit 2 s); first recorded-demo node 1.33–1.41 s (limit 1 s); Enter on citation opens Papers; Paths/Compare/Caveats drop focus on close; clipped phone text; intermittent `explore-mode` (1024 px) and `focus-labels`.
4. **Prompt files need separate approval to commit.**
5. **Production model:** OpenRouter `qwen/qwen3.5-9b` exceeds course ≤9B limit (D043); course evidence stays on Qwen3.5-4B.
6. **M5 & M6:** arXiv endorsement/submission, paper, slides, video, Q&A, Zenodo transfer.

## Local run notes

R22b passed `make test-browser` on the trial contract and `uv run pytest -q` and `make test-quick` after the revert. The local model is back to two 8,192-token slots. See [test commands](../apps/research-explorer/README.md).
