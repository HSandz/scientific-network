# WORK-2026-12-05-001 — Local environment setup on native Ubuntu

| Field | Value |
| --- | --- |
| Status | partial |
| Recorded | 2026-12-05 16:06 +07:00 (Asia/Bangkok) |
| Work performed | 2026-12-05 |
| Contributor | Claude (Claude Code, Sonnet 5.5) |
| Related task | None |
| Git state | `main` at `dcae706`; pre-existing modified and untracked files left as they were |

## Objective

Set up the local development environment for this repository on this machine.

## Changes and findings

- `uv sync --locked --group dev --extra analysis --extra report --extra api --extra nlp`
  created `.venv` (Python 3.12.16). `npm ci` installed the frontend packages, and
  `npx playwright install chromium` put the test browser under `~/.cache/ms-playwright`.
- Local data is present: the v4 graph (hash matches the content freeze), enriched
  graph v3, `rag-v1` vectors and affiliation index v2. `.env` keys are set.
- Not set up: the user is not in the `docker` group, so containers and volumes
  could not be inspected or started. `~/models/gguf` does not exist, and there is
  no Hugging Face cache for the embedding model.
- npm reported one moderate-severity advisory and an unapproved `esbuild`
  install script; the build passed. Neither was changed.
- 14 tracked CSVs that were already modified differ only in line endings; left as is.

## Verification

| Command/check | Outcome and exit code | Evidence/artifact |
| --- | --- | --- |
| `make test-quick` | passed, exit 0: 875 passed/3 skipped; backend 54 passed/36 skipped; CLI, build and 32 contracts passed | `reports/runs/tests/` |
| `sha256sum data/processed/release-graph-v4/graph.json` | passed: `6f665a94…ea59c90` | `reports/release-v4/content-freeze-v4.json` |
| `browser`, `live`, `v4` tiers | not run: need Docker, and `live` needs the model | |

## Decisions

None.

## Open issues and limitations

Docker access, Neo4j loading, the local language model and the embedding model
download remain. Neo4j and the app were not started.

## Next step

User adds themselves to the `docker` group and logs in again; then start
`neo4j-enriched`, load graph v3 and run `make test-browser`.

## Corrections

### 2026-12-05 continuation (same session, user asked to continue)

This supersedes the open issues and next step above. Status stays partial.

- Added `san` to the `docker` group (`pkexec usermod -aG docker san`).
- Started `neo4j-enriched` (7690) and `neo4j-five-year` (7689) on new, empty volumes.
- Loaded graph v3 `enriched-cb371912e308` and frozen v4 `release-d3c788c3114a`; both
  commands exit 0. Receipts: `reports/runs/WORK-2026-12-05-001/` (ignored).
- Downloaded the pinned Qwen3.5-4B Q4_K_M to `~/models/gguf/` (SHA-256 OK), pulled the
  pinned llama.cpp image and the unpinned-revision `all-MiniLM-L6-v2` used by the app.
- Port 8080 belongs to an unrelated container, so the model runs on 8081.

| Command/check | Outcome |
| --- | --- |
| `ops/llm/smoke_test.py --base-url http://127.0.0.1:8081` | passed (`all_pass: true`) |
| `make test-browser` | failed, exit 2: backend 81 passed/9 skipped, RAG tools 2 passed; 96 browser tests did not launch, `/usr/bin/google-chrome` missing |
| `make test-v4` | failed, exit 2: backend 9 passed; 50 browser tests did not launch, same cause |
| API on 8000 (enriched, model 8081), `/api/health` and one `/api/ask` | health ok, 50,144 nodes / 242,048 edges; live answer `answered`, faithfulness check passed; accuracy not assessed |
| `make test-live` | not run: runner expects the model on 8080, and Chrome is missing |

Open: install Google Chrome (system-wide, user's decision), then rerun `test-browser`
and `test-v4`; free port 8080 before `test-live`. The app was stopped after the check;
the two Neo4j containers and `sn-llm` were left running.

### 2026-12-05 second continuation (user asked for Chrome and another test port)

Status stays partial: three v4 screenshot tests fail.

- Installed Google Chrome 158.0.8127.107 system-wide from Google's `.deb` (`pkexec apt-get`).
- The `live` tier now defaults to model port 8081, with `LLM_PORT` as override. Changed
  `apps/research-explorer/scripts/run_tests.py`, `frontend/tests/navigator.spec.ts` (it has
  its own skip probe), `tests/test_test_tiers.py` and the app README. The app's own default
  stays 8080. Not committed.

| Command/check | Outcome |
| --- | --- |
| `make test-quick` | passed: 876 passed/2 skipped; backend 54/36 skipped; CLI, build, 32 contracts |
| `make test-browser` | passed: backend 81/9 skipped, RAG tools 2, 96 browser tests |
| `make test-live` (model on 8081) | passed: 1 browser test |
| `make test-v4` | failed, exit 2: backend 9 passed; 47 browser tests passed, 3 failed |
| `run_tests.py v4 --only visual focus-labels --workers 1` | same 3 failures, identical pixel counts |

The three failures are screenshot comparisons. `graph-overview`: the view shows 110 nodes and
another layout; the baseline shows 108 nodes (170 edges in both). `hover-neighborhood`: not
inspected beyond its diff image. `analytics-sectors-390-dark`: heading capitalisation and tab
strip differ from the baseline. Cause not established; baselines were not updated. WORK-2026-11-29-005
records the v4 tier passing on another setup, and WORK-2026-11-30-001 did not run it.

## Next step (current)

Find why the v4 heterogeneous view returns 110 nodes here, before deciding whether any
baseline should be regenerated.


### 2026-12-09 commit of the port change

The port change listed above as "Not committed" was committed on 2026-12-09 on
updated `main` (after the `feature/s3-network-core` merge), at the user's
request. Rerun then: `make test-quick` passed (5/5; 1,024 passed, 2 skipped;
backend 58 passed, 36 skipped; 51 contracts) and `make test-live` passed with
the model on 8081 (1 browser test). Browser and v4 tiers not rerun. The status
and v4 screenshot findings above are unchanged.
