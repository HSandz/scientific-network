# Frozen base graph — release v4

The v4 base graph is the immutable foundation for the Research Trend Navigator.

| Property | Value |
|---|---:|
| Graph version | <code>release-d3c788c3114a</code> |
| SHA-256 | <code>6f665a946cec7473889a09e883a3ef88469de867cb1054d6a3b145239ea59c90</code> |
| Papers | 13,617 |
| Nodes | 47,875 |
| Edges | 225,731 |
| Researchers | 32,189 |
| Organizations | 2,047 |

The enriched graph is a separately versioned layer over this frozen base. See the [root README](../../README.md) for enriched-graph counts and the deployed application.

## Quality audit

The prospective v4 edge audit judged **193/200 sampled edges supported (96.50%)**, with a Wilson 95% interval of **92.95%–98.29%**. One item was judged incorrect and six were unverifiable. The result is an AI-agent assessment; human validation and evaluator independence were not established.

The audit does not establish global edge recall or independent factual correctness. Affiliation coverage remains 73.71%, below the project's 80% target. Historical topic-label precision is 68.63%; topic coverage is 85.00%.

## Reproducibility artifacts

- <code>content-freeze-v4.json</code> — graph identity and content hash.
- <code>graph-summary.json</code> — node, edge and evidence inventory.
- <code>analysis.json</code> — frozen full-projection metrics used by the Explorer.
- <code>audit-results-agent-v2.json</code> — aggregate prospective audit results.
- <code>historical-topic-reuse-v2.json</code> — exact conditions for reusing the historical topic evaluation.

The redacted public graph export, its manifest and import instructions are published in the [data-v1 GitHub Release](https://github.com/HSandz/scientific-network/releases/tag/data-v1). Raw source caches, reviewer packets, local database volumes and private run artifacts are intentionally excluded from the public repository.
