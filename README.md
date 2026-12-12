# Research Trend Navigator

Explore five years of AAAI and IJCAI research through a scientific knowledge graph, network analysis, and an evidence-grounded GraphRAG assistant.

[Live application](https://scientific-network-explorer.pages.dev/) · [Public data release](https://github.com/HSandz/scientific-network/releases/tag/data-v2) · [Course report (English)](report/report-en.pdf) · [Course report (Vietnamese)](report/report-vi.pdf) · [Presentation](slides-assets/README.md)

<p align="center">
  <img src="docs/images/navigator/pulse.png" alt="Research Trend Navigator showing publication trends and topic movement" width="49%">
  <img src="docs/images/navigator/ask.png" alt="Ask workspace showing an answer with a graph execution trace" width="49%">
</p>

## Explore the corpus

- Compare publication shares and trends for topics, methods, tasks, and datasets.
- Trace researcher and organization collaboration, citations, and cross-sector connections.
- Inspect PageRank, community memberships, and network structure across four graph projections.
- Ask multi-hop questions and follow the graph queries, results, and paper citations behind each answer.

```mermaid
flowchart LR
    A["Proceedings and scholarly metadata"] --> B["Preprocessing and identity resolution"]
    B --> C["Text and source enrichment"]
    C --> D["Neo4j knowledge graph"]
    D --> E["Network analysis"]
    D --> F["GraphRAG and multi-hop tools"]
    E --> G["FastAPI and React Explorer"]
    F --> G
```

## Corpus and evaluation

The corpus contains **13,617 main-track papers from 2021–2025**. Official proceedings define inclusion. The enriched graph retains the frozen base layer and adds methods, tasks, datasets, and organization relationships.

| Evidence | Snapshot | Recorded result |
| --- | --- | --- |
| [Frozen base graph](reports/release-v4/README.md) | `release-d3c788c3114a` | 47,875 nodes and 225,731 edges |
| [Deployed and public enriched graph](reports/enrichment-v3/graph-summary.json) | `enriched-cb371912e308` | 50,144 nodes and 242,048 edges. The public export redacts restricted excerpts. |
| [Prospective edge audit](reports/release-v4/README.md#quality-audit) | Frozen base | 193/200 supported, counting six unverifiable cases against support. One case was judged incorrect. |
| [Held-out QA benchmark](reports/final-exam/qa-eval-v1/results.md) | Frozen enriched graph | On 54 factual questions, multi-hop scored 0.427 graph-reference agreement vs. 0.163 for GraphRAG, 0.055 for vector RAG, and 0.124 for the model alone. |
| [Main Benchmark](reports/data-quality-phase5-main-parallel-v1/main-report.md) | [Phase 5 research candidate](https://github.com/HSandz/scientific-network/releases/tag/data-v2) | 96.17% correctness among 287 decided claims. All 240 independent factual claims were unverifiable. Topic classification reached 51.46% weighted micro-F1 against the AI-majority reference. |
| [Topic Assignment Verification](reports/data-quality-phase5-topic-verification-v1/topic-verification-report.md) | Phase 5 research candidate | 69.55% weighted conditional precision at 99.10% verification coverage on 99 existing assignments. This estimates support for assigned labels. |

Quality assessments use AI reviewers. The QA score measures agreement with graph-derived references. These results do not establish independent factual accuracy or human-verified ground truth. Base-graph affiliation coverage was 73.71%, below the 80% target. See the [evaluation guide](docs/evaluation.md) for sampling, intervals, agreement, and limitations.

The course-selected Qwen3.5-4B checkpoint has 4.66B parameters. The hosted production Ask runtime uses Qwen3.5-9B at 9.65B under a production exception to the course’s 9B limit. Recorded benchmarks and demos were produced separately.

## Run locally

Use Python 3.12 with [uv](https://docs.astral.sh/uv/), Node.js 22 with npm, and Docker with Compose. Run these commands from a fresh checkout with an unused local Neo4j database and free ports 7690, 8000, and 5173.

```bash
git clone https://github.com/HSandz/scientific-network.git
cd scientific-network
git checkout data-v2
uv sync --locked --group dev --extra analysis --extra report
npm --prefix apps/research-explorer/frontend ci
cp .env.example .env
```

Set `NEO4J_PASSWORD` in `.env`. Use the production-compatible bundle below to run Navigator. The [separate research bundle](https://github.com/HSandz/scientific-network/releases/download/data-v2/research-trend-navigator-data-v2-candidate.tar.gz) contains the Phase 5 candidate (`enriched-eb4276f1526b`, 50,356 nodes and 243,343 edges), its analysis, and its completed evaluation summaries.

```bash
curl -fLO https://github.com/HSandz/scientific-network/releases/download/data-v2/research-trend-navigator-data-v2.tar.gz
curl -fLO https://github.com/HSandz/scientific-network/releases/download/data-v2/SHA256SUMS.txt
sha256sum -c --ignore-missing SHA256SUMS.txt
tar -xzf research-trend-navigator-data-v2.tar.gz
docker compose up -d --wait neo4j-enriched
BUNDLE="$PWD/research-trend-navigator-data-v2"
NEO4J_URI=bolt://127.0.0.1:7690 uv run --no-sync research-network enrich load-graph \
  --graph "$BUNDLE/graph/enriched-graph-v3.public.json.gz" \
  --public-manifest "$BUNDLE/MANIFEST.json" \
  --report reports/runs/public-data-v2-load.json
```

Start the API, then run the frontend command from another terminal.

```bash
PYTHONPATH=apps/research-explorer:src EXPLORER_NEO4J_URI=bolt://127.0.0.1:7690 \
  uv run --no-sync uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

```bash
npm --prefix apps/research-explorer/frontend run dev
```

Open [http://127.0.0.1:5173](http://127.0.0.1:5173). Graph browsing, precomputed analytics, and recorded Ask demos use the public graph and checked-in assets. Live custom Ask requests require an optional model endpoint. Abstract search and full source-evidence inspection require additional local artifacts. See the [application guide](apps/research-explorer/README.md#navigator-runtime-and-data).

## Repository guide

| Path | Contents |
| --- | --- |
| `apps/research-explorer/` | React frontend, FastAPI backend, and application tests |
| `src/scientific_network/` | Collection, enrichment, graph construction, analysis, evaluation, and GraphRAG |
| `configs/`, `queries/`, `data/manifests/` | Versioned parameters, Neo4j queries, and frozen provenance |
| `reports/` | Runtime data and published evaluation and analysis evidence |
| `docs/`, `report/`, `slides-assets/` | Course documentation, bilingual report, and presentation |
| `ops/`, `.github/workflows/` | Release tooling, deployment, and CI |

- [Course rubric](docs/final-exam/requirements.md), [technical specification](docs/final-exam/specification.md), and [documentation index](docs/README.md)
- [Graph schema](docs/graph-schema.md), [data dictionary](docs/data-dictionary.md), and [collection and source policy](docs/source-policy.md)
- [Network analysis, k-cores, and rich clubs](reports/final-exam/analysis-v3/README.md), and [model selection](reports/enrichment-v1/k1-model-selection.md)
- [Evaluation and reproducibility](docs/evaluation.md), [report build](report/latex/README.md), and [deployment](ops/azure/README.md)

## Licence and attribution

The code is [MIT-licensed](LICENSE). Project-authored data and analysis are [CC BY 4.0](LICENSE-DATA.md). OpenAlex, ROR, and Wikidata material retains CC0 terms. Wikipedia excerpts retain CC BY-SA 4.0 with attribution. See the [source policy](docs/source-policy.md) for redistribution limits.
