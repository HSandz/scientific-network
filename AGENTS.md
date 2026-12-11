# Contributor guidance

## Project overview

Read the root README first. This repository contains the Research Trend Navigator course project: a scientific knowledge graph, network analysis, and a GraphRAG exploration application over AAAI/IJCAI main-track papers from 2021–2025.

For task-specific context, consult only the relevant files:
- Course scope and rubric: docs/final-exam/
- Graph semantics: docs/graph-schema.md
- Data rights: docs/source-policy.md and LICENSE-DATA.md
- Application: apps/research-explorer/README.md
- Evaluation: aggregate reports under reports/

## Scientific and data integrity

- Do not modify frozen graph releases, source manifests, benchmark samples, or accepted evaluation results without an explicit versioned change.
- Never merge researchers by normalized name alone.
- Preserve evidence provenance, graph/config versions, and the distinction between observed, inferred, curated, and derived relationships.
- Label LLM-generated or LLM-assessed results honestly. They are not human-verified ground truth.
- Do not commit credentials, .env, database volumes, model weights, restricted source data, raw reviewer responses, or local run artifacts.
- Respect third-party licences. Public availability does not imply redistribution permission.

## Development

- Python dependencies are managed with uv; keep uv.lock synchronized with pyproject.toml.
- Frontend code is under apps/research-explorer/frontend/.
- Backend code is under apps/research-explorer/backend/.
- Shared Python modules are under src/scientific_network/.
- Use focused tests for the changed area. Do not run the full test suite unless requested or necessary.
- Preserve unrelated user changes. Never use destructive Git commands such as git reset --hard or git clean.
- Stage explicit paths only. Never use git add -A in a working tree containing unrelated work.
- Do not deploy, restart production services, mutate graph databases, or push changes unless explicitly requested.

## Submission repository

Keep the public tree focused on source code, required configuration and manifests, runtime analysis assets, aggregate evaluation reports, report sources, and final presentation files. Internal work logs, prompt drafts, intermediate outputs, and operator scripts belong in local ignored paths.

Keep local originals of demo caches and entity descriptions out of commits when
they contain restricted excerpts. Use the redacted public artifacts as the
reference for changes to the published replay fixtures.
