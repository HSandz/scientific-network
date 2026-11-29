# Repository and production review — 29 November 2026

Work record: [WORK-2026-11-29-001](../../docs/work-log/2026-11-29-001-production-deployment.md).

The current grading target is the **Research Trend Navigator**, due 20 December,
under [D042](../../docs/final-exam/requirements.md). It extends frozen graph v4
with text-derived enrichment, network analysis, GraphRAG and visible multi-hop
answers. E1–E4 cover enrichment/evaluation; S1–S3 cover small-world analysis,
rankings and communities; K1–K3 cover the small model and graph application.
Slides, presentation, arXiv submission and Q&A evidence remain deliverables.

| Area | Current implementation / evidence | Remaining limit |
| --- | --- | --- |
| Frozen course release | v4 `release-d3c788c3114a`; isolated original database and frozen scientific outputs preserved | AI-assessed quality is not independent human validation |
| Enriched graph | `enriched-cb371912e308`; 50,144 application nodes and 242,048 relationships | Additional RAG records are technical index entries, not factual graph size |
| Network analysis | `analysis-final-exam-v2`; small-world, ranking, communities and trends artifacts | Preserve analysis definitions and frozen outputs |
| GraphRAG / Ask | `src/scientific_network/rag/`; 228 community reports, 7 recorded demos, frozen `qa-eval-v1` | Known reasoning/entity-attribution errors; hosted-model smoke is not a benchmark |
| Application | React/TypeScript/Sigma/ECharts frontend; FastAPI read-only backend; chat-first routes and graph version control | Latest acceptance still has contrast, phone focus/clipping, dialog-focus and timing failures |
| Deployment | Existing Cloudflare Pages frontend and Azure VM, read-only artifacts and new enriched database volume | See work record for actual activation and live verification outcome |
| Submission | Existing `data-v1` GitHub release remains a draft | Team review/publication, report/arXiv, slides, demo video and Q&A sheet |

Deployment inspection found the old API image omitted `src/scientific_network`,
which also explained the last failed Actions builds. The runtime now includes the
package and locked CPU dependencies. Compose mounts the Navigator artifacts,
MiniLM embedding model and organization paper index read-only. The exporter
requires and hashes that index, and excludes the full-abstract `chunks.json` file.

The fresh local and restored Azure database inventories match across all 14
fingerprint/schema comparison fields, including full typed-property streams.
Physical storage has 66,688 nodes, including 16,544 technical RAG records; the
application inventory excludes those records. The old production v4 volume is
retained for rollback. The source database was exported while stopped, then
restarted; neither local frozen v4 nor its reports were rebuilt.

**Production model exception (D043):** the user selected OpenRouter using
`OPENROUTER_API_KEY`. Its live catalog has no Qwen3.5-4B endpoint; the user explicitly
approved `qwen/qwen3.5-9b` for production only. Its 9.65B total parameters exceed the
course's ≤9B limit. Qwen3.5-4B remains the selected course model; frozen benchmarks
and recorded demos keep their original provenance. About exposes the actual
runtime/provider and this exception. No new accuracy score is claimed.

Fresh validation: repository tests 796 passed / 1 skipped; backend unit,
production and Navigator tests 37 passed; frontend build and 29 contracts passed;
20 artifact/rollback tests passed; packaged API smoke 29/29 passed. The first
isolated Azure fingerprint scan failed with insufficient Java heap; its retry
passed. The first canary comparison request timed out during the exhaustive scan;
the subsequent complete canary run passed after the scan ended. Production API checks also passed 29/29 with complete graph-bound analytics;
Navigator endpoints, public cached SSE and organization paper evidence passed.
All nine browser routes loaded without page errors or failed API requests. A
recorded starter produced its answer, cache disclosure and visible walk canvas.
These are deployment smoke checks, not the unresolved full acceptance matrix.

Pre-existing report CSV line-ending edits, the existing `docs/README.md` edit and
four untracked prompt files were preserved. No draft data release was published
and the separate Plan & Report Site was not changed.
