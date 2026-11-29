# WORK-2026-11-29-001 — Repository review and production deployment

| Field | Value |
| --- | --- |
| Status | in_progress |
| Recorded | 2026-11-29T18:29+07:00 (Asia/Bangkok) |
| Work performed | 2026-11-29 |
| Contributor | Codex (GPT-6) |
| Related task | User-requested requirements/code/progress review and production deployment; WORK-2026-11-28-004 |
| Git state | main at 299b0b8, 26 commits ahead of origin/main; pre-existing documentation/report CSV edits and four untracked prompt files preserved |

## Objective

Review current requirements, implementation and progress, then deploy the authorized current application to the existing Azure/Cloudflare production services while preserving frozen v4 artifacts and rollback paths.

## Changes and findings

- Read AGENTS.md, status and latest work log in order, then final-exam requirements/specification and Azure deployment documentation.
- Current deployment plan needs an enriched database, runtime dependencies, Navigator artifact mount and organization affiliation index; the existing Compose still runs the v4-only API.
- Latest acceptance record contains unresolved contrast, focus, clipping, timing and generated-answer errors; historical checks are not current validation.
- User selected OpenRouter using existing OPENROUTER_API_KEY, then explicitly approved Qwen3.5-9B as a production-only exception after the live catalog showed no Qwen3.5-4B endpoint (D043). Tiny authenticated provider smoke passed; selected course model and frozen evaluations unchanged.
- Initial checks: pytest 795 passed / 2 skipped (local 7690 stopped), backend 36 passed, production frontend build passed, contracts 29 passed.
- Fixed deployment packaging: include Python source and CPU runtime dependencies, Navigator read-only mounts and environment selectors, organization affiliation index, offline cached embedding model. First image build failed because pip lacked the CPU PyTorch index; corrected and rebuilding.
- Exported enriched Neo4j dump SHA-256 dcc310cff46b59c80b2960d3f72217c90112d43d689cbc08fa40c847132e25d7. Fresh source inventory: 66,688 physical nodes including 16,544 RAG records, 242,048 relationships; application graph is 50,144 nodes. Full fingerprint recorded in ignored run artifacts.

## Verification

In progress; exact current checks and production identities will be recorded before close-out.

## Decisions

No new graph semantics or scientific evaluation decisions.

## Open issues and limitations

Production access, artifact completeness and deployment compatibility under inspection. Do not push before runtime readiness and CI compatibility are established.

## Next step

Inspect live Azure/Cloudflare configuration and build/test a complete immutable Navigator runtime bundle.

## Corrections

None.
