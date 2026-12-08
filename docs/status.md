# Current status

**Updated** 2026-12-08 ([WORK-2026-12-06-003](work-log/2026-12-06-003-ask-improvement.md))
**Deadlines:** Track A report submitted 11 Nov 2026 (v4 frozen). Final exam (D042) due 20 Dec 2026.

## Phase checklist

- [x] **Frozen v4 release (D040):** `release-d3c788c3114a` in `neo4j-five-year` (Bolt 7689); unchanged.
- [x] **Enrichment & K1 model selection (E1–E4):** `enriched-cb371912e308` (graph v3) in `neo4j-enriched` (Bolt 7690); course model **Qwen3.5-4B**.
- [x] **Network analysis & GraphRAG (S1–S3, K2–K3):** `analysis-final-exam-v2`, `rag-v1`, `qa-eval-v1` (69 test questions, final, bound to commit `36f0a65`).
- [x] **Local close-out, licences, graph-first app merge.**
- [x] **Production Navigator (D043):** Azure + Cloudflare Pages serve `aefcd60` lineage with hosted Qwen3.5-9B (production-only exception). D044 was pushed; live site not tested by Claude for it.
- [x] **Ask correctness (D046), local:** per-paper attribution, whole-population counts, answers from rows, evidence graphs, follow-ups. Quick, browser, live and v4 tiers passed; pytest 859/1 skipped.
- [x] **One general Ask loop (D047), local:** one tool-use loop, one checked writer and one result contract replace the per-question pipelines. Quick, browser and live tiers passed; v4 tier not run.
- [ ] **D049 Ask improvement:** Reviewer-pushed `main` is at `04b1461` (R17). On `ask-w5`, R18 adopted the global writer fix (2/27 fallbacks, 1.000 whole-corpus coverage, 12.803 s median, 48/67 dev structural). W7 remains open. Ask local search uses `rag-v1`.
- [ ] **D046 + D047 release:** not pushed, not deployed. Needs a coordinated operator release ([steps, section 5](../ops/azure/navigator-deployment.md)): runtime contract changed, index v2 and `demo-cache-v3.json` needed.
- [ ] **Chat-first redesign** ([brief](prompts/navigator-chat-first-redesign.md)): some 29 Nov acceptance checks still fail (item 3).
- [x] **GitHub data release:** [`data-v1`](https://github.com/HSandz/scientific-network/releases/tag/data-v1) is public.
- [ ] **Zenodo data deposit:** [draft](https://zenodo.org/uploads/24746940) has manifest and reserved DOI; archive transfer pending.
- [ ] **Final deliverables (M5–M6):** arXiv report, slides, demo fallback video, Q&A sheet.

## Open items and next step

1. **Ask improvement (`ask-w5`, D049):** R18 closed with Part A accepted. Both W7 attempts reached 10/18 follow-ups on the frozen dialogue suite and were reverted under the 90% rule. The next step is reviewer handoff. W8 requires separate approval for the single QA test run, demo cache v4 and the paid OpenRouter 9B regression.
2. **D046 + D047 release:** production still reports broader org counts (840 top org, 576/paper). Pushing `main` triggers an API build the VM should refuse to activate.
3. **Redesign acceptance checks still failing:** contrast on analysis pages; `/network/release` and Explore-to-Table load 1.9–2.5 s (limit 2 s); first recorded-demo node 1.33–1.41 s (limit 1 s); Enter on citation opens Papers; Paths/Compare/Caveats drop focus on close; clipped phone text; intermittent `explore-mode` (1024 px) and `focus-labels`.
4. **Prompt files need separate approval to commit.**
5. **Production model:** OpenRouter `qwen/qwen3.5-9b` exceeds course ≤9B limit (D043); course evidence stays on Qwen3.5-4B.
6. **M5 & M6:** arXiv endorsement/submission, paper, slides, video, Q&A, Zenodo transfer.

## Local run notes

Test with `make test-quick`, `test-browser`, `test-live` or `test-v4` (D045; [commands](../apps/research-explorer/README.md)). Start containers yourself; run 7689 apart from 7690 and the model (~12 GB RAM). Build affiliation index v2 first (root README).
