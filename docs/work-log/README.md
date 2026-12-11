# Work log and session handoff

Read [current status](../status.md) first, then the latest relevant entries below.
The journal records completed and incomplete work for both teammates and future
agent sessions. It complements [the roadmap](../roadmap.md) and
[decision register](../decisions.md).

## Work history

- [WORK-2026-12-11-003 — Commit and push Phase 5 results and slide assets](2026-12-11-003-commit-phase5-and-slide-outputs.md): committed and pushed the completed Phase 5 Main and topic verification outputs, evaluation code, and final-exam slide assets in separate commits; recorded targeted verification and exclusions.

- [WORK-2026-12-11-002 — Phase 5 topic verification recovery](2026-12-11-002-phase5-topic-retry.md): recovered 17 schema/offset failures and completed all 297 accepted topic-assignment reviews with verified receipts and result hashes.

- [WORK-2026-12-11-001 — Phase 5 topic assignment verification](2026-12-11-001-phase5-topic-verification.md): built and launched the isolated three-reviewer topic verification run for 99 frozen graph assignments.

- [WORK-2026-12-10-010 — Transparent Navigator icon](2026-12-10-010-transparent-navigator-icon.md): removed the dark matte from the shared PNG and verified it in the deck and compiled app.

- [WORK-2026-12-10-009 — Revised slides and Navigator icon](2026-12-10-009-slide-revision-and-app-icon.md): applied existing art to the latest 51-slide export and verified a shared Sunburst mark for the slides and app header and favicon.

- [WORK-2026-12-10-008 — Sunburst artwork for the final-exam deck](2026-12-10-008-slide-sunburst-art.md): generated and embedded a cover and four workflow icons, verified the separate 49-slide HTML and decoded all three QR links.

- [WORK-2026-12-10-007 — Slide artwork review](2026-12-10-007-slide-art-review.md): reviewed 49 slides and prepared a Sunburst brief for the cover and four workflow icons.

- [WORK-2026-12-10-006 — Phase 5.2 evaluation evidence and weighted scoring preparation](2026-12-10-006-phase5-evidence-and-weighted-scoring.md): v3 two-level evidence preparation (328/350 HTTP requests), occurrence-level & design-weighted paper scoring, future contract validators, byte-identical replay, 1,162 offline tests passing; `evaluation_status=NOT_STARTED`.

- [WORK-2026-12-10-005 — Phase 5.1 preparation review](2026-12-10-005-phase5-preparation-review.md): v2 blind packets, corrected taxonomy/metrics, unchanged samples, byte-identical replay; evaluation remains NOT_STARTED.

- [WORK-2026-12-10-004 — Phase 5.1 data quality evaluation framework (preparation only)](2026-12-10-004-phase5-evaluation-framework.md): protocol, reconciled scorecard, probability sample freeze (527 claims, 100 papers, 30 pilot), unlabeled packets, metric engine, byte-identical replay, 1,151 offline tests passing; `evaluation_status=NOT_STARTED`.

- [WORK-2026-12-10-003 — Phase 4.1 staging and evidence provenance](2026-12-10-003-phase4-review.md): graceful stop, verified final state, and literal span audit tied to the existing candidate.

- [WORK-2026-12-10-002 — Phase 4 candidate staging](2026-12-10-002-phase4-candidate-staging.md): full S1, candidate sources and retrieval, and verified isolated staging.
- [WORK-2026-12-10-001 — Phase 3 offline candidate](2026-12-10-001-phase3-offline-candidate.md): completed offline; both graphs validated, all replay checks passed, ready for independent review.
- [WORK-2026-12-09-003 — Corrective data-quality audit](2026-12-09-003-corrective-data-quality.md): Phase 2.1 candidate decisions for affiliation and sector, frozen-observation manifest, and replay receipts.

- [WORK-2026-12-09-002 — Deterministic data recovery Phase 2](2026-12-09-002-deterministic-recovery.md): offline candidate, preservation checks and independent replay.
- [WORK-2026-12-09-001 — Deterministic data quality Phase 1](2026-12-09-001-deterministic-data-quality.md): offline matching candidate, full official-position ledger and venue/year coverage audit.
- [WORK-2026-12-07-001 — Ask W0/W1 review](2026-12-07-001-ask-w1-review.md): completed; held-out suite has 18 unpassable cases (`is_core`) and full-range year expectations; W1's 0-edge result partly reflects a 1 px metric and a 1.25 px nudge; declared answer steps overridden by recency.
- [WORK-2026-12-06-003 — Ask improvement implementation](2026-12-06-003-ask-improvement.md) tracks W0–W8. R15's guided retriever led offline. Its retry prose pool awaits Codex workspace credits, and Ask uses `rag-v1`.
- [WORK-2026-12-06-002 — Ask improvement plan](2026-12-06-002-ask-improvement-plan.md): completed; [detailed plan](../final-exam/ask-improvement-plan.md) with workstreams W0–W8, targets and order of work; proposal for D049, no code changed.
- [WORK-2026-12-06-001 — Ask audit](2026-12-06-001-ask-audit.md): completed; 67 live turns on Qwen3.5-4B, render models and screenshots; 19 defects with causes and a prioritized proposal in [the audit](../final-exam/ask-audit-2026-12-06.md). No code changed.
- [WORK-2026-12-05-001 — Local environment setup](2026-12-05-001-local-environment-setup.md): partial; environment set up and the live test port moved to 8081; quick, browser and live tiers passed, 3 of 50 v4 screenshot tests fail (cause not established).

- [WORK-2026-12-02-001 — Research Trend Navigator public data release](2026-12-02-001-public-data-release.md): corrected redaction and import, verified the archive on fresh Neo4j and published GitHub `data-v1`. The Zenodo draft and reserved DOI are ready for the archive transfer.
- [WORK-2026-11-30-002 — S3 network core (k-core, rich club), analysis v3](2026-11-30-002-s3-network-core.md): complete on branch `feature/s3-network-core`; `cores` stage on N1 and N2, `analysis-final-exam-v3` reproduces v2 (floating-point noise and exact ties only), NetworkX agrees on every core number; N1's innermost core is a single paper's author list in both variants; not in the app; D050.

- [WORK-2026-11-30-001 — One general agent loop for Ask](2026-11-30-001-ask-agent-loop.md): complete locally; one bounded tool-use loop, one checked writer and one result contract replace the per-question pipelines (D047); quick, browser and live tiers passed, v4 not run; small-model planning limits remain and cost per question rose; not pushed or deployed.

- [WORK-2026-11-29-005 — Ask correctness, evidence graph and stabilization](2026-11-29-005-ask-stabilization.md): complete locally; per-paper attribution, whole-population counts, answers written from rows, evidence graphs, follow-ups and acceptance tests (D046); quick, browser, live and v4 tiers passed; production model untested with the new prompts; not pushed or deployed.

- [WORK-2026-11-29-004 — Faster tiered tests, no rate-limit pauses](2026-11-29-004-tiered-tests.md): complete; four test tiers, four browser workers, test-only request limit; browser 94/94 and v4 50/50 twice each; not pushed.

- [WORK-2026-11-29-002 — Ask conversation: graph refresh, off-topic replies, history, 50K limit](2026-11-29-002-chat-history-and-token-limit.md): partial; canvas bug fixed, model scope check, one-question history and 50K-token limit built (D044); pytest 811/1 skipped, Navigator 9/9; `explore-mode` 6/7, v4 and contracts not run; Stop undercounts tokens; not deployed.

- [WORK-2026-11-29-001 — Repository review and production deployment](2026-11-29-001-production-deployment.md): complete; deployment packaging corrected, enriched graph fingerprint-matched and deployed to Azure/Pages; CI, 29 public API checks and 9 browser routes passed; OpenRouter 9B production-only exception D043; known acceptance issues retained.

- [WORK-2026-11-28-004 — Chat-first redesign: review fixes and acceptance pass](2026-11-28-004-chat-first-fixups.md): all seven review items fixed; acceptance run, with failures in clipping, contrast, phone focus, two load times and the recorded-demo one-second check; Navigator 86/86, v4 50/50 after 12 baselines.
- [WORK-2026-11-28-003 — Ask starter questions](2026-11-28-003-ask-starter-questions.md): four starters chosen by what their recorded answer draws; Phase 8 walk-edge test corrected to check demo-07; conversation 16/16, Navigator 9/9, contracts 19/19.
- [WORK-2026-11-28-002 — Chat-first redesign, Phase 8: tests and baselines](2026-11-28-002-chat-first-phase-8.md): added walk-edge, v4 version-control and release-toolbar tests, moved v4 suites to current routes, fixed a phone toolbar layout fault and regenerated all 17 v4 baselines; v4 50/50 and enriched 65/65 browser tests pass.
- [WORK-2026-11-28-001 — Chat-first redesign, Phase 7: phone](2026-11-28-001-chat-first-phase-7.md): full-screen phone conversation, live preview strip and canvas sheet, narrow-width fixes; enriched checks pass and v4 passes in behaviour; no real phone or Safari tried.
- [WORK-2026-11-27-008 — Chat-first redesign, Phase 6](2026-11-27-008-chat-first-phase-6.md): v4 suites run again (one inspector-overlap regression fixed), then one menu per row on the analysis tabs, wider Communities and Organizations layouts and renamed headings; v4 screenshot baselines not regenerated.
- [WORK-2026-11-27-007 — Chat-first redesign, Phase 5](2026-11-27-007-chat-first-phase-5.md): Explore mode (connected labelled overview and its read-only endpoint, one-row toolbar, Enriched | v4 switch, filter panel over the canvas, one status line); explore 7/7, canvas 7/7, conversation 16/16, Navigator 9/9 and guards 5/5 run separately, contracts 17/17, pytest 796 passed / 1 skipped; v4 suites not run.
- [WORK-2026-11-27-006 — Chat-first redesign, Phase 4](2026-11-27-006-chat-first-phase-4.md): the canvas follows the answer (walk view, honest link types, citation linking, inspector card with "Ask about this"); canvas 7/7, conversation 16/16, Navigator 9/9 and guards 5/5 run separately, contracts 17/17, pytest 796 passed / 1 skipped; v4 suites not run.
- [WORK-2026-11-27-005 — Phase 3 web-guidance check](2026-11-27-005-phase-3-web-guidance-check.md): five guides applied to the conversation (input-method Enter, popup focus, latest question on open, Escape on the overlaying dock); conversation 16/16, Navigator + guards 14/14, contracts 17/17, pytest 796 passed / 1 skipped; v4 suites and Safari not run.
- [WORK-2026-11-27-004 — Chat-first redesign, Phase 3](2026-11-27-004-chat-first-phase-3.md): one conversation component on `/` and in a dock, replacing the drawer and old Ask page; runs survive navigation, stop/retry and stream-error faults fixed; pytest 796 passed / 1 skipped, contracts 17/17, Navigator + guards 14/14 and conversation 12/12 (7690); v4 suites not run.
- [WORK-2026-11-27-003 — Chat-first redesign, Phase 2](2026-11-27-003-chat-first-phase-2.md): visual-system tokens (one sans family, theme-aware canvas palette), Ask at `/` and graph at `/explore` with redirects, new header and phone bar; pytest 796 passed / 1 skipped, contracts 17/17, Navigator + guards 14/14 (7690); v4 suites not run.
- [WORK-2026-11-27-002 — Chat-first Explorer redesign](2026-11-27-002-chat-first-redesign.md): partial; stale-API guards committed (`92952a0`), design mock-ups in `docs/design/chat-first/` await user approval.
- [WORK-2026-11-27-001 — Graph-first Explorer and Navigator merge](2026-11-27-001-graph-first-merge.md): merged Navigator into Explorer (`/` enriched graph canvas + `?graph=v4|enriched` toggle, unified full-width header, `1680px` 12-col analysis tabs, Trends+Pulse, sortable Topics table, 3-pane Orgs, live Ask drawer with canvas walk highlighting, declarative copy, 404 recovery); `uv run pytest` 796 passed / 1 skipped, backend 30/30 unit+nav & 9/9 integration, Navigator Playwright 8/8 (`7690` + live LLM `8080`, `87` multi-viewport screens, zero `320px` overflow), v4 + contracts Playwright 54/54 (`7689`, 17 visual baselines regenerated).

- [WORK-2026-11-26-003 — Navigator UI/UX redesign](2026-11-26-003-ui-redesign.md): frontend rebuilt on the approved mockup (new shell, real paths, evidence-first Ask, Pulse/Trends/Topics/Groups/Map/Network/Node/About/Explore); summary-first answer prompts (19 dev questions: faithfulness 0.9474 unchanged); organization paper lists now use affiliation triples; `pytest` 796 passed / 1 skipped, backend 42/42, Navigator 11/11, v4 + contracts 54/54; live Ask 2 of 3 faithful; Ask and benchmark organization attribution left for a user decision.

- [WORK-2026-11-26-002 — Final non-report fixes, user decisions, push & draft data release](2026-11-26-002-final-non-report-fixes-release.md): recorded D042 amendment (keep Qwen3.5-4B, document 50 tracked abstract files, add `LICENSE` MIT and `LICENSE-DATA.md` CC BY 4.0, update `build-data-release.py`); implemented on-demand N4 PPR + lift + RCA fallback and multi-kind subject linking; added startup warm-up (`20.696 s` -> `1.487 s` first event), `rag-global-v3` (`6/12` -> `0/12` map failures), human-readable labels, mode-aware `/api/health`, deterministic entity resolver, and 7 re-cached demos; regenerated 3 local 7689 v4 visual baselines (46/46 pass); verified Navigator (18/18), backend (37/37), `pytest` (793 passed, 1 skipped), and build; pushed `main` and created `data-v1` draft release.
- [WORK-2026-11-26-001 — Non-report close-out](2026-11-26-001-non-report-closeout.md): K1 answer arm on 19 dev questions (4B 0.502, Gemma 0.469, 9B reference 0.634; 9B meets the §6.1 margin, no switch without a team decision); citation labelling split into citations and papers in the result; post-hoc AI-assessed literature-supported precision S2 0.433 vs S4 0.350; v4 Playwright cause found (enriched-backend reuse; baselines from production API), focus label fix, 44/46; no secrets, abstract text in 50 public files; local data-release bundle (57.5 MB, abstracts redacted); README and §9.

- [WORK-2026-11-25-006 — M4: M3 fixes, frozen QA evaluation, UI polish & deploy prep](2026-11-25-006-m4-eval-polish-deploy-prep.md): fixed all 9 M3 review findings on dev/demos (`19/19` dev faithful, `7/7` demos verified); froze `qa-eval-v1` and ran S1–S4 ONCE on 69 kept test questions (`S4` `0.4273` factual overall vs `S1` `0.1242`, `S2` `0.0547`, `S3` `0.1630`; AI-assessed citation validity & 180-item blind global pairwise judging); polished UI tooltips, About benchmark results, load timings `< 1s`, `demo-script-draft.md`, hosted SLM fallback, and Azure deploy prep (`769 passed`, `36/36` backend, `10/10` Navigator & `37/37` v4 Playwright).

- [WORK-2026-11-25-005 — M3: application core](2026-11-25-005-m3-application-core.md): `analysis-final-exam-v2` reviewer fixes; froze `references-v1.jsonl` (69/80 test, 19/20 dev kept); closed 9-tool read-only layer; D042 GraphRAG `rag-v1` (228/233 community reports, 4,316 descriptions, 12,000 chunks, SQLite + Neo4j 3 vector indexes on 7690); multi-hop engine (19/19 dev faithful, 7 cached demos); FastAPI Navigator routes + React/ECharts/SVG pages (`761 passed`, `26` backend passed, `navigator.spec.ts` passed).

- [WORK-2026-11-24-002 — Runtime checkpoint](2026-11-24-002-runtime-checkpoint.md): verified the local runtime changes for the requested Git checkpoint.

- [WORK-2026-11-24-001 — Local LLM server and extraction encoders](2026-11-24-001-local-llm-server.md): llama.cpp CUDA server in Docker (`ops/llm/`), Qwen3.5-4B Q4_K_M pinned and hash-checked, smoke and load tests pass (peak 5.7 of 8.1 GB), thinking mode slow so default off; GLiNER2.5-base and GLiNER-Relex-large in an isolated CUDA env (`ops/extract/`), both run on GPU and CPU (~30 min per corpus on CPU).

- [WORK-2026-11-23-003 — Git checkpoint](2026-11-23-003-git-checkpoint.md): verified the current D042 documentation and separate, incomplete Task2D checkpoint for the requested push.

- [WORK-2026-11-23-002 — Final exam requirements and specification](2026-11-23-002-final-exam-specification.md): rubric, interpretation and traceability; Research Trend Navigator specification; D042; documentation only, awaiting team review.

- [WORK-2026-11-23-001 — Documentation reorganization](2026-11-23-001-docs-reorganization.md): 14 superseded docs and prompts archived with links rewritten, project plan and roadmap split into current and archived history, new docs/root README and decision index, AGENTS.md updated for the post-submission state; 650 tests pass and every receipt-bound file still matches.

- [WORK-2026-11-12-001 — Final repository stabilization](2026-11-12-001-final-stabilization.md): 650 Python tests passed, v4 structural/hash checks passed, two DOI regressions and a local Explorer filter fix; frozen packets and uncommitted Task2D work preserved; lecturer access remains blocked by private repository visibility.

- [WORK-2026-11-11-009 — Final cleanup and LaTeX research report](2026-11-11-009-latex-research-report.md): post-blind fallback and instruction fixes; regenerated frozen human-review pages; 50-page production-v4 report built in `report/latex/build/main.pdf`; team/course placeholders and human validation remain outstanding.

- [WORK-2026-11-11-008 — Final cleanup and submission readiness](2026-11-11-008-final-cleanup-submission-readiness.md): rubric/source-evidence correction, additive flagged diagnostics, 644 passing tests, 28-page clean local package with hash receipt; human judgments and team/course details remain pending.

- [WORK-2026-11-11-007 — Final quality sprint](2026-11-11-007-final-quality-sprint.md): ten-relation Luna audit, optional human packets, coverage/report and Explorer interpretation; preserved graph/sources, local-only checkpoint.

- [WORK-2026-11-11-006 — Task2D pre-review hardening](2026-11-11-006-pre-review-hardening.md): incomplete identity review tooling checkpoint.

- [WORK-2026-11-11-005 — Task2C independent identity validation](2026-11-11-005-identity-independent-validation.md): completed feasible engineering, source packets, three-way sensitivity and experimental Task3 handoff; actual independent human identity judgments remain pending, promotion deferred.

- [WORK-2026-11-11-004 — Task2B identity recovery and evaluation](2026-11-11-004-identity-recovery.md): completed feasible work; seven DOI investigations, complete abstention inventory, bounded recovery, frozen evaluation, reproducible candidate and honest unmeasured semantic accuracy.

- [WORK-2026-11-11-003 — V5 quality audit and identity candidate](2026-11-11-003-quality-v5.md): completed; source quality audit, conservative candidate, deterministic replay, frozen-v4 preservation and honest unmeasured semantic accuracy.

- [WORK-2026-11-11-002 — Explorer focus labels and analytical layouts](2026-11-11-002-explorer-focus-layout.md): interaction-aware canvas labels, section layouts, linked partnerships and regression/production verification.

- [WORK-2026-11-11-001 — Explorer dashboard and graph readability](2026-11-11-001-explorer-dashboard-redesign.md): completed; seven sections, figures, accessible viewport chart lifecycle and progressive graph labels; tested main push/Pages acceptance, unchanged Azure/graph verified.

- [WORK-2026-11-10-013 — Explorer production release](2026-11-10-013-explorer-production-release.md): completed; authorized push, Caddy init recovery, API/immutable analytics activation and idempotent verification, restart and public acceptance; global bookmark menu follow-up; frozen database preserved.

- [WORK-2026-11-10-012 — Explorer final integration](2026-11-10-012-explorer-final-integration.md): completed locally, rollout pending authorization; Caddy reaping, accepted support filters, constrained expansion, complete comparison totals and workspace restoration; 530 repo/32 backend/22 Chromium tests pass, immutable runtime and rollback verified; no push or production mutation.

- [WORK-2026-11-10-011 — Explorer correctness and scientific intelligence](2026-11-10-011-explorer-intelligence.md): partial broad-audit implementation; versioned reproducible views/exports, persistent renderers, frozen analytics and separate deterministic extension; 527 repo tests/1 skip, 25 backend, 16 E2E and five preview suites; local commits only, explicit gaps and no deployment.

- [WORK-2026-11-10-008 — Azure deployment leftover cleanup](2026-11-10-008-azure-leftover-cleanup.md): completed; removed abandoned graph volume, failed images, obsolete settings and duplicate bootstrap; backups preserved; bounded Caddy Go concurrency restored health checks; production checks passed.

- [WORK-2026-11-10-007 — Azure production deployment](2026-11-10-007-azure-production.md): completed; full graph/schema/content equality, HTTPS API and Pages cutover, five live browser suites, bounded runtime, safe swap and off-VM backup/restart recovery passed; original services and migration edits preserved.

- [WORK-2026-11-10-006 — Neo4j AuraDB migration](2026-11-10-006-auradb-migration.md): partial; verified and retained the release-v4 offline dump; local source remains healthy and fingerprint-identical; Aura authentication/empty state verified; one upload rejected with HTTP 422 requiring at least 3 GB disk; next step is an authorized capacity increase.

- [WORK-2026-11-10-005 — Research Explorer usability and graph operations implementation](2026-11-10-005-research-explorer-usability-implementation.md): completed; authoritative effective view state, collision-free neighbor reading and pinning (Warut 7/7 names readable together, dense node list without label wall), explicit Overview/Ego/Path views with Back navigation, reciprocal/parallel edge preservation in multi-edge graphology, responsive layout and header hit targets, accessible drawers/pickers, and unavailable quality fallback; 15 backend tests, 5 Playwright E2E suites, 507 repo tests, design lint 0 FAIL.

- [WORK-2026-11-10-004 — Fresh-session Explorer implementation prompt](2026-11-10-004-explorer-implementation-prompt.md): completed, handoff only; paste-ready prompt covers the combined graph/website plan, `design-taste-frontend`, acceptance checks, preservation boundaries and deliverables; no application changes.

- [WORK-2026-11-10-003 — Graph operations review and improvement plan](2026-11-10-003-graph-operations-review-plan.md): completed, review/planning only; four graph projections and pointer operations checked; hover labels, Ego/expansion scope, reciprocal edges, stale metrics, camera/filter/export/share and mobile tool findings recorded; combined implementation plan prepared; 508 repo tests pass / 1 existing skip; no app changes.

- [WORK-2026-11-10-002 — Explorer improvement verification review](2026-11-10-002-explorer-verification-review.md): completed, review only; softer dark and desktop graphs improved; blocked tablet header, phone collisions, unavailable-quality defaults and accessibility/filter gaps remain; 508 repo tests / 1 existing skip, 14 backend and 4 E2E pass.

- [WORK-2026-11-10-001 — Implement Research Explorer improvements](2026-11-10-001-explorer-improvements.md): completed; soft graphite dark mode (`#1e1e1e`), unified release-v4 quality contract across views (73.71% affiliation, 85.00% topic coverage, 68.63% topic precision), responsive composition across 6 breakpoints (dual rails >=1264px, single-row mobile header, >=422px mobile plot), accessible dialogs/focus trap/Escape layers, accent-insensitive search across 47,875 nodes; 14 backend unit/integration tests, 4 Playwright E2E suites passing on both dev and preview, design-taste-frontend inspect 0 FAIL, 507 repo tests pass.
- [WORK-2026-11-09-020 — Explorer improvement plan and implementation prompt](2026-11-09-020-explorer-improvement-plan.md): completed 10 November, planning only; soft graphite dark-mode proposal, six ordered implementation steps and fresh-session prompt; links/file-preservation checks and 508 tests pass, 1 existing skip. No app changes.
- [WORK-2026-11-09-019 — Redesigned Explorer follow-up review](2026-11-09-019-redesign-followup-review.md): completed, review only; improved visual system verified; quality-display inconsistencies, graph legibility, responsive density and keyboard issues recorded; production inspector 0 FAIL/0 WARN, 4 E2E and 508 repo tests pass with 1 existing skip. No application edits.
- [WORK-2026-11-09-018 — Research Explorer redesign and implementation](2026-11-09-018-research-explorer-redesign.md): completed; `achromatic-ledger` light/dark redesign across desktop/tablet/phone (`0 FAIL, 0 WARN` on production build), contextual inspector, collision-free Sigma labels, name-based entity pickers, and table DB degree fix; 4 Playwright E2E, 14 backend, and 507 repo tests pass.
- [WORK-2026-11-09-017 — Research Explorer design review](2026-11-09-017-research-explorer-design-review.md): completed; screenshot critique and recommendations only; no implementation.

| [WORK-2026-11-09-016](2026-11-09-016-research-explorer.md) | Modern scientific network explorer application | completed | Self-contained FastAPI + React/Sigma.js/ECharts explorer under `apps/research-explorer/` backed by live `neo4j-five-year` (`release-d3c788c3114a`); 14 backend unit/integration tests, Vite build, 3 Playwright E2E browser suites, and 508 repo tests pass |

| [WORK-2026-11-09-015](2026-11-09-015-release-review-graphs-site.md) | Release review, visible graphs and Site | completed | Exact rescore/hash review; three network maps,26-page/nine-figure package/1410members; Site v19 published;508tests/1skip; live pointer QA limit recorded |

| [WORK-2026-11-09-009](2026-11-09-009-remediation-prompt.md) | Fresh-session remediation prompt | completed (handoff only) | Full five-step execution prompt with explicit versioned-correction scope, agent audit and validation boundaries; baseline 419 tests/1 skip; no implementation changes |

| [WORK-2026-11-09-008](2026-11-09-008-remediation-plan.md) | Plan review remediation | completed (planning only) | Scoped scorer fix, proposed versioned ORCID correction, prospective agent audit and new package; baseline 419 tests/1 skip; implementation unchanged |

| [WORK-2026-11-09-007](2026-11-09-007-agent-release-review.md) | Review agent evaluation and local release | completed (findings open) | Exact rescore/package verification passes; known ORCID defect confirmed; new missing-topic-label validation gap reproduced; 419 tests/1 skip |

| [WORK-2026-11-09-006](2026-11-09-006-local-package.md) | Final local PDF and submission package | completed | 19 A4 pages/six figures; 1,320 ZIP members verified, 89 frozen/completed hashes pass, zero configured-secret matches; 419 tests/1 skip |

| [WORK-2026-11-09-005](2026-11-09-005-report-completion.md) | Measured report and renderer | completed | Measured report/README, reproducibility and renderer; 19-page preview/six figures inspected; final snapshot package follows |

| [WORK-2026-11-09-004](2026-11-09-004-agent-source-review.md) | Source-backed agent evaluation and scoring | completed | Full AI review/scoring: 88% edge precision, failed gates; topic F1 .4667 embedding/.2301 phrase; 419 tests passed/1 skip |

| [WORK-2026-11-09-003](2026-11-09-003-agent-evaluator-freeze.md) | Agent evaluator implementation and freeze | completed | Provenance-bound scorer and 19 regressions; 403 passed/1 skip; matching agent packets and pre-review freeze ready |

| [WORK-2026-11-09-002](2026-11-09-002-agent-led-evaluation-handoff.md) | Agent-led evaluation and fresh-session handoff | completed | User-authorized D040 amendment removes waiting for human annotations; declared source/evaluator protocol and execution prompt ready; scorer implementation and real evaluation are next |

| [WORK-2026-11-09-001](2026-11-09-001-pre-audit-review.md) | Review corrected pre-audit package | completed | No blocking finding; fresh tests/validation, frozen and historical hashes, canonical preservation, live read-only Neo4j and figure reproduction pass; independent review is next |

| [WORK-2026-11-08-037](2026-11-08-037-pre-audit-corrections.md) | Pre-audit technical corrections | completed | Corrected frozen taxonomy, verified preservation and Neo4j replay, implemented audit fallbacks, froze consistent reviewer packets; human quality remains unmeasured |

| [WORK-2026-11-08-036](2026-11-08-036-progress-review.md) | Current progress review | completed | Fresh tests, graph/hash and live Neo4j checks pass; taxonomy inconsistency and missing audit fallbacks found; quality scores and final delivery remain pending |

| [WORK-2026-11-08-035](2026-11-08-035-topic-review-allocation.md) | Topic-review allocation and Phase 8 tooling | partial | 30/30 reviewer packets with 10 overlap are hash-bound; topic scorer implemented; actual edge/topic annotations and scores remain pending |

| [WORK-2026-11-08-034](2026-11-08-034-phase-8-report-draft.md) | Phase 8 report drafting before reviewer returns | partial | Report sections 1–11 drafted with measured results and six embedded figures; independent scoring and topic allocation need human input |

| [WORK-2026-11-08-033](2026-11-08-033-release-phase-7-freeze.md) | Release Phase 7 freeze and review preparation | completed | v2 graph/config freeze; 200-edge global plus per-type packet with 50 overlap; prediction-blind topic sheet verified; report methods started |

| [WORK-2026-11-08-032](2026-11-08-032-release-phase-6-analysis.md) | Release Phase 6 analysis | completed | D040 release metrics, six figures/tables, source-linked findings and criteria-based shortlists; semantic review remains pending |

| [WORK-2026-11-08-031](2026-11-08-031-release-neo4j-loads.md) | Release Phases 4–5: isolated Neo4j loads and replay | completed | v1 and v2 inventory/integrity passed; both versions replayed idempotently; v2 is current in `neo4j-five-year` |

| [WORK-2026-11-08-030](2026-11-08-030-release-phase-5-embedding-development.md) | Release Phase 5: embedding topics and graph v2 | partial | Frozen development-only classifier; graph v2 validates; prediction-blind topic sheet ready; Neo4j load awaits WSL Docker integration |

| [WORK-2026-11-08-029](2026-11-08-029-release-phase-5-topic-test-freeze.md) | Release Phase 5: freeze topic test IDs | completed (Phase 5 partial) | Hash-bound 30 IJCAI + 20 AAAI topic-test sample frozen before tuning; model work remains pending |

| [WORK-2026-11-08-028](2026-11-08-028-release-phase-3-verification.md) | Release Phase 3: verify and rebuild graph v1 | completed | Structural validation and all size gates pass; 36,680 researchers, 124,619 factual edges, ten relations; Phase 4 awaits Docker Desktop WSL integration |

Newest recorded entry first. Status describes the bounded task, not overall
project completion. Dates use Asia/Bangkok (UTC+07:00).

| ID | Task | Status | Outcome |
| --- | --- | --- | --- |
| [WORK-2026-11-08-027](2026-11-08-027-release-phase-2-openalex-acquisition.md) | Release Phase 2: OpenAlex acquisition | completed | 13,606 of 13,617 roster papers matched by DOI (99.92%), 11 in review, 0 not found; 330 duplicate-DOI records handled by an official-landing-page rule; $0.034 allowance used |
| [WORK-2026-11-08-026](2026-11-08-026-release-phase-1-tooling.md) | Release Phase 1: tooling fixes | completed | Validator indexed (10k papers 0.28 s, was quadratic); labeled, batched loader with release-port guard (10k-paper invented graph loads in 19 s on a throwaway server); no readiness locks, size gates recorded; split-with-overlap audit with HTML review sheet; 273 passed / 1 skipped |
| [WORK-2026-11-08-025](2026-11-08-025-release-phase-0-housekeeping.md) | Release Phase 0: housekeeping | completed | `neo4j-five-year` service and `release-v1`, `quality-release-v1`, `analysis-release-v1` configs added; compose validated, service not started; 224 passed / 1 skipped |
| [WORK-2026-11-08-024](2026-11-08-024-release-plan-reset.md) | Independent review and release plan reset | completed | D040 and [release plan](../release-plan.md): AAAI + IJCAI 2021–2025 graph via DOI-matched OpenAlex evidence, feasible audit; source closure stopped; AGENTS.md and status replaced (old status archived); no code or data changes |
| [WORK-2026-11-08-023](2026-11-08-023-recsys-2025-browser-source-audit.md) | P01 RecSys 2025 browser source audit | cancelled | Stopped by the user; raw captures left unanalyzed in ignored run artifacts; superseded by D040; v10 unchanged |
| [WORK-2026-11-08-022](2026-11-08-022-cikm-2025-browser-source-capture.md) | P01 CIKM 2025 browser source capture | partial | Captured five official pages; 827 accepted IDs versus 852 proceedings links, incomplete title/byline crosswalk and reuse terms; D039 keeps v10 unchanged; Sites helper failed before checkout, Site remains v18 |
| [WORK-2026-11-08-021](2026-11-08-021-acmmm-2024-browser-source-review.md) | P01 ACM Multimedia 2024 browser source review | partial | Recaptured 1,149-ID file and call shell; full roster/reuse unresolved, D038 keeps edition unavailable; v10 and frozen assignments verified; Site helper failed before checkout |
| [WORK-2026-11-07-020](2026-11-07-020-icdm-2025-offline-source-audit.md) | P01 ICDM 2025 accepted-list audit | partial | 175 accepted-page entries captured with response metadata; CFP short-track wording, incomplete program/proceedings join and reuse terms keep the edition unresolved; v10 and frozen assignments remain unchanged |
| [WORK-2026-11-07-019](2026-11-07-019-p01-cikm-2025-source-recheck.md) | P01 CIKM 2025 source recheck | partial | Search-rendered official track pages are route evidence only; 0/55 local DNS hosts resolved and both direct captures failed (curl 6); v10 and protected assignments remain unchanged |
| [WORK-2026-11-07-018](2026-11-07-018-icdm-2021-source-closure.md) | P01 ICDM 2021 source closure | partial | 197 accepted-list IDs match the official schedule; 42 additional schedule IDs are in workshops/PhD Panel; IEEE Xplore returned 418 and reuse rights remain unresolved; v10/frozen assignments preserved; public Site remains v18 because helper DNS fails |
| [WORK-2026-11-07-017](2026-11-07-017-p01-acmmm-2024-source-closure.md) | P01 ACM Multimedia 2024 source closure | partial | Captured 1,149 unique official IDs; stats report 1,150 acceptances; track/proceedings join and reuse terms unresolved; v10/76,629 assignments preserved; approved Sites helper failed before checkout on DNS |
| [WORK-2026-11-07-016](2026-11-07-016-p09-evaluation-contracts.md) | P09 component evaluation contracts | partial | Added hash-bound offline component scoring, review/adjudication checks and coverage; synthetic protocol tests only; 218 passed / 1 skipped; real evaluation gated; approved Site helper failed before checkout on DNS |
| [WORK-2026-11-07-015](2026-11-07-015-offline-analysis-stage.md) | P09 offline named-projection analysis | partial | Implemented gated five-projection metrics and strict-filter sensitivity; 216 tests pass; synthetic protocol only; P01/P02 blockers remain |
| [WORK-2026-11-07-014](2026-11-07-014-p09-offline-contracts.md) | P09 offline edge-audit packet utilities | partial | Added post-build-gated deterministic sample and two-review packet scorer; 212 tests pass; v4 synthetic-only scorer smoke; P01/P02 blockers remain |
| [WORK-2026-11-07-013](2026-11-07-013-p02-resource-snapshot.md) | P02 local resource snapshot | partial | Workspace has 783.40 GiB free disk; selected existing artifacts total 3.65 GiB apparent size; Docker storage is inaccessible; one reviewer reported with no exact hours, second unconfirmed |
| [WORK-2026-11-07-012](2026-11-07-012-pregraph-source-followup.md) | Pregraph source and Site follow-up | partial | CIKM 2025 official proceedings route identified but not locally captured; v10 hashes and frozen assignments verified; Sites helper DNS failed before checkout, so no Site push or publication; public Site stays v18 |
| [WORK-2026-11-07-011](2026-11-07-011-acm-siam-source-route-review.md) | ACM/SIAM official source-route review | partial | Official accepted/program leads found across eight venue families; local DNS failed and proceedings links returned 403; v10's 42 output hashes and frozen counts verified; no roster changes |
| [WORK-2026-11-07-010](2026-11-07-010-ieee-edition-route-review.md) | ICDM/ICRA/IROS official edition-route review | partial | Official route leads found, but no complete local rosters; all 15 years unresolved, v10 and frozen assignments protected; Sites helper DNS failed before checkout, so source was not audited/built, Report remains unpublished and public Site stays v18 |
| [WORK-2026-11-07-009](2026-11-07-009-iclr-official-roster-access.md) | ICLR official roster access retry | partial | Official v2 group metadata identifies submission invitation; notes endpoint returns HTTP 403 challenge; no roster captured; five ICLR years unresolved; Site v18 |
| [WORK-2026-11-07-008](2026-11-07-008-aamas-2023-followup.md) | AAMAS 2023 official identifier scan | partial | Six source hashes verified; 196 exploratory byline joins, 41 without unique candidates; edition remains unresolved and v10/frozen inputs unchanged; existing public Site v17 |
| [WORK-2026-11-07-007](2026-11-07-007-miccai-2022-source-followup.md) | MICCAI 2022 official source-route follow-up | partial | 573 Society / 576 Springer records; 558 unique title pairs; edition unresolved, v10 and frozen inputs unchanged; 37 source hashes verified; Site v16 published; no paper PDFs, split, enrichment or graph |
| [WORK-2026-11-07-006](2026-11-07-006-miccai-2024-source-closure.md) | MICCAI 2024 official source closure | partial | V10 reconciles 856 Society papers to 856 Springer chapters; Site v15 published; 98 eligible editions / 91,355 included; 62 source gaps remain; no enrichment or graph |
| [WORK-2026-11-07-005](2026-11-07-005-aamas-2023-reconciliation.md) | AAMAS 2023 roster reconciliation | partial | 225/237 exact-title joins; 12 title gaps and 35 byline differences; author index covers only 154 distinct main-paper IDs; edition remains unresolved |
| [WORK-2026-11-07-004](2026-11-07-004-miccai-source-review.md) | MICCAI official roster closure | partial | V9 adds 2021/2023/2025 (2,288 records); 2022/2024 remain unresolved; 97 eligible editions / 90,499 included; 63 gaps; 198 tests; no enrichment or graph; public Site v14 |
| [WORK-2026-11-07-003](2026-11-07-003-iclr-source-review.md) | ICLR official source-route review | partial | Official routes found; 2024 counts agree at 2,260, 2025 proceedings/fact-sheet counts differ 3,703/3,704; local API 403/DNS failure prevented hash-bound rosters; no editions added |
| [WORK-2026-11-07-002](2026-11-07-002-aamas-roster-closure.md) | Continue P01 with AAMAS source closure | partial | Roster v8: 94 eligible / 88,211 included; four AAMAS years closed, 2023 unresolved; 66 gaps remain; 193 tests; P02 no-go |
| [WORK-2026-11-07-001](2026-11-07-001-p01-edition-closure.md) | Continue P01 edition closure | partial | Roster v7: 90 eligible / 87,404 included; 10 official no-edition findings; 70 adapter/access gaps and P02 no-go remain; 187 tests; public Site v14 |
| [WORK-2026-11-06-009](2026-11-06-009-pregraph-source-closure.md) | Pregraph source closure and feasibility | partial | ICAPS 2025 resolved in roster v6; 181 tests; 81 gaps and P02 no-go remain; Site v14 awaits credential-transmission approval |
| [WORK-2026-11-06-008](2026-11-06-008-pregraph-completion-plan.md) | Complete pregraph prerequisite plan | completed (planning only) | P00–P10, 82-gap backlog, independent evidence/coverage, twelve readiness gates; no implementation/collection |
| [WORK-2026-11-06-007](2026-11-06-007-source-recovery.md) | Official OJS source recovery | completed | 88 eligible editions / 85,802 included; 82 gaps; 177 tests; frozen inputs preserved; Site v14 |
| [WORK-2026-11-06-006](2026-11-06-006-pregraph-readiness.md) | Pregraph evidence closure and readiness freeze | partial | 55 accepted/13 withheld sources; 12 triples; 156 tests; full readiness false; no graph; Site v13 |
| [WORK-2026-11-06-005](2026-11-06-005-five-year-corroboration.md) | Reviewed sources and public ORCID corroboration | completed | 49 source-eligible papers; 10 people / 11 authorships / one triple; 345 review rows; 145 tests; services healthy; Site v12 |
| [WORK-2026-11-06-004](2026-11-06-004-five-year-headers.md) | Selective five-year PDF headers and source review | partial | 68 PDFs / 66 parsed; 255 affiliation candidates, 56 exact metadata matches, none accepted; 130 tests; Site v11; Docker post-check unavailable |
| [WORK-2026-11-06-003](2026-11-06-003-five-year-diagnostics.md) | Correct source tracks, freeze diagnostics and collect metadata | partial | 79 eligible editions / 75,655 included; 68 diagnostics + 170 tests frozen; 67 metadata, 36 strict matches; 120 tests; services healthy; Site v10 |
| [WORK-2026-11-06-002](2026-11-06-002-five-year-collection.md) | Start five-year official roster collection | partial | 73,714 records; 67 eligible editions; all 170 statuses; 14,909 assignments preserved; no enrichment/graph; 108 tests; Site v7 |
| [WORK-2026-11-06-001](2026-11-06-001-five-year-execution-plan.md) | Deadline-driven five-year execution readiness plan | completed | 11 Nov deadline; dated tasks, 170 pending review rows, effort scenarios; Site v6; 97 tests; original data/configs/splits preserved; no research execution |
| [WORK-2026-11-04-003](2026-11-04-003-native-site-report.md) | Native Report integration in existing Site | completed | Published v5; graph, charts, filters, coverage and evidence in Site DOM; no iframe; 20 Plan sections preserved; 97 tests; 5,713 artifacts unchanged |
| [WORK-2026-11-04-002](2026-11-04-002-five-year-plan-site.md) | Five-year planning and unified Plan/Report Site | completed | 2021–2025 plan; 170 unverified venue–year candidates; existing Site renamed/published v4 with Plan/Report; 97 tests; data/configs preserved |
| [WORK-2026-11-04-001](2026-11-04-001-evidence-review.md) | Byline and identity/affiliation evidence review | completed | 250 acquired / 240 parsed; 3 core admissions, 2 withheld; 402/538 candidate; 718-row triage, 5 existing triples corroborated; 97 tests; live DBs preserved |
| [WORK-2026-11-03-007](2026-11-03-007-html-report.md) | Standalone visual HTML report | completed | Offline399-node /533-edge explorer; evidence,coverage,print/export;80 tests and browser checks |
| [WORK-2026-11-03-006](2026-11-03-006-extended-collection.md) | Expanded implementation and staged collection | partial | 17 venues,14,909 eligible roster papers;245 acquired,235 parsed; separate Neo4j399 nodes /533 edges;72 tests;14 editions unresolved |
| [WORK-2026-11-03-005](2026-11-03-005-expand-conference-plan.md) | Expand conference scope and Sites plan | completed | 34 series / 31 planned 2023 editions; Sites v3 published; docs updated; no new data collected |
| [WORK-2026-11-03-004](2026-11-03-004-discovery-pilot-graph.md) | Discovery, frozen splits and pilot graph | completed | 5,046-paper roster; 100-paper pilot; Neo4j 154 nodes / 211 edges; replay verified; 48 tests passed |
| [WORK-2026-11-03-003](2026-11-03-003-next-steps-readiness.md) | Next steps and setup readiness | completed | Python/offline checks pass; Docker daemon ready; prioritize roster discovery and pilot |
| [WORK-2026-11-03-002](2026-11-03-002-progress-logging.md) | Progress logging and agent handoff | completed | Added status page, template, task history and contributor workflow |
| [WORK-2026-11-03-001](2026-11-03-001-repository-initialization.md) | Repository initialization (retrospective; work on 2026-11-02) | completed | Scaffold and offline checks; real pipeline and integration remain pending |

## What to save

| Record | Location | Update rule |
| --- | --- | --- |
| Current state, blockers and next action | `docs/status.md` | Refresh at task end; keep short |
| Objective, changes, evidence and handoff for each task/iteration | `docs/work-log/YYYY-MM-DD-NNN-short-slug.md` | Start early; finalize before handoff; later corrections are explicit |
| Long-term plan | `docs/roadmap.md` | Update when a capability/milestone changes |
| Durable design rationale | `docs/decisions.md` | Add a decision when needed; link from the work entry |
| Raw console output and run artifacts | `reports/runs/<work-id>/` | Unique run paths; ignored by Git |

Small Markdown records are intended to be committed with their related changes.
Local raw artifacts are not available in a fresh clone: the work entry must retain
the exact command, exit code, essential results and version/hash metadata needed
to understand or reproduce the outcome. If a result is essential for a release,
promote a small sanitized, permitted summary to an appropriate versioned report.
Do not force-add raw ignored logs.

## Everyday workflow

1. Read the current handoff and relevant history. Inspect actual files and Git
   state; old logs do not prove that today's code still passes.
2. Copy [the template](../templates/work-log.md) into this directory. Choose an
   unused date/three-digit sequence/slug and matching `WORK-YYYY-MM-DD-NNN` ID.
   Never replace an existing record. Mark the task `in_progress` and state its goal.
3. Perform the task. Checkpoint useful findings, failures and ongoing jobs during
   long work so an interrupted session can be resumed.
4. Record what changed, exact verification outcomes, local artifacts, decisions,
   limitations and the next action. Finalize as `completed`, `partial`, `blocked`
   or `cancelled`, then update this index and `docs/status.md`.
5. Include the concise work record in the normal Git commit with related code/docs
   when committing. Logging alone does not create a commit, remote or backup.

Use one entry per substantive task or meaningful iteration, not per shell command.
Ordinary conversation without project work/state changes needs no new entry.
Follow-up changes after finalization get a new linked entry. Preserve failed
experiments and original audit/test outcomes; append dated corrections when needed.

## Capturing command output

For example, after choosing the real work ID, run from the repository root in Bash:

```bash
mkdir -p reports/runs/WORK-YYYY-MM-DD-NNN
set -o pipefail
uv run pytest 2>&1 | tee reports/runs/WORK-YYYY-MM-DD-NNN/pytest.log
```

`pipefail` preserves a failing command's status through `tee`. Record the observed
exit code in the work entry. Use distinct filenames for reruns and preserve the
original failure. The same pattern works for a CLI command; the validator's
`--output` also writes a structured summary including input/config hashes.

Save observations, actions, decisions and evidence references. Do not dump full
chats, hidden reasoning, credentials, sensitive profile data or restricted paper
text into the journal.


- [WORK-2026-11-09-010 — Scorer remediation](2026-11-09-010-scorer-remediation.md): required topic labels, 426 tests pass, original results exactly reproduced.

- [WORK-2026-11-09-011 — Versioned identity correction](2026-11-09-011-identity-correction.md): completed; graph v4 size/structure pass, frozen predictions preserved.

- [WORK-2026-11-09-012 — Corrected DB and analysis](2026-11-09-012-corrected-db-analysis.md): completed; isolated integration and fresh analysis/findings pass.

- [WORK-2026-11-09-013 — Prospective edge audit](2026-11-09-013-prospective-edge-audit.md): completed; one full-frame draw,193/200 AI-assessed, limitations preserved.

- [WORK-2026-11-09-014 — Corrected local package](2026-11-09-014-remediation-package.md): completed;23-page A4 PDF,HTML,1394-member ZIP verified locally.

- [WORK-2026-11-10-009 — Automatic Azure API deployment](2026-11-10-009-azure-api-cicd.md): completed; real automatic/manual deployment, OIDC, API-only rollback, full graph preservation and trigger checks passed.

- [WORK-2026-11-10-010 — Explorer projection order and default](2026-11-10-010-projection-order.md): completed; Knowledge graph first/default, production build, 5 browser suites and 524 repository tests pass.

- [WORK-2026-11-24-003 — Enrichment track A, Phase 0](2026-11-24-003-enrichment-m0.md): completed; splits, benchmark text and LLM client frozen, K1 chose Qwen3.5-4B and GLiNER-Relex on dev, organization sources fetched.

- [WORK-2026-11-25-001 — Enrichment review fixes](2026-11-25-001-enrichment-review-fixes.md): completed; shared-paper co-occurrence for method-task-dataset (Method-Task 2,864 pairs at one paper, 207 at two), PART_OF v2 0.72 vs v1 0.69, evaluator models and evidence recorded.

- [WORK-2026-11-24-004 — Enrichment track A, Phases 2-5](2026-11-24-004-enrichment-e1-e4.md): completed; full-corpus SLM, E2 entities (1,991 nodes), E3 relations, v5 graph loaded on 7690, E4 AI-assessed audit: entity precision 0.927, linking 0.800 (target missed).

- [WORK-2026-11-25-002 — Enrichment v2](2026-11-25-002-enrichment-v2.md): completed; `MEMBER_OF` (85) and single-paper EVALUATED_ON (31) adopted, PART_OF v2, single-paper APPLIED_TO and the link guard not adopted under declared criteria; E4 v2 on fresh samples; graph `enriched-827be09bc987` loaded on 7690.

- [WORK-2026-11-25-003 — Enrichment v3](2026-11-25-003-enrichment-v3.md): completed; PART_OF rule and link guard adopted post hoc, single-paper APPLIED_TO adopted on the audit scale, graph `enriched-cb371912e308` loaded on 7690; fresh E4 v3: PART_OF 0.951 (0.78 unclear as incorrect), linking 0.895, APPLIED_TO 0.983, MEMBER_OF ambiguous.

- [WORK-2026-11-25-004 — Loader fix and analysis S1–S3](2026-11-25-004-analysis-s1-s3.md): completed; loader refuses a stale enrichment layer unless `--replace-enrichment` (verified on 7690); small world holds for N1, N2, N4 under the declared rule; PageRank, Leiden communities, groups and trend metrics computed (`reports/final-exam/analysis/`).
