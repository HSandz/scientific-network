# Current status

**Updated** 2026-12-06 ([WORK-2026-12-06-003](work-log/2026-12-06-003-ask-improvement.md))
**Deadlines:** Track A report submitted 11 Nov 2026 (v4 frozen). Final exam (D042) due 20 Dec 2026.

## Phase checklist

- [x] **Frozen v4 release (D040):** `release-d3c788c3114a` in `neo4j-five-year` (Bolt 7689); unchanged.
- [x] **Enrichment & K1 model selection (E1–E4):** `enriched-cb371912e308` (graph v3) in `neo4j-enriched` (Bolt 7690); course model **Qwen3.5-4B**.
- [x] **Network analysis & GraphRAG (S1–S3, K2–K3):** `analysis-final-exam-v2`, `rag-v1`, `qa-eval-v1` (69 test questions, final, bound to commit `36f0a65`).
- [x] **Local close-out, licences, graph-first app merge.**
- [x] **Production Navigator (D043):** Azure + Cloudflare Pages serve `aefcd60` lineage with hosted Qwen3.5-9B (production-only exception). D044 was pushed; live site not tested by Claude for it.
- [x] **Ask correctness (D046), local:** per-paper attribution, whole-population counts, answers from rows, evidence graphs, follow-ups. Quick, browser, live and v4 tiers passed; pytest 859/1 skipped.
- [x] **One general Ask loop (D047), local:** one tool-use loop, one checked writer and one result contract replace the per-question pipelines. Quick, browser and live tiers passed (873 Python tests, 2 skipped; 96 browser tests); v4 tier not run.
- [ ] **D049 Ask improvement:** W0 is complete. The unchanged application passed 111 of 201 dev turns and 8 of 40 blind held-out turns on the structural checks. W1 evidence views are next.
- [ ] **D046 + D047 release:** not pushed, not deployed. Needs a coordinated operator release ([steps, section 5](../ops/azure/navigator-deployment.md)): the runtime contract changed, and index v2 and `demo-cache-v3.json` must be in a new artifact bundle.
- [ ] **Chat-first redesign** ([brief](prompts/navigator-chat-first-redesign.md)): some 29 Nov acceptance checks still fail (item 3).
- [x] **GitHub data release:** [`data-v1`](https://github.com/HSandz/scientific-network/releases/tag/data-v1) is public. The corrected archive passed the redaction scan, fresh Neo4j import and anonymous download checks.
- [ ] **Zenodo data deposit:** [draft](https://zenodo.org/uploads/24746940) has the verified manifest and a reserved DOI. The archive still needs uploading.
- [ ] **Final deliverables (M5–M6):** arXiv report, slides, demo fallback video, Q&A sheet.

## Open items and next step

1. **Next: decide on the D046 + D047 release.** Production still reports the broader organization counts (840 for the top organization; per-paper: 576). The new prompts are untested on Qwen3.5-9B, and tokens per question roughly tripled on the local model. Pushing `main` triggers an API build that the VM should refuse to activate; check how Pages publishes before pushing.
2. **Ask improvement:** implement evidence views and start D049 after the [W0 measurement checkpoint](work-log/2026-12-06-003-ask-improvement.md). The [approved plan](final-exam/ask-improvement-plan.md) sets the order. The [audit](final-exam/ask-audit-2026-12-06.md) recorded 25 of 53 correct and complete single answers (AI-assessed), four contradictory views and 43% of edges inside one layout column.
   Earlier **Ask limits** (full list in the work log): the 4B model sometimes picks the wrong tool or grouping, asks again on "show more", or writes a weak summary that the lexical checks cannot catch; broad questions took up to 40 s and 17K tokens; Stop leaves running model calls uncounted (D044).
3. **Still failing from the redesign acceptance run:** contrast on analysis pages; `/network/release` and Explore-to-Table load of 1.9–2.5 s (limit 2 s); first recorded-demo node after 1.33–1.41 s (limit 1 s); Enter on a citation opens Papers; Paths, Compare and Caveats drop focus on close. Some clipped phone text. The tab bar no longer covers focused rows. `explore-mode` at 1024 px and `focus-labels` have each failed intermittently.
4. **Decide on the four untracked `docs/prompts/` files** (the brief link above is broken on GitHub until committed) and the untracked WORK-003 entry.
5. **Production model:** OpenRouter `qwen/qwen3.5-9b` exceeds the course ≤9B limit (D043). Course evidence stays on Qwen3.5-4B and frozen scores.
6. **M5 & M6:** arXiv endorsement/submission, paper, slides, video, Q&A. Finish the Zenodo archive transfer and verify the version DOI after publication.

## Local run notes

Test with `make test-quick`, `test-browser`, `test-live` or `test-v4` (D045; [commands](../apps/research-explorer/README.md)). Start containers yourself; run 7689 apart from 7690 and the model (~12 GB RAM). Build affiliation index v2 first (root README).
