# Data dictionary

This document describes the current public graph contract. Historical collection
and correction workspaces are retained locally, not duplicated in the submission
tree.

## Corpus

- 13,617 AAAI and IJCAI main-track papers, 2021–2025.
- Bibliographic and authorship metadata reconciled with OpenAlex.
- Official proceedings rosters define the corpus boundary.
- Abstract text is used locally for extraction and retrieval; the public data
  release does not redistribute abstracts or full-text PDFs.

The frozen source, roster, split, and evaluation manifests are under
[data/manifests/](../data/manifests/). The importable graph archive and checksums
are published in the [data-v1 release](https://github.com/HSandz/scientific-network/releases/tag/data-v1).

## Node types

| Label | Meaning | Identity / key fields |
|---|---|---|
| Paper | In-scope conference paper | Stable roster paper ID, DOI/OpenAlex ID where available, year, venue |
| Researcher | Resolved author identity | OpenAlex author ID; ORCID when available |
| Organization | Affiliation or research organization | OpenAlex/ROR/Wikidata identifiers where available |
| Venue | AAAI or IJCAI | Stable venue ID |
| Topic | Frozen topic-classification label | Taxonomy topic ID |
| Method | Research method or model | Typed normalized ID; mention and source evidence |
| Task | Research problem or task | Typed normalized ID; mention and source evidence |
| Dataset | Dataset or benchmark | Typed normalized ID; mention and source evidence |

## Relationship types

The frozen v4 base graph includes authorship, co-authorship, organization
affiliation/collaboration, citations, and paper-topic membership.

The enrichment layer adds typed paper-to-entity and entity-to-entity relations:

- USES_METHOD
- ADDRESSES_TASK
- USES_DATASET
- APPLIED_TO
- EVALUATED_ON
- PART_OF
- MEMBER_OF
- RELATED_TO

The exact direction, domain/range, evidence requirements, and cardinality rules
are defined in the [graph schema](graph-schema.md).

## Evidence and provenance

An extracted mention or edge should retain, where applicable:

- source paper ID and evidence-record ID;
- evidence kind (extracted, structured source, or aggregated);
- text scope and character offsets for local abstract evidence;
- source URL, revision ID, or upstream identifier;
- extractor/normalizer version and confidence;
- support count and supporting paper IDs for aggregated relations;
- graph and configuration version.

A derived relationship must not be presented as a directly observed source fact.
In particular, organization-topic interest is computed from organization
affiliations and paper-level topic/method/task evidence rather than asserted as
an independent extracted fact.

## Graph snapshots

| Snapshot | Nodes | Edges | Purpose |
|---|---:|---:|---|
| Frozen v4 base | 47,875 | 225,731 | Corpus, identity, authorship, collaboration, citation, and topic graph |
| Enriched application graph | 50,144 | 242,048 | v4 plus research methods, tasks, datasets, and typed relations |

The enriched application graph version is enriched-cb371912e308. The v4 release
summary and audit caveats are in [reports/release-v4/](../reports/release-v4/README.md).

## Analysis outputs

The Navigator consumes the precomputed trend, ranking, and community outputs in [analysis v2](../reports/final-exam/analysis-v2/README.md). [Analysis v3](../reports/final-exam/analysis-v3/README.md) documents the supplementary k-core and rich-club results. [GraphRAG assets](../reports/final-exam/rag-v1/) include descriptions, community reports, and recorded demos.
