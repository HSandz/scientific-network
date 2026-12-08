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
- [x] **D049 Ask improvement evidence:** `ask-w5` records W8 against reviewer-pushed `main` at `fc7ef31`. R19 closed W7 at 16/18 follow-ups with a failed dev gate. Ask local search uses `rag-v1`.
- [ ] **D046 + D047 + D049 release:** R21 needs coordinated API and Pages activation with affiliation index v2 and the new demo cache ([operator steps, section 5](../ops/azure/navigator-deployment.md)). Review the 9B gate failures first.
- [ ] **Chat-first redesign** ([brief](prompts/navigator-chat-first-redesign.md)): some 29 Nov acceptance checks still fail (item 3).
- [x] **GitHub data release:** [`data-v1`](https://github.com/HSandz/scientific-network/releases/tag/data-v1) is public.
- [ ] **Zenodo data deposit:** [draft](https://zenodo.org/uploads/24746940) has manifest and reserved DOI; archive transfer pending.
- [ ] **Final deliverables (M5–M6):** arXiv report, slides, demo fallback video, Q&A sheet.

## Open items and next step

1. **Ask evidence (`ask-w5`, D049):** 9B recorded 47/67 dev, with 7 writer fallbacks and one lost tool trace. The local holdout was 12/40. Ask v2's frozen course test scored 0.4405 factual overall on 54 factual items, against v1's 0.4273. Hop-3 score fell to 0.2030 from 0.6466.
2. **R21 operator release:** the verified export has 53.47 MB of payloads, including `rag-v1`, affiliation index v2 and demo cache v4. Stage v4 at the frozen cache loader's lookup name and update the bundle manifest before smoke testing. Production still reports broader organization counts (840 top org, 576/paper). The VM should refuse automatic activation until the reviewed artifact contract is installed.
3. **Redesign acceptance checks still failing:** contrast on analysis pages; `/network/release` and Explore-to-Table load 1.9–2.5 s (limit 2 s); first recorded-demo node 1.33–1.41 s (limit 1 s); Enter on citation opens Papers; Paths/Compare/Caveats drop focus on close; clipped phone text; intermittent `explore-mode` (1024 px) and `focus-labels`.
4. **Prompt files need separate approval to commit.**
5. **Production model:** OpenRouter `qwen/qwen3.5-9b` exceeds course ≤9B limit (D043); course evidence stays on Qwen3.5-4B.
6. **M5 & M6:** arXiv endorsement/submission, paper, slides, video, Q&A, Zenodo transfer.

## Local run notes

R20 passed `make test-quick`, `make test-browser` and `make test-live`. The live test used the local port setup. The model is restored to two 8,192-token slots. See [test commands](../apps/research-explorer/README.md).
