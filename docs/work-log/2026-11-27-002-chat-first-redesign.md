# WORK-2026-11-27-002 — Chat-first Explorer redesign

| Field | Value |
| --- | --- |
| Status | partial |
| Recorded | 2026-11-27 +07:00 (Asia/Bangkok) |
| Work performed | 2026-11-27 |
| Contributor | Agent (Claude Code, Claude Sonnet 5.5) |
| Related task | WORK-2026-11-27-001 |
| Git state | Branch `main`, base `a0471dd`; unrelated uncommitted report CSVs, `docs/README.md` and untracked `docs/prompts/` files left untouched |

## Objective

Make the conversation the centre of the Explorer, with a canvas that follows each answer
live, per `docs/prompts/navigator-chat-first-redesign.md`. This iteration: Phase 0
(stale or failed API made visible) and Phase 1 (design reference), then stop for approval.

## Changes and findings

- **Walk error, root cause.** The API on 8000 ran without `--reload` on pre-merge code, whose
  node detail accepted only the ten v4 predicates (cause as reviewed in the brief; the code
  at `a0471dd` already accepts all of them). Confirmed in code: `main.py` mapped every
  `ValueError`, including Pydantic `ValidationError`, to a 400 carrying its text.
- **Phase 0 (`92952a0`):** response-model failures return a generic 500 and are logged;
  `/api/health` reports `api_build`; the frontend shows a dismissable stale-API notice;
  enriched support is resolved from health and summary together, with a canvas warning on
  disagreement; inspector, profile, table and canvas errors are short, raw detail goes to the
  console; the table gained a missing error state. Canvas 422 messages are kept because they
  are written instructions.
- **`api_build` choice:** a hash of `backend/` and `src/scientific_network/rag/` sources,
  computed at API import and by Vite (`frontend/scripts/api-build.mjs`). A git commit would
  flag frontend-only commits; a hand-bumped version is easy to forget. A deployed API image
  must contain both directories, otherwise it reports an empty id and the notice shows
  (`ops/azure/Dockerfile.api` copies only `backend/` today; not changed).
- **Phase 1:** static design reference in [`docs/design/chat-first/`](../design/chat-first/README.md),
  with proposed tokens, data captured read-only from the enriched graph and cached demo-01,
  and six decisions awaiting user approval. Cached demos have at most two steps, so the
  running mock-up shows step 2 of 2, not 2 of 3.

## Verification

| Command/check | Outcome and exit code | Evidence/artifact |
| --- | --- | --- |
| `uv run pytest -q` | passed: 796 passed, 1 skipped | this session |
| `pytest backend/tests/{test_api_guards,test_unit,test_navigator_api}.py` | passed: 36 | includes Python/Node build-hash match |
| `pytest backend/tests/test_enriched_node_detail.py` (7690) | passed: 26 (8 labels, 18 relations) | read-only |
| `npm run build` | passed | after the last frontend source change |
| Playwright `api-guards.spec.ts` + `navigator.spec.ts` (7690, API 8001, UI 5175, live LLM) | passed: 13 | |
| v4 Playwright, contracts, v4 backend integration (7689) | **not run** | `neo4j-five-year` was not running; one assertion in `reproducibility.spec.ts` changed and is unverified |
| Mock-up screenshots, 1440×900 and 390×844, light and dark | 22 PNGs, no page errors or horizontal overflow | `reports/runs/WORK-2026-11-27-002/design/` (ignored) |
| Token text contrast, computed from hex values | at least 4.5:1 on all three surfaces, both themes | mock-up tokens only |

## Decisions

None recorded in `docs/decisions.md`; design decisions are pending approval.

## Open issues and limitations

- Phase 2 onward waits for approval of the mock-ups, as the brief requires.
- The user's API on 8000 is still the old process (its health has no `api_build`). It was not
  touched and needs a restart.
- The Phase 0 notices use the current styles; Phase 2 restyles them.

## Next step

On approval of `docs/design/chat-first/` (with answers to its six decisions), start Phase 2:
tokens, header and routing. Run the v4 suites on 7689 no later than Phase 8.

## Corrections

None.
