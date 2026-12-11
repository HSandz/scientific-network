# Selected project decisions

This is a concise record of decisions that materially define the submitted Research Trend Navigator. The complete dated decision history is retained in local working files and is not part of the public submission tree.

## D040 — Freeze the base graph

The 2021–2025 AAAI and IJCAI main-track corpus contains 13,617 papers. The v4 base graph, <code>release-d3c788c3114a</code>, is frozen and remains unchanged. Corrections and enrichment are versioned separately; the base graph's evidence and metrics must not be silently rewritten.

## D042 — Final-exam application scope

The final-exam project is a research-trend application over the same 13,617 papers. It adds text-derived methods, tasks and datasets and organization facts to the frozen v4 graph, without adding papers, venues or years. The Research Explorer is extended rather than replaced. Model selection and quality evaluation are documented in the final-exam specification and aggregate reports.

## D043 — Production model exception

Qwen3.5-4B (4.66B total parameters) remains the selected course model. The deployed Ask runtime uses <code>qwen/qwen3.5-9b</code> (9.65B) through OpenRouter under an explicit production-only exception. This runtime exceeds the course's 9B limit. Frozen benchmark scores and recorded demonstrations are not evaluations of the hosted production runtime.

## D047 — Bounded graph-tool loop for Ask

Ask uses one bounded tool-use loop, one answer writer and a typed result contract. It exposes read-only graph tools, retrieved evidence, graph-derived results and citations. The UI may display observable execution traces, but must not claim to expose private model chain-of-thought.

## D048 — Public graph-data release

The <code>data-v1</code> GitHub Release contains a redacted public export of the enriched graph, a manifest and import instructions. The export preserves stable graph identifiers while applying the documented public-data redaction rules. Raw source caches, credentials, model files and database volumes are not included in the repository.

## D050 — Network core analysis

The original Vietnamese rubric's S3 requirement asks for the network's core (hạt nhân), not only key individuals. Supplementary analysis v3 therefore computes k-core decomposition, strict repeated-collaboration cores and rich-club statistics for the researcher and organization networks. These results are reported separately and are not currently exposed as a full application view.

## Evaluation and disclosure policy

- LLM-assessed results must be labelled as AI-assessed; they are not human annotations or independently verified gold labels.
- Sampling confidence intervals describe sampling uncertainty and do not account for evaluator error or shared-model bias.
- Unverifiable and unresolved items must remain visible in denominators and interpretation.
- A benchmark score based on graph-derived references measures graph agreement, not independent factual truth.
