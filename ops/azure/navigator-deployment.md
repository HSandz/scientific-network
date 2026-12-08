# Research Trend Navigator — Azure VM & Hosted SLM Deployment Preparation (D042 / M4)

> [!IMPORTANT]
> **2026-11-29: deployed and live-verified (D043).** User selected OpenRouter via `OPENROUTER_API_KEY`, then explicitly approved `qwen/qwen3.5-9b` as a production-only exception because Qwen3.5-4B is unavailable in the live catalog. Its 9.65B total parameters exceed the course limit; Qwen3.5-4B remains the selected course model, and existing benchmark scores are unchanged. See [WORK-2026-11-29-001](../../docs/work-log/2026-11-29-001-production-deployment.md) for the actual outcome.

## 1. Architecture on the Existing Azure VM + Cloudflare Pages

Preserves the single-VM budget architecture (existing Ubuntu 24.04.5 LTS VM: 2 vCPU, 3.8 GiB RAM, 4 GiB swap) without adding a second database or GPU instance:

1. **Frontend (Cloudflare Pages)**: Build `apps/research-explorer/frontend` with `VITE_API_BASE_URL` pointing to `https://scientific-network-api.eastasia.cloudapp.azure.com/api` (same security/CSP headers as v4 Explorer, exposing all Navigator tabs alongside Explorer).
2. **Single Neo4j Community 5.26.12 Container (`enriched-cb371912e308`)**: Load `enriched-cb371912e308` (contains both the frozen v4 `release-d3c788c3114a` subgraph and the D042 enrichment layer — **no second Neo4j container required**; memory footprint stays inside the VM's 2 GiB Neo4j limit).
3. **Immutable Navigator Artifact Bundle (Read-Only Mount)**: Built locally via:
   ```bash
   uv run python ops/azure/scripts/prepare-navigator-artifacts.py \
     --root . \
     --output /tmp/navigator-artifacts-v1
   ```
   Packages `vectors.sqlite` (~27 MB CPU SQLite vector index), `analysis-v2/*.json`, `rag-v1/*.json` (reports, entity descriptions, cached scripted demos, **excluding full-abstract `chunks.json`**), `enrichment-v3/*.json`, `enrichment-v1/cooccurrence.json`, `qa-eval-v1/results.json`, and `configs/rag-v1.yaml` with SHA-256 `manifest.json`.
4. **Hosted OpenAI-Compatible SLM (≤9B) + Graceful Cached-Demo Fallback**:
   `apps/research-explorer/backend/config.py` reads optional env vars so switching LLM providers needs zero code changes:
   - `EXPLORER_LLM_BASE_URL` (e.g., `https://openrouter.ai/api/v1`)
   - `EXPLORER_LLM_MODEL` (`qwen/qwen3.5-9b` for D043 production only)
   - `EXPLORER_LLM_PROVIDER` (e.g., `openrouter`)
   - `EXPLORER_LLM_API_KEY_ENV` (name of env var holding the API key, e.g. `OPENROUTER_API_KEY` — stored only in VM `.env` `chmod 0600`, never echoed in API responses)
   - **Fallback behavior**: If the hosted LLM endpoint is unconfigured, unreachable, or fails with `LLMError`, `/api/ask` (both JSON and SSE) automatically serves the cached scripted demos (`fallback_reason="llm_unavailable_served_cached_demo"`) and returns a structured HTTP 200 `status="llm_unavailable"` notice for custom uncached questions.

## 2. Hosted SLM Provider Options & Cost Estimates (Verification Required Before Signup)

For an interactive course demo / marking traffic (~500–2,000 Ask queries; ~2,500–4,000 prompt tokens + ~500 completion tokens per multi-hop Ask query ≈ 1.5M–8M input tokens and 0.25M–1M output tokens total over Dec 2026):

| Option | Endpoint / Setup | Approx Pricing (verify current pricing before signup) | Estimated Monthly Demo Cost (500–2k queries) | Tradeoff |
| --- | --- | --- | --- | --- |
| **Option A: Cached-demo mode only (`$0`)** | Leave `EXPLORER_LLM_BASE_URL` unset or point to disabled endpoint; keep `Use demo cache` enabled | **$0** | **$0** | Zero ongoing spend & sub-second cached Ask demos; custom uncached Ask questions return graceful `llm_unavailable` |
| **Option B: Serverless OpenAI-compatible small Qwen endpoint** (e.g., OpenRouter / DeepInfra / Together / Fireworks serverless API when ≤9B Qwen3/3.5 tier is hosted) | `EXPLORER_LLM_BASE_URL` + `EXPLORER_LLM_API_KEY_ENV` | ~\$0.05–\$0.20 / 1M tokens (verify exact model availability & rates) | ~**\$0.10 – \$2.00 total** | Pay-per-token, zero idle GPU cost; requires confirming exact ≤9B Qwen3.5-4B model availability at chosen provider |
| **Option C: Hugging Face Inference Endpoints (dedicated T4 / L4 GPU)** | Dedicated OpenAI-compatible vLLM/llama.cpp container for `Qwen/Qwen3.5-4B` | ~\$0.50–\$0.80 / hr while running | ~\$5–\$20 if scaled to zero when idle; \$360+/mo if left 24/7 | Exact pinned GGUF/HF checkpoint match, higher idle cost unless paused outside demo |

## 3. Deployment Checklist (authorized 29 November)

1. Export immutable v4+Navigator artifact directories with `prepare-artifacts.py` and `prepare-navigator-artifacts.py` and verify `manifest.json` hashes + absence of `chunks.json`.
2. Build production API image (`ops/azure/scripts/build-image.sh <tag>`) including `src/scientific_network/rag/` dependencies (and `sentence-transformers` CPU weights or precomputed query embedder check) and transfer to VM via `docker save | gzip -1 | ssh azure_scientific-network 'sudo -n docker load'`.
3. Create Neo4j 5.26.12 dump of `enriched-cb371912e308` (`neo4j-admin database dump`) and restore into an unused production volume on VM, keeping the frozen v4 `neo4j-five-year` backup intact outside VM.
4. Set VM `/opt/scientific-network/ops/azure/.env` (`chmod 0600`) with new production Neo4j password + `EXPLORER_LLM_*` vars + `EXPLORER_NAVIGATOR_ARTIFACT_DIR`.
> **Packaging correction (2026-11-29):** the exporter now requires and hashes the organization index, and Compose sets `EXPLORER_AFFILIATION_INDEX_PATH`. The API image includes the Python package and locked CPU NLP/igraph dependencies. The existing cached MiniLM encoder is mounted read-only with offline loading; no model download occurs at startup. Cloudflare Pages must preserve SPA fallback for real paths.

5. Run read-only API health + Navigator smoke checks (`/api/trends`, `/api/groups`, `/api/communities`, `/api/network-science`, `/api/about-data`, `/api/ask/demos`), then build & deploy frontend to Cloudflare Pages.

## 4. Operator rollout and rollback (29 November)

The immutable selectors are stored only in the VM's protected environment file.
The coordinated release first used `navigator-20261129-aefcd60`; automatic delivery then activated the image `sha-aefcd60d24e4fef87997fc6c8b7acc1867b5b672`. Runtime inputs are Navigator artifacts at
`/opt/scientific-network/navigator-artifacts/20261129-v1`, offline MiniLM
checkpoint `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`, and the NEW volume
`scientific-network-production-neo4j-data-enriched-20261129-v1`.

Before cutover: compare the full restored graph fingerprint/schema to the fresh
local source, check the canary API on loopback against the restored database, and
retain exact old Compose, `.env`, CI approval and verification scripts in a
mode-0700 operator backup. The fingerprint scan needs a larger **temporary** Java
heap than the serving workload because it sorts vector-bearing RAG records; the
first 384 MiB attempt failed, and its result must not be treated as verification.

Stop only the temporary verifier and production API/Neo4j during cutover; preserve
Caddy and its certificate volumes. Activate the candidate environment and reviewed
Compose, start the new Neo4j volume and API, then require artifact hashes, health,
v4 and enriched inventories, Explorer smoke, Navigator endpoints, organization
papers, cached answers, live OpenRouter answers and SSE. On any failed gate,
restore the exact saved Compose/environment/scripts and restart API/Neo4j on the
old v4 volume. Never remove either database volume.

Only after these gates pass, update the root-owned CI contract approval for the
reviewed configuration, push `main`, and verify both GitHub Actions and the
existing Pages project's exact production commit. This push does not publish the
`data-v1` draft, change the course report Site, or change frozen evaluations.

## 5. Ask v2 release (D046, D047 and D049)

This needs a **coordinated operator release**. `backend/config.py` is part of the runtime-contract
fingerprint, so after a push the build runs and activation stops at `Artifact contract changed`.
That is intended; do not edit the fingerprint file list to get round it.

1. Build the v2 index from the unchanged release graph
   (`build_affiliation_index.py --output data/processed/navigator-affiliations-v2/index.json.gz`).
   Expect 56,273 observations and 2,047 organizations.
2. Export into a **new** artifact directory with `prepare-navigator-artifacts.py --activate-demo-cache-v4`.
   The bundle must hold `navigator-affiliations-v2/` and v4 bytes at the frozen
   `rag-v1/demo-cache-v3.json` lookup name, and no `chunks.json`. No graph
   or vector store changes, so the database volume stays as it is.
3. Back up the VM's Compose file, `.env`, `.ci-approval.json` and verification scripts, as in
   section 4. Install the new `compose.yaml` and point `EXPLORER_NAVIGATOR_ARTIFACT_DIR` at the new
   directory. Set `EXPLORER_LLM_PROVIDER_ORDER=primeintellect/flex` and
   `EXPLORER_LLM_SERVICE_TIER=flex` on the VM. OpenRouter must use `qwen/qwen3.5-9b` and
   sends the pinned endpoint with fallback disabled. `verify.sh` expects the v2 path.
4. After reviewing the diff to the contract files, move the old approval aside and run
   `install-ci-vm.sh` from the released commit, then re-run the deploy workflow.
5. Smoke test, a few calls only (production uses a paid model): "Which organization has the most
   publications?" should give Chinese Academy of Sciences with **576** (not 840); the follow-up
   "Which papers did it publish in 2024?" should list that organization's papers; "How many IJCAI
   2023 papers use reinforcement learning?" gives **12**; one Vietnamese ranking; one cached demo;
   one unrelated message. Treat a wrong or rejected tool call, or an answer replaced by rows on most of these,
   as a release blocker. These counts were measured on the local course model and graph. Expect
   several model calls per question: on the local model, tokens per question roughly tripled.
6. Roll back by restoring the saved Compose, `.env`, approval and scripts and the previous image.

**Pages and API should ship together.** D047 results describe their own tables, charts and graphs.
The new pages show saved results of the earlier shape with generic tables, no chart and possibly no
graph. How the earlier pages draw new results was not tested. Release the API and pages in one window
and start a new conversation to smoke test. If the API is rolled back while a browser holds answers
from the new one, follow-ups can be refused (HTTP 422) until a new conversation is started.

R21 activated Ask v2 on 8 December 2026. See the
[production receipt](../../docs/reference/navigator-ask-v2-production-2026-12-08.json).
