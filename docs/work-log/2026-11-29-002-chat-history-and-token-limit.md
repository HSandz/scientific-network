# WORK-2026-11-29-002 — Ask conversation: graph refresh, off-topic replies, history, 50K limit

| Field | Value |
| --- | --- |
| Status | partial: built and tested locally; one browser test fails, some suites not rerun, not deployed |
| Recorded | 2026-11-29 (Asia/Bangkok, +07:00) |
| Work performed | 2026-11-29 |
| Contributor | Claude Code (Claude Sonnet 5.5) |
| Related task | [WORK-2026-11-28-004](2026-11-28-004-chat-first-fixups.md), [WORK-2026-11-29-001](2026-11-29-001-production-deployment.md) |
| Git state | `main`, base `f621da6`; unrelated edits to `docs/README.md` and report CSVs and four untracked prompt files left alone; nothing pushed |

## Objective

A new question in the same conversation must update the canvas; unrelated messages must not get
research answers (decided by a language model, not rules); add a very small conversation history
and a 50K-token limit per conversation. No deployment, data change or re-caching. The user asked
to stop tuning and rerun only affected suites.

## Changes and findings

- **Canvas bug:** a follow-up, candidate or kind-choice click selected the new answer, then
  bubbled to the old answer and selected it again. Those buttons are now ignored by it.
- **Off-topic, history, limit:** [D044](../decisions.md) and
  `src/scientific_network/rag/conversation.py`. The app also shows "Read as: …" with "Ask exactly
  what I typed", a token meter, and a full-conversation state. `stream_ask` is unchanged;
  `llm.py` now reports the tokens of a rejected JSON call.
- **History depth:** with three earlier questions, a live "and in 2023?" after "How many papers
  use BERT?" was rewritten from a question three turns back. With one, it reads correctly.
- **Tokens (local 4B):** 27 development and demo questions without the new calls: median 3,470,
  maximum 10,022 (global). A live global follow-up with them used 10,814. The new calls cost about
  330 (scope), 390 (rewrite) and 250 (reply). At about 4.2K, 10 questions are accepted before the
  limit; at 10.8K, 4 (arithmetic, not a run).
- Rewrite prompt variants were compared on my own cases; tuning stopped at the user's request.

## Verification

Evidence is under `reports/runs/WORK-2026-11-29-002/` (ignored). No `qa-eval-v1` test question
was run; neither database was written to. "Final" means the final frontend source and a restarted
API with the final backend (a trailing blank line was removed afterwards).

| Check | Outcome |
| --- | --- |
| `uv run pytest -q` (final) | 811 passed, 1 skipped |
| App backend tests, v4 URI at default with 7689 stopped (final) | 78 passed, 9 skipped (need 7689). A first run with the v4 URI set to 7690 failed the v4 inventory test: wrong database |
| `tsc --noEmit`; `npm run build` (final frontend) | pass; chunk-size warning |
| `research-network schema` | exit 0 |
| Playwright, final: `api-guards`, `navigator` (live Ask), `phone`, `analysis-pages` | 5/5, 9/9, 10/10, 12/12 |
| Playwright, final frontend but API from before the one-question history change | `walk-canvas` 13/13, `conversation` 16/16, `node-card` 14/14, `explore-mode` **6/7 in both runs**, `chat-memory` 9/9 and 27/27 over three repeats |
| Four canvas tests with the fix removed | all 4 failed |
| Earlier failures in these runs | Nine suites back to back hit the API rate limit (13 responses with 429): `api-guards` 0/5. One `api-guards` test then failed on a stale API. A new test sent before the last answer finished and a stale text assertion failed; both tests corrected |
| Scope check, live | 96/96 labelled messages; 20 development, 7 demo and 31 suggested follow-up questions accepted (prompt unchanged since) |
| Rewrite, live, final | follow-ups 29/34 (mixed-topic 4/4), standalone 11/11, complete questions unchanged 39/40 |
| Reported tokens against the client's call log, live | 6/6 equal (before the history-depth change; metering unchanged) |
| One live browser conversation, final | canvas follows a clicked follow-up; "hello" has no plan, check or graph; "and in 2023?" read correctly; no page errors; no sideways scroll at 390 px |
| 15 off-topic replies, read by me | in scope and in the message's language; the Vietnamese reply to "cảm ơn nhé" is garbled |

**Not run:** the v4 browser suite (needs 7689; shared Ask files changed), the contracts suite and
the 9 backend tests needing 7689. After the user asked for affected suites only, `walk-canvas`,
`conversation`, `node-card`, `explore-mode` and `chat-memory` were not rerun on the restarted API.

## Decisions

[D044](../decisions.md): app-only layer, `mode: "chat"` response, one earlier question, 50K total
tokens with a 12K reserve, counted in the browser.

## Open issues and limitations

1. **Stop undercounts.** A stopped global question added about 1.1K to the count in the live run;
   a completed one has used 8.5K–10.8K. Calls still running are not reported (the server may
   finish them), so repeated stops can pass 50K.
2. **The limit is not cost protection.** The browser reports the total, a new conversation starts
   at zero, and the 12K reserve is a margin over few global measurements, not a bound.
3. **Rewrites can be wrong:** 5 of 34 follow-ups failed (comparing with a named organization,
   "the second dataset", "who uses the third one", "just IJCAI please" dropping the subject, "it"
   read as a listed result), and 1 of 40 complete questions gained "in robotics papers". Only the
   previous question is known. "Ask exactly what I typed" is the way out.
4. **Scores are optimistic:** I wrote the cases and chose the prompts and history shape after
   seeing results. No set written by anyone else has been tried.
5. **`explore-mode` overview at 1024 px fails** (one node without a label), twice. It passed on
   29 November before the production commits and this change. Cause not established; not compared
   with `f621da6`; I did not edit Explore components, but `ask.css` changed.
6. In the live token check, two answers failed the app's own check (diffusion-model datasets, which
   fell back to "Could not compose a faithful answer", and a global IJCAI 2022 answer). The
   pipeline code is unchanged; not compared with the earlier build.
7. The Vietnamese thanks reply above is garbled.
8. Not deployed. Production would add paid calls; Qwen3.5-9B on OpenRouter is untested here.
   Restart any API started before this change.

## Next step

The user decides on open issue 1 and whether to deploy. Before deploying: find the cause of the
`explore-mode` failure, run the skipped suites, and try the prompts on the production model.

## Corrections

None.
