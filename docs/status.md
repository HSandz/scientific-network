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
- [ ] **D049 Ask improvement:** W2 accepted 7 Dec on `main` (`a4a3375`, 47/67 structural ×3 on `dev-v1.1`, 85% row-kind). R11 (`ask-w4` at `ec524e7`) passed all structural and writer gates (`47/67` ×3, `4,010` median tokens, `25.37%` writer share, `0` misattributed/false-claims/list-coverage failures, `1.49%` fallbacks), but AI-assessed prose evaluation scored 28/53 and 27/53 vs `r9/final` (40/53, 39/53); W4 is marked **not accepted** pending reviewer decision before W5.
- [ ] **D046 + D047 release:** not pushed, not deployed. Needs a coordinated operator release ([steps, section 5](../ops/azure/navigator-deployment.md)): runtime contract changed, index v2 and `demo-cache-v3.json` needed.
- [ ] **Chat-first redesign** ([brief](prompts/navigator-chat-first-redesign.md)): some 29 Nov acceptance checks still fail (item 3).
- [x] **GitHub data release:** [`data-v1`](https://github.com/HSandz/scientific-network/releases/tag/data-v1) is public.
- [ ] **Zenodo data deposit:** [draft](https://zenodo.org/uploads/24746940) has manifest and reserved DOI; archive transfer pending.
- [ ] **Final deliverables (M5–M6):** arXiv report, slides, demo fallback video, Q&A sheet.

## Open items and next step

1. **Next is R11 review on `ask-w4` (`ec524e7`):** decide on W4 disposition (revert vs fixing 4B lead-placeholder mapping and adding `papers_by_year` to `profile`/`trend` items), then move to W5 `rag-v2`. Open W2 cases remain unchanged (`conv-B-2`, `conv-D-3`, `rank-org-2`, `informal-1`, `edge-3`, `conv-A-4`, `collab-3`, `cite-2`, `conv-C-1`).
2. **D046 + D047 release:** production still reports broader org counts (840 top org, 576/paper). Pushing `main` triggers an API build the VM should refuse to activate.
3. **Redesign acceptance checks still failing:** contrast on analysis pages; `/network/release` and Explore-to-Table load 1.9–2.5 s (limit 2 s); first recorded-demo node 1.33–1.41 s (limit 1 s); Enter on citation opens Papers; Paths/Compare/Caveats drop focus on close; clipped phone text; intermittent `explore-mode` (1024 px) and `focus-labels`.
4. **Prompt files need separate approval to commit.**
5. **Production model:** OpenRouter `qwen/qwen3.5-9b` exceeds course ≤9B limit (D043); course evidence stays on Qwen3.5-4B.
6. **M5 & M6:** arXiv endorsement/submission, paper, slides, video, Q&A, Zenodo transfer.

## Local run notes

Test with `make test-quick`, `test-browser`, `test-live` or `test-v4` (D045; [commands](../apps/research-explorer/README.md)). Start containers yourself; run 7689 apart from 7690 and the model (~12 GB RAM). Build affiliation index v2 first (root README).
