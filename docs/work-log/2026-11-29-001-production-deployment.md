# WORK-2026-11-29-001 — Repository review and production deployment

| Field | Value |
| --- | --- |
| Status | completed |
| Recorded | 2026-11-29T18:29+07:00; completed 2026-11-29T18:53+07:00 (Asia/Bangkok) |
| Work performed | 2026-11-29 |
| Contributor | Codex (GPT-6) |
| Related task | User-requested review and production deployment; WORK-2026-11-28-004 |
| Git state | Started main at 299b0b8 (26 commits ahead); pushed tested runtime aefcd60; close-out documentation pushed separately. Pre-existing documentation/CSV edits and four untracked prompts preserved. |

## Objective

Understand requirements, implementation and progress, then deploy Navigator to the existing Azure VM and Cloudflare Pages project with frozen v4 preserved and rollback available.

## Changes and findings

- Read AGENTS.md, status, latest log, D042 requirements/specification and deployment code. Review: [production-review-2026-11-29.md](../../reports/final-exam/production-review-2026-11-29.md).
- Fixed the missing Python package in the API image (also the cause of recent CI failures), locked CPU NLP/igraph dependencies, Navigator mounts/selectors and the organization paper index. Mounted cached MiniLM checkpoint `1110a243fdf4706b3f48f1d95db1a4f5529b4d41` read-only/offline; no model download at startup.
- Exported the stopped enriched source, restarted it for checks, restored into a NEW Azure volume, and matched full graph fingerprints/schema before cutover. Application graph `enriched-cb371912e308`: 50,144 nodes / 242,048 relationships; technical RAG records excluded. Dump and artifact hashes are in the receipt.
- User approved OpenRouter using `OPENROUTER_API_KEY`, then Qwen3.5-9B as a **production-only exception** (D043). Qwen3.5-4B was absent from the live catalog. About exposes the runtime and exception; removed inaccurate local/4B frontend labels. Frozen model-selection evidence, scores and cached answers unchanged.
- Activated at 18:45:40+07:00, preserving Caddy identity and the old v4 production volume, image, artifacts and exact protected config. Automatic CI then activated `scientific-network-api:sha-aefcd60d24e4fef87997fc6c8b7acc1867b5b672`; all 169 shipped source files match that commit.
- Existing Pages project/URL preserved. Source deployment `486df2fc` succeeded; close-out documents trigger an unchanged-code Pages build. No draft data release publication or separate Plan & Report Site change.

## Verification

| Command/check | Outcome |
| --- | --- |
| `uv sync --locked --group dev --extra analysis --extra report`; `uv run pytest -q` | Exit 0: 796 passed / 1 skipped after local 7690 started. Initial stopped-DB run: 795 / 2 skipped. |
| `PYTHONPATH=apps/research-explorer:src uv run pytest apps/research-explorer/backend/tests/{test_unit,test_production,test_navigator_api}.py -q` | Exit 0: 37 passed. |
| `uv run pytest tests/test_navigator_artifacts.py tests/test_azure_deployment.py -q` | Exit 0: 20 passed, including rollback failure injection. |
| `npm run build`; `npx playwright test -c playwright.contracts.config.ts` | Exit 0: build passed with existing chunk warning; 29 contracts passed. |
| `uv run research-network validate --input tests/fixtures/synthetic_graph.json`; locked requirements diff; `bash -n ops/azure/scripts/*.sh` | Exit 0. |
| `compare-inventories.py source-inventory.json production-enriched-restored-v2.json` | Exit 0: all 14 fields, full typed-property fingerprints, schema and indexes matched. |
| Candidate/public `smoke-api.py --require-explorer-analytics --base-url .../api` | Exit 0: public 29/29; all artifact hashes passed; both graph inventories verified. |
| Public Navigator/SSE/browser probes | Endpoints, seven recorded demos, cached SSE, hosted calls and organization paper evidence passed; profile has 15 `paper_affiliation` paper rows. Nine routes and recorded-answer/walk browser flow passed; zero page errors/failed API requests. Desktop/phone screenshots inspected. |
| GitHub Actions for aefcd60 | Offline checks 46258869377, frontend 46258869389, Azure build/deploy 46258869441 all succeeded; VM receipt confirms actual activation. |

Failures retained: first image build lacked the CPU PyTorch index (fixed); temporary 384 MiB Java fingerprint scan exhausted heap (isolated retry with 1,500 MiB succeeded); first canary comparison timed out during the exhaustive scan (full retry afterward passed). Two probes used a wrong response key/dock-only button; corrected probes passed without product changes. Local dependency extras and stopped-service state were restored; unrelated services untouched.

Artifacts: [public receipt](../reference/navigator-production-deployment-2026-11-29.json); raw logs, manifests, dump, private inventories and screenshots under ignored `reports/runs/WORK-2026-11-29-001/`. Secrets remain protected on the VM and never enter Git or this record.

## Decisions

[D043](../decisions.md#d043--production-navigator-model-exception-and-deployment-2026-11-29): authorized production deployment and explicit hosted-model exception; no graph semantics or frozen evaluation changes.

## Open issues and limitations

- The production 9.65B model exceeds the course ≤9B limit. Qwen3.5-4B remains the selected course model. No hosted-model accuracy evaluation is claimed: one GNN count question returned no data; another live question traversed 50 neighbors but found no qualifying growth rows.
- Historical acceptance failures (contrast, phone focus/clipping, dialog focus, timing) and Ask attribution/reasoning issues remain. Full acceptance matrix, real phone, Safari and screen reader were not rerun/tested.
- Four prompts remain untracked; data-v1 stays draft. Final report/arXiv, slides, fallback video and Q&A sheet remain open. No v4 report/database/audit artifact was rebuilt or edited.

## Next step

Resolve the known Ask attribution/reasoning and accessibility acceptance items in docs/status.md, then complete M5–M6. Preserve frozen scores; evaluate the hosted model separately if new quality claims are needed.

## Corrections

2026-11-29T18:54+07:00: added the already verified source dump SHA-256 to the public receipt; deployment results and graph fingerprints unchanged.

2026-11-29T18:58+07:00: corrected the Azure operations overview's historical “prepared, not deployed” wording and runtime summary to match the verified Navigator deployment.
