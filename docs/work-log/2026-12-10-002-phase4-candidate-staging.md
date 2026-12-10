# WORK-2026-12-10-002 — Phase 4 candidate staging

| Field | Value |
| --- | --- |
| Status | completed |
| Recorded | 2026-12-10 01:30 +07:00 (Asia/Bangkok) |
| Finalized | 2026-12-10 02:05 +07:00 (Asia/Bangkok) |
| Contributor | Codex |
| Related task | User-authorized Phase 4 |
| Git state | `f69bc3f`, with pre-existing Phase 1–3, documentation and slide edits |

## Objective

Prepare versioned candidate-bound sources, evidence, coursework analysis and retrieval, then verify an isolated local deployment.

## Changes and findings

- Built the local text, accepted-work, provenance, evidence and affiliation packages. All 19 ineligible papers use official titles only. The extraction checks used the original eligible title variants and offsets where required.
- Completed the declared S1 sweep and produced the candidate coursework package with the verified Phase 3 S2 and S3 results. The original S1 stage took 1,267.8 seconds and peaked at 1,446 MiB.
- Generated deterministic entity and community summaries and real local MiniLM vectors. Added a candidate-only runtime profile and kept production defaults. The candidate uses no deployed answer provider or historical evaluation.
- Imported the candidate with the existing loaders on a verified empty loopback staging database. Application records and vectors matched exactly. The API, preview and dedicated container are stopped. The staging volumes remain available.
- The initial source pass rejected timezone representations of the same retrieval instant. The corrected comparison passed. Analysis packaging normalized a descriptive YAML key and used the exact cached historical public member after the current exporter generated different bytes. The frontend initially failed type checking on an optional field. The corrected frontend passed and the v2 bundle pins it.

## Verification

| Check | Outcome |
| --- | --- |
| `research-network final-analysis smallworld` and `quality.phase4_analysis` | Exit 0. All 120 null replicates and all three fits, plus evolution and figures. The N2 numeric replay matched exactly. |
| `quality.phase4_sources`, `quality.phase4_rag`, `quality.phase4_bundle` | Exit 0. Nine source and five deterministic retrieval outputs replayed byte-identically. Nine MiniLM vectors reproduced within tolerance. Final bundle verified. |
| `uv run --locked pytest -q -rs -k 'not live_neo4j_tools_integration'` | 1,068 passed, one skip and one deselection. Existing igraph DAG warning. |
| `uv run --locked pytest -q -rs apps/research-explorer/backend/tests` | 59 passed, 36 skipped because legacy local Neo4j was unavailable. |
| `quality.phase4_staging import`, `ops/staging/verify-phase4.py`, TypeScript, Vite and browser smoke | Passed against the exact candidate. The staged API rejected an index version mismatch. The browser rendered candidate metadata and hid frozen evaluation results. |
| Protected inventory, production health and `git diff --check` | Protected graph and previous phase bytes matched. Read-only production health verified the original enriched version. No commit, push, upload or deployment. |

All commands, bindings, limitations and exact local paths are in the [Phase 4 report](../../reports/data-quality-phase4-v1/data-quality-report.md) and [preservation receipt](../../reports/data-quality-phase4-v1/preservation-receipt.json).

## Decision and next step

[D055](../decisions.md#d055--candidate-release-preparation-and-local-staging-2026-12-10) covers the local candidate. Restart the saved staging instance for independent review against the v2 manifest. Candidate semantic evaluation and model-generated answers remain unavailable in this profile. Promotion requires separate approval.

## Corrections

**2026-12-10, Phase 4.1.** Independent review found that the initial 10-second stop forced exit 137 with OOM false. The reviewer restarted the same container, confirmed persistence of all application and index label counts, Amii’s sector and graph version, and used a 60-second stop. Phase 4.1 independently verified exit 0, OOM false, the Neo4j shutdown marker, retained volumes and closed ports. The stop action now targets the verified container ID with 60 seconds. [Phase 4.1 work log](2026-12-10-003-phase4-review.md) · [Final-state receipt](../../reports/runs/WORK-2026-12-10-002/staging-final-state.json)
