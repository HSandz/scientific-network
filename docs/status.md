# Current status

**Updated:** 2026-11-28 ([WORK-2026-11-28-001](work-log/2026-11-28-001-chat-first-phase-7.md))
**Deadlines:** Track A report submitted 11 Nov 2026 (v4 frozen). Final exam (D042) due 20 Dec 2026.

## Phase checklist

- [x] **Frozen v4 release (D040):** `release-d3c788c3114a` in `neo4j-five-year` (Bolt 7689); unchanged.
- [x] **Enrichment & K1 model selection (E1–E4):** `enriched-cb371912e308` (graph v3) in `neo4j-enriched` (Bolt 7690). Team decision (2026-11-26): keep **Qwen3.5-4B**; Qwen3.5-9B is a parameter-scale reference only.
- [x] **Network analysis & GraphRAG (S1–S3, K2–K3):** `analysis-final-exam-v2`, `rag-v1` (228 reports), `qa-eval-v1` (69 test questions, final, unchanged), `k1-answer`; all figures AI-assessed.
- [x] **Local close-out & licences:** fallbacks, warm-up, re-cached demos, MIT + CC BY 4.0.
- [x] **Graph-first Explorer + Navigator merge:** single unified app (`/` enriched graph default + `?graph=v4|enriched` switch, persistent Ask drawer with canvas walk highlight, 1,680 px analysis tabs, Trends+Pulse, declarative copy). Checks on 2026-11-27: `pytest` 796 passed / 1 skipped, backend 30/30 + 9/9 integration, Navigator Playwright 8/8 (`7690` + live LLM), v4 + contracts 54/54 (`7689`, 17 baselines regenerated), build passed.
- [ ] **Chat-first redesign** ([brief](prompts/navigator-chat-first-redesign.md), [mock-ups](design/chat-first/README.md)): Phases 0–7 done (stale-API guards; visual system, shell, routes; one conversation; canvas that follows the answer; Explore mode; analysis tabs; phone conversation, preview strip and canvas sheet). Phase 8, acceptance and the finish report not started. Latest checks: `7690` pytest 796/1 skipped, backend 69/9 skipped, contracts 17/17, phone 10/10, analysis pages 9/9, Explore 7/7, canvas 7/7, conversation 16/16, Navigator 9/9, guards 5/5; `7689` all 46 v4 browser tests pass in behaviour (5 fail only with screenshot comparison; saved images are stale) and backend 78/78. No real phone or Safari tried.
- [ ] **GitHub data release & deployment:** [`data-v1` draft](https://github.com/HSandz/scientific-network/releases/tag/untagged-f27c9b6883ddafe2147c) publish pending; hosted Navigator awaits approval.
- [ ] **Final deliverables (M5–M6):** arXiv report, slides, demo fallback video, Q&A sheet.

## Open items and next step

0. **Redesign Phase 8** (tests, v4 screenshot baselines with causes), then acceptance.
1. **Decide on organization attribution:** Ask's tools and the benchmark reference queries count papers through `AFFILIATED_WITH`→`AUTHORED`, not the per-paper triples. Frozen scores unchanged; disclosed in the app and README.
2. **Hosted SLM & deployment:** approve hosting ([plan](../ops/azure/navigator-deployment.md)); include the organization index in the artifact bundle and keep the fallback for real paths.
3. **M5 & M6:** arXiv endorsement/submission, paper, slides, video, Q&A; publish `data-v1` after team review.

## Local run notes

Run Navigator Playwright (`EXPLORER_NEO4J_URI=bolt://127.0.0.1:7690`) and v4 Playwright (`7689`) separately due to host ~12 GB RAM. Avoid port `5173` (used by vCraft); pass `PLAYWRIGHT_UI_PORT=5175`.
