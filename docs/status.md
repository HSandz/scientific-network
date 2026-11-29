# Current status

**Updated:** 2026-11-29 ([WORK-2026-11-29-004](work-log/2026-11-29-004-tiered-tests.md): test tiers, local only)
**Deadlines:** Track A report submitted 11 Nov 2026 (v4 frozen). Final exam (D042) due 20 Dec 2026.

## Phase checklist

- [x] **Frozen v4 release (D040):** `release-d3c788c3114a` in `neo4j-five-year` (Bolt 7689); unchanged.
- [x] **Enrichment & K1 model selection (E1–E4):** `enriched-cb371912e308` (graph v3) in `neo4j-enriched` (Bolt 7690). Team decision (2026-11-26): keep **Qwen3.5-4B**; Qwen3.5-9B is a parameter-scale reference only.
- [x] **Network analysis & GraphRAG (S1–S3, K2–K3):** `analysis-final-exam-v2`, `rag-v1` (228 reports), `qa-eval-v1` (69 test questions, final, unchanged), `k1-answer`; all figures AI-assessed.
- [x] **Local close-out & licences:** fallbacks, warm-up, re-cached demos, MIT + CC BY 4.0.
- [x] **Graph-first Explorer + Navigator merge:** single unified app (`/` enriched graph default + `?graph=v4|enriched` switch, persistent Ask drawer with canvas walk highlight, 1,680 px analysis tabs, Trends+Pulse, declarative copy). Checks on 2026-11-27: `pytest` 796 passed / 1 skipped, backend 30/30 + 9/9 integration, Navigator Playwright 8/8 (`7690` + live LLM), v4 + contracts 54/54 (`7689`, 17 baselines regenerated), build passed.
- [ ] **Chat-first redesign** ([brief](prompts/navigator-chat-first-redesign.md), [mock-ups](design/chat-first/README.md)): built and the 28 Nov review items fixed; acceptance run on 29 Nov, **not all checks passed** (open item 0). Passed: v4 counts, dashboard load, live one-second check, `/` and Esc, pytest 796/1 skipped, backend 71/9 skipped (`7690`) and 53/27 skipped (`7689`), Navigator browser 86/86, v4 browser 50/50 (12 baselines regenerated), contracts 29/29, build. No real phone, Safari or screen reader tried.
- [x] **Production Navigator (D043):** existing Azure + Cloudflare Pages now serve enriched graph and chat-first app (`aefcd60`); 29 public API checks, Navigator/SSE and 9 browser routes passed. OpenRouter Qwen3.5-9B is a user-approved production-only exception.
- [ ] **Ask conversation (D044):** canvas follows new questions, model scope check, one-question history, 50K-token limit; pushed by Codex ([WORK-003](work-log/2026-11-29-003-push-ask-conversation.md)); its GitHub deploy run succeeded, live site not tested by Claude. Open issues below. Later runs on this code: enriched browser 94/94, live 1/1, v4 50/50, contracts 29/29.
- [ ] **GitHub data release:** [`data-v1` draft](https://github.com/HSandz/scientific-network/releases/tag/untagged-f27c9b6883ddafe2147c) publish pending team review.
- [ ] **Final deliverables (M5–M6):** arXiv report, slides, demo fallback video, Q&A sheet.

## Open items and next step

**Ask conversation, open in the pushed code** (detail in [WORK-002](work-log/2026-11-29-002-chat-history-and-token-limit.md)):
- Stop leaves running model calls uncounted (a stopped global question added about 1.1K of 8.5K–10.8K). The limit is browser-reported, not cost protection.
- Follow-up rewrites failed 5/34 and changed 1/40 complete questions, on cases written and tuned by the agent. One Vietnamese reply is garbled.
- `explore-mode` overview at 1024 px failed twice, then passed three later runs (cause unknown). Claude has not tried the prompts on Qwen3.5-9B.
- Two live answers failed the app's own check; not compared with the earlier build.

0. **Failed acceptance checks, not yet fixed** (evidence in the work log):
   - Contrast: heatmap labels `10956`/`101` (1.62 dark, 3.02 light), dimmed bar values, dark axis titles, one-topic heatmap, one organization matrix cell. Organization and Paper dots look alike.
   - Phone: the bottom tab bar hides focused rows; some text and tables are clipped (also one 1920 list).
   - Load: `/network/release` and Explore then Table take 1.9–2.5 s (limit 2 s).
   - Recorded demo: first walk node 1.33–1.41 s after the first step (limit 1 s; required replay delays total 1.25 s).
   - Citations highlight nodes, but Enter opens Papers. Paths, Compare and Caveats also drop focus on close.
1. **Ask answer error, needs a dated decision:** for "How is Megvii connected to Zhejiang University through shared papers?" the live answer swapped organization IDs (gave Megvii's to Zhejiang, Peking's to Megvii) and called a two-step path "a single shared paper", yet showed "Every number is checked" (the check covers numbers only). Output quoted in the work log; generator and cached answers unchanged.
2. **Decide on the four untracked `docs/prompts/` files:** until committed, the brief link above is broken on GitHub.
3. **Decide on organization attribution:** Ask's tools and the benchmark reference queries count papers through `AFFILIATED_WITH`→`AUTHORED`, not the per-paper triples. Frozen scores unchanged; disclosed in the app and README.
4. **Production model:** OpenRouter `qwen/qwen3.5-9b` is live by D043 exception (9.65B, exceeds course limit). Qwen3.5-4B and frozen scores remain the course evidence. Live calls work but sampled answers still show retrieval/reasoning limitations; no new accuracy claim.
5. **M5 & M6:** arXiv endorsement/submission, paper, slides, video, Q&A; publish `data-v1` after team review.

## Local run notes

Test with `make test-quick`, `test-browser`, `test-live` or `test-v4` (D045; [commands](../apps/research-explorer/README.md)). Start containers yourself; run 7689 apart from 7690 and the model (~12 GB RAM). Restart any API started before D044. The test changes are not pushed; pushing them redeploys the API.
