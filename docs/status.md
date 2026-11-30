# Current status

**Updated:** 2026-11-30 ([WORK-2026-11-30-002](work-log/2026-11-30-002-s3-network-core.md): S3 network core, analysis v3, D048; branch `feature/s3-network-core`)
**Deadlines:** Track A report submitted 11 Nov 2026 (v4 frozen). Final exam (D042) due 20 Dec 2026.

## Phase checklist

- [x] **Frozen v4 release (D040):** `release-d3c788c3114a` in `neo4j-five-year` (Bolt 7689); unchanged.
- [x] **Enrichment & K1 model selection (E1–E4):** `enriched-cb371912e308` (graph v3) in `neo4j-enriched` (Bolt 7690); course model **Qwen3.5-4B**.
- [x] **Network analysis & GraphRAG (S1–S3, K2–K3):** `analysis-final-exam-v2`, `rag-v1`, `qa-eval-v1` (69 test questions, final, bound to commit `36f0a65`).
- [x] **Local close-out, licences, graph-first app merge.**
- [x] **Production Navigator (D043):** Azure + Cloudflare Pages serve `aefcd60` lineage with hosted Qwen3.5-9B (production-only exception). D044 was pushed; live site not tested by Claude for it.
- [x] **Ask correctness (D046), local:** per-paper attribution, whole-population counts, answers from rows, evidence graphs, follow-ups. Quick, browser, live and v4 tiers passed; pytest 859/1 skipped.
- [x] **One general Ask loop (D047), local:** one tool-use loop, one checked writer and one result contract replace the per-question pipelines. Quick, browser and live tiers passed (873 Python tests, 2 skipped; 96 browser tests); v4 tier not run.
- [x] **S3 network core, "hạt nhân" (D048), analysis only:** `analysis-final-exam-v3` adds k-core and rich club ([README](../reports/final-exam/analysis-v3/README.md)); not in the app. N1's innermost core is one paper's author list; read the caveat in the work log.
- [ ] **D046 + D047 release:** D046 is live (API and Pages at `bb04a16`, checked 30 Nov). D047 is on `origin/main` (`ea98ae9`) but deployed nowhere. Its runtime-contract fingerprint equals `bb04a16`'s, so **any later push to `main` that changes `src/scientific_network/**` or `apps/research-explorer/backend/**` activates D047 on the API automatically while Pages stays on D046.** D047 index v2 and `demo-cache-v3.json` need a new artifact bundle ([steps, section 5](../ops/azure/navigator-deployment.md)).
- [ ] **Chat-first redesign** ([brief](prompts/navigator-chat-first-redesign.md)): some 29 Nov acceptance checks still fail (item 3).
- [ ] **GitHub data release:** [`data-v1` draft](https://github.com/HSandz/scientific-network/releases/tag/untagged-f27c9b6883ddafe2147c) pending team review.
- [ ] **Final deliverables (M5–M6):** arXiv report, slides, demo fallback video, Q&A sheet.

## Open items and next step

1. **Next: decide how the core reaches the app, and the D047 release.** Do not merge `feature/s3-network-core` to `main` before that: the merge deploys D047. Production shows the broader organization counts for D046 (840 for the top organization; per-paper: 576). The D047 prompts are untested on Qwen3.5-9B and tokens per question roughly tripled on the local model. Pages does not publish from a push as far as seen (`ea98ae9` was not published); how it is published is unverified.
2. **Ask limits** (full list in the work log): the 4B model sometimes picks the wrong tool or grouping, asks again on "show more", or writes a weak summary that the lexical checks cannot catch; broad questions took up to 40 s and 17K tokens; Stop leaves running model calls uncounted (D044).
3. **Still failing from the redesign acceptance run:** contrast on analysis pages; `/network/release` and Explore-to-Table load of 1.9–2.5 s (limit 2 s); first recorded-demo node after 1.33–1.41 s (limit 1 s); Enter on a citation opens Papers; Paths, Compare and Caveats drop focus on close. Some clipped phone text. The tab bar no longer covers focused rows. `explore-mode` at 1024 px and `focus-labels` have each failed intermittently.
4. **Decide on the four untracked `docs/prompts/` files** (the brief link above is broken on GitHub until committed) and the untracked WORK-003 entry.
5. **Production model:** OpenRouter `qwen/qwen3.5-9b` exceeds the course ≤9B limit (D043). Course evidence stays on Qwen3.5-4B and frozen scores.
6. **M5 & M6:** arXiv endorsement/submission, paper, slides, video, Q&A; publish `data-v1` after review.

## Local run notes

Test with `make test-quick`, `test-browser`, `test-live` or `test-v4` (D045; [commands](../apps/research-explorer/README.md)). Start containers yourself; run 7689 apart from 7690 and the model (~12 GB RAM). Build affiliation index v2 first (root README).
