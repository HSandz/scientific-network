# Phase 4 candidate release preparation

**READY FOR INDEPENDENT STAGING REVIEW.** The Phase 3 graph bytes are the inputs to this local candidate. Candidate semantic quality and live Ask answer performance are unmeasured.

| Graph | Version | SHA-256 | Nodes | Relationships | Evidence |
| --- | --- | --- | ---: | ---: | ---: |
| Base | `release-phase3-candidate-558997c42d8162bd9d87c503` | `6b7f402b6b9e70d170d71237e40b1860468966556436fba0fb5c9e825bcadd6b` | 48,088 | 227,030 | 144,153 |
| Enriched | `enriched-eb4276f1526b` | `43d87f4b40afcc84e138807306e5cddd2607bdcd7e87a5b0f552fe084beef648` | 50,356 | 243,343 | 160,576 |

| Workstream | Status | Inventory or receipt |
| --- | --- | --- |
| Text, accepted works, provenance and evidence | Complete | Candidate sources, SQLite ledger and attribution index |
| Coursework S1–S3 and trends | Complete | Candidate analysis and exact historical comparison binding |
| Deterministic GraphRAG and vector indexing | Complete | Candidate retrieval package and real local MiniLM vectors |
| Bundle and version guards | Complete | Verified v2 local bundle and negative version tests |
| Isolated Neo4j, API and frontend | Complete | Exact DB roundtrip, API and browser receipts. Services stopped with the volumes retained. |
| Candidate semantic evaluation and generated answers | Unavailable | Language-model generation disabled for this staging scope |

## Candidate text and evidence

All 13,617 papers have their official title and stable identifier. The accepted-work projection contains 13,598 approved abstracts. The candidate used the exact accepted OpenAlex work ID, raw locator and reconstructed abstract from 334 hashed raw objects. The 19 ineligible papers have an official title and a null OpenAlex projection. Ten historical extraction inputs had abstract text on those papers and were replaced in the candidate corpus. Eleven eligible provider-title variants use separate extraction snapshots with shared-abstract offset maps. Evidence text hashes and offsets continue to refer to their original approved snapshot.

The ledger checked 15,467 retained extraction records, including two official-title extractions. It checked the text spans of all 14,220 topic edges, including 11 official-title edges on ineligible works. All accepted graph endpoints, evidence references and supporting papers resolved. Evidence IDs and payloads round-tripped through SQLite. The 56,280 unique affiliation triples reconcile to 56,273 frozen observations with 30 ineligible and seven corrected removals and 44 additions. The separate compressed index round-trips the same triples. Supplementary verification checked 473 author-position proofs, 46 publisher proof references and 46 registry proof references across the 44 additions, and five sector proof references. These references resolve against 45 hashed supplementary raw objects. The original locators remain in the local ledger. API evidence responses omit raw cache paths and abstract excerpts.

Candidate sources and their manifest are under [data-quality-phase4-v1](../../data/processed/data-quality-phase4-v1/). The directory is local and restricted because it contains abstracts and source locators. No candidate QA benchmark was run. The candidate-compatible metadata reader yields a null abstract when no approved record exists. The historical QA configuration, references and results retain their original binding.

## S1, ranking, communities and trends

The candidate used the original final-exam-v3 projections and baseline settings. The 120 null-model replicates use 20 Erdős–Rényi G(n,m) and 20 degree-preserving rewiring replicates for each of N1, N2 and N4. Rewiring uses ten attempts per edge. Seed `20261125` receives a network offset of `100000 × index`, a null-family offset of `1000 × index` and a replicate offset of `0–19`. Observed shortest paths are exact. N1 and N2 null paths are exact. N4 null paths use 2,000 seeded pivots per replicate. The declared rule requires σ > 1 in every replicate and both L/Lrand ratios ≤ 2. The S1 worker completed in 1,267.8 seconds with 1,446 MiB peak RSS.

| Network | L candidate / frozen | Average local C candidate / frozen | Rewired σ candidate / frozen | Power-law comparison rule |
| --- | ---: | ---: | ---: | --- |
| N1 | 8.786894 / 8.807058 | 0.809932 / 0.810236 | 687.62 / 650.32 | Neither passed |
| N2 | 3.253763 / 3.253163 | 0.497822 / 0.498385 | 3.77 / 3.82 | Neither passed |
| N4 | 3.365265 / 3.361071 | 0.544232 / 0.541919 | 13.12 / 12.95 | Both passed |

The declared small-world rule holds on all three projections for both graph versions. N1’s average path length falls slightly as the largest coauthor component grows. Its clustering stays near 0.81, and the larger σ mostly reflects the low rewired clustering denominator. N2 changes little at this scale. N4 combines heterogeneous nodes and relationships. Its exact transitivity and average local clustering describe different aspects of that projection. The N4 tail comparison covers 308 vertices at degrees ≥64 for the candidate and 290 at ≥67 for the frozen graph. Discrete power-law fits were compared with lognormal, exponential and truncated power law. The declared rule omits a goodness-of-fit bootstrap. Analytic lattice ω is approximate.

The frozen rerun artifacts came from commit `45b070b`. The historical compressed member matched its declared SHA-256 `bcb2ecb49f323d4b6b0a21c84d25157d258ef4969414c75f2cab6ce2e79ea136` and decompressed to `9a0d55ade3cc5954267ee3cfc73d46e11476b5fafe359852cf64354c5f4f0f11`. The private frozen source hash, loaded graph version, observed path histograms, projection parameters, declared seeds, S1 implementation and numerical dependency versions agreed. A reconstruction from a later public exporter had a different byte hash and was discarded as comparison evidence.

The [candidate coursework package](../../data/processed/analysis-final-exam-phase4-v1/) contains all seven S1 outputs, a comparison, fresh candidate-base sanity, and verified Phase 3 ranking, Leiden/Louvain, k-core, rich-club and trend artifacts. Its run metadata and manifest record both runs. The Phase 3 preserved analysis and replay directories were read as inputs.

## GraphRAG and version consistency

| Retrieval artifact | Count | Provenance |
| --- | ---: | --- |
| Annotated chunks | 12,000 | Exact candidate text spans and graph-supported entities. Covers 5,892 papers and 1,969 entities. |
| Entity descriptions | 4,315 | Deterministic templates from candidate graph counts, subject mentions and organization metadata. |
| Community summaries | 235 | Structural templates, with 133 research hierarchy, 89 N1 and 13 N2 reports. Each report binds its structured input and representative paper IDs. |
| Research communities | 162 | Fresh seeded Leiden hierarchy over shared candidate paper support. |
| SQLite vectors | 16,550 | Local CPU MiniLM revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`, dimension 384, L2-normalized float32. |

The [index manifest](../../data/processed/rag-phase4-candidate-v1/manifest.json) binds the exact source and coursework manifests, model files, vectors, content hashes, ID populations and runtime config. Exact checks found no retained TCGA dataset reference in the checked graph ID fields. The new retrieval corpus and chunks resolve against the accepted text and graph. The build used deterministic templates for all descriptions and reports. In particular, the linked organization graph stores page URLs and revisions, while the existing lead lookup requires a page title. No historical summaries or vectors were reused. New model-written reports and live Ask generation were outside this staging run.

Offline replay reproduced nine source outputs byte-for-byte, including the evidence and affiliation SQLite ledger, plus five deterministic retrieval outputs. The independent scan checked 59 candidate analysis and retrieval artifacts, resolved 52,829 distinct graph IDs and matched all 13,617 records to the roster. It rechecked all 13 Phase 3 byte-identical replay pairs. The N2 numeric replay reproduced all 40 null replicates and the discrete tail result exactly. Nine sampled MiniLM embeddings reproduced to a maximum absolute difference below `8e-8`. The original S1 sweep, frozen baseline and full vector index are linked by the manifests. Full N1 and N4 sweeps and full vector encoding were not repeated.

The [local bundle manifest](../../data/processed/phase4-candidate-bundle-v2/manifest.json) pins the source, coursework, Explorer and RAG packages plus source modules and lockfiles. The candidate runtime validates file hashes and version linkage before opening Neo4j, binds the base and enriched graph separately, and hides incompatible E4 and QA results. Candidate About, Explore summary and Network Science use the selected graph and index. Candidate Ask returns an availability response, and legacy caches do not participate in the candidate profile.

## Reproduce and verify locally

Commands run from the repository root. Offline build and test logs are in [the Phase 4 run directory](../runs/WORK-2026-12-10-002/). The run directory is ignored, as are the source, vector and SQLite outputs.

```bash
export UV_OFFLINE=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
run=reports/runs/WORK-2026-12-10-002
bundle=data/processed/phase4-candidate-bundle-v2/manifest.json
uv run --locked python -m scientific_network.quality.phase4_bundle verify --output "$bundle"
```

Run the same stages in new directories to reproduce the package. The candidate and historical S1 inputs are pinned by the copied configuration and the historical release member. The remaining stages verify the manifest chain before writing their outputs.

```bash
rebuild=reports/runs/WORK-2026-12-10-002-rebuild
mkdir "$rebuild"
cp "$run/analysis-config.json" "$rebuild/analysis-config.json"
source="$rebuild/source"
analysis="$rebuild/analysis"
rag="$rebuild/rag"
explorer="$rebuild/explorer"
graph=data/processed/enriched-graph-phase3-v1-candidate/graph.json
frozen=reports/runs/WORK-2026-11-26-002/data-release/research-trend-navigator-data-v1/graph/enriched-graph-v3.public.json.gz
snapshot="$HOME/.cache/huggingface/hub/models--sentence-transformers--all-MiniLM-L6-v2/snapshots/1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
uv run --locked python -m scientific_network.quality.phase4_sources --output "$source"
uv run --locked research-network final-analysis smallworld --config "$rebuild/analysis-config.json" --graph "$graph" --output "$rebuild/s1"
uv run --locked python -m scientific_network.quality.phase4_analysis --config "$rebuild/analysis-config.json" --s1 "$rebuild/s1" --frozen-public "$frozen" --output "$analysis"
uv run --locked python -m scientific_network.quality.phase4_rag --source "$source" --analysis "$analysis" --output "$rag" --model-snapshot "$snapshot"
uv run --locked python -m scientific_network.quality.phase4_bundle explorer --source "$source" --output "$explorer"
uv run --locked python -m scientific_network.quality.phase4_bundle bundle --source "$source" --analysis "$analysis" --rag "$rag" --explorer "$explorer" --output "$rebuild/bundle/manifest.json"
```

### Local staging restart

**10 December follow-up.** The independent reviewer found the initial 10-second stop forced exit 137 with OOM false. The same container recovered all application and index label counts, Amii’s sector and graph version, then exited 0 after a 60-second stop. Phase 4.1 confirmed the Neo4j shutdown marker, stopped status, retained volumes and closed ports. The stop implementation now passes 60 seconds to the verified container. For the commands below, set `bundle=data/processed/phase4-candidate-bundle-v3/manifest.json` after the historical v2 assignment. The new manifest updates the staging code pin. [Phase 4.1 review](../data-quality-phase4-review-v1/data-quality-report.md) · [Final-state receipt](../runs/WORK-2026-12-10-002/staging-final-state.json)

The staging project uses the cached Neo4j Community image, a dedicated data volume and a dedicated logs volume. The run keeps its credential in an ignored mode-0600 file and uses explicitly bound loopback ports. The application process and any browser preview use the same candidate manifest. Reuse the existing staging container and volumes with `start`. The import command requires an empty database.

```bash
run=reports/runs/WORK-2026-12-10-002
bundle=data/processed/phase4-candidate-bundle-v2/manifest.json
uv run --locked python -m scientific_network.quality.phase4_staging start --run "$run" --bundle "$bundle"
uv run --locked python -m scientific_network.quality.phase4_staging api --run "$run" --bundle "$bundle"
```

From a second terminal, run the loopback checks with the same `run` and `bundle` arguments using `uv run --locked python ops/staging/verify-phase4.py`. That script writes an immutable receipt, so keep subsequent checks in a new verification log or use the check function with the same authorized run directory and separately named output. Use the Phase 4 staging module’s `stop` action to stop its verified database container after the API exits. Compose volumes are retained.

### Checklist for a separately authorized promotion

1. Independently review the source, graph, coursework, runtime and staging receipts. Freeze the approved candidate hashes and record the decision.
2. Verify rights and sanitize the candidate for the approved audience. Exclude restricted corpus, chunks, vector stores containing text, raw source locators and all credentials from public exports. Validate the sanitized release independently.
3. Before a cutover, preserve the active production image, manifests, routing and database backups. Validate a versioned replacement database and API on isolated resources, with release-specific health and rollback checks.
4. Switch live routing only after approval and production acceptance. Roll back by restoring the saved routing and API artifact references and reconnecting to the saved database version. Check the expected and observed graph versions, index and application counts, and representative queries after either operation.

## Staging and regression results

The dedicated project `sn-phase4-20261210-002` created container `sn-phase4-20261210-002-db`, volumes `sn-phase4-20261210-002_candidate-data` and `sn-phase4-20261210-002_candidate-logs`, and network `sn-phase4-20261210-002_default`. HTTP 17474 and Bolt 17690 bound to loopback. The API used loopback 18080 and the preview used loopback 15173. The importer verified its project, container, cached image, mounts, ports and empty database before writing. It used the existing base and enrichment loader functions. All staging listeners have exited. The staging volumes and receipts remain available.

Neo4j round-tripped every application ID, node label, relationship endpoint, predicate and stored property against the candidate graph. It contained 50,356 application nodes and 243,343 application relationships. Separately it contained 235 report, 4,315 description and 12,000 chunk index nodes with zero index relationships. The vector bytes, index definitions and uniqueness constraints matched and the indexes were online. The affiliation triples reside in the bound ledger and attribution index. [Database receipt](../runs/WORK-2026-12-10-002/database-receipt.json)

The candidate API verified both graph layers, the index version and inventory. Its 22 distinct checked routes included graph summary and schema, networks, organization and researcher details, citation and authorship evidence, trends, S1–S3, communities and Ask availability. All 19 paper records returned their official facts. The stage rejected an altered expected index version. Deterministic GraphRAG verified a one-hop citation and its exact paper and evidence IDs, Amii’s nonprofit sector and the exact 24 affiliated paper IDs, and abstention for the removed dataset and an unsupported filter. The browser rendered the candidate badge, version and Network Science view and hid frozen quality and benchmark results. These checks exercised the real local service and index. [API receipt](../runs/WORK-2026-12-10-002/api-smoke.json) · [Browser result](../runs/WORK-2026-12-10-002/frontend-smoke.log)

| Verification | Outcome |
| --- | --- |
| `UV_OFFLINE=1 uv run --locked pytest -q -rs -k 'not live_neo4j_tools_integration'` | 1,068 passed, one empty parametrization skip, one live case deselected, one existing igraph DAG warning |
| `UV_OFFLINE=1 uv run --locked pytest -q -rs apps/research-explorer/backend/tests` | 59 passed, 36 skipped because legacy local Neo4j was unavailable, one warning. Candidate live checks ran separately. |
| Frontend `tsc -p tsconfig.json --noEmit --incremental false` and Vite build | Passed into the ignored candidate output directory. Existing chart chunk size warning. |
| `git diff --check` and final bundle verification | Passed. Bundle SHA-256 `1d7b268bf51f4d1f6bea03cc11585ce403a4a059b3dd2ef6ef8e0d028538f6e2`. |
| Read-only production health GET | Healthy. Expected and observed `enriched-cb371912e308`, `database_verified=true`. |

The first frontend typecheck found an optional-query access. The corrected build uses optional chaining and the v2 local bundle pins the resulting frontend sources. Earlier attempts and their logs remain in the run directory. Production cutover, upload, deployment, commit and push remain pending separate approval.


The preservation check rehashed 43,289 pre-work paths and found 43,264 byte-identical paths and 25 intentional code or documentation edits. There were zero unexpected changes. Both Phase 3 candidate graphs, both frozen graphs, prior phase artifacts and replays, and the pre-existing user edits matched their pre-work hashes. [Preservation receipt](preservation-receipt.json)
