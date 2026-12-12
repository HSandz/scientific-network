# Evaluation methodology and results

Evaluation reports in this repository make the evidence and its limitations
inspectable. Unless a report explicitly says otherwise, LLM-reviewed labels are
**AI-assessed references, not human-verified ground truth**.

## 1. Enrichment quality (E4)

The E4 reports assess extracted entities, linked entities, and typed graph
relationships using frozen samples and evidence-backed reviewer judgements.

- [E4 v1](../reports/enrichment-v1/quality.md)
- [E4 v3](../reports/enrichment-v3/quality.md)

Read each report's denominators, sampling design, confidence intervals,
unverifiable cases, and relation-specific caveats. The v3 report is the current
enrichment quality summary; intermediate v2 outputs are not part of the public
submission tree.

## 2. GraphRAG question answering (K3)

The frozen QA benchmark compares configured answer systems against
deterministic graph-derived references for factual questions, with separate
treatment of global questions that do not have a single exact answer.

- [QA benchmark results](../reports/final-exam/qa-eval-v1/results.md)
- [K1 model-selection and answer-quality results](../reports/final-exam/k1-answer/results.md)

Citation validity and global answer comparisons include AI assessment. Sampling
intervals describe uncertainty over the selected questions; they do not
establish human-verified semantic correctness.

## 3. Main LLM review benchmark

The Main Benchmark contains 527 claim units and 100 paper annotations, each
reviewed by three model families: 1,881 accepted reviews in total.

- [Main evaluation report](../reports/data-quality-phase5-main-parallel-v1/main-report.md)
- [Machine-readable summary](../reports/data-quality-phase5-main-parallel-v1/main-summary.json)

Majority voting creates a three-model reference. The report includes
design-weighted claim estimates, paper-level extraction metrics, reviewer
agreement, reference sensitivity, and confidence-interval withholding reasons.

## 4. Existing topic-assignment verification

The topic verification run assesses 99 topic assignments already present in the
frozen graph, using three independent model-family reviews per assignment (297
accepted reviews).

- [Topic verification report](../reports/data-quality-phase5-topic-verification-v1/topic-verification-report.md)
- [Machine-readable summary](../reports/data-quality-phase5-topic-verification-v1/topic-verification-summary.json)

This is a positive-assignment verification study. It estimates the precision of
existing assignments and verification coverage; it does **not** measure topic
recall, missing topics, or overall taxonomy completeness.

## 5. Interpretation rules

- Agreement is not accuracy. Three LLMs can share evidence and model biases.
- Model-majority labels are not a substitute for independent human annotation.
- Sampling confidence intervals condition on the assigned labels and do not
  include evaluator error or correlated reviewer bias.
- Unverifiable and unresolved cases must be reported separately; do not silently
  count them as correct or incorrect.
- Do not compare unweighted sample proportions with design-weighted population
  estimates as if they were the same quantity.
- Structural graph integrity, source support, entity-linking precision, topic
  assignment precision, and question-answering quality are distinct measures.

Raw model responses, SQLite run state, and item-level audit records are retained
locally for review and are intentionally excluded from the public submission
tree. The public reports contain aggregate results and their methodology.

## Reproduction boundary

The Main Benchmark and Topic Assignment Verification use the frozen Phase 5
candidate `enriched-eb4276f1526b`, with 50,356 nodes and 243,343 edges.
[Dataset v2](https://github.com/HSandz/scientific-network/releases/tag/data-v2)
offers the candidate as a separate research bundle. The production-compatible
bundle uses deployed graph `enriched-cb371912e308`.

- The [Main Benchmark manifest](../reports/data-quality-phase5-main-parallel-v1/report-manifest.json)
  and [Topic Verification manifest](../reports/data-quality-phase5-topic-verification-v1/report-manifest.json)
  bind configuration, input and output hashes. A fresh clone can verify the
  published summary and report bytes. Exact rescoring requires the original candidate,
  frozen sample, private review packets and accepted-review exports at the bound paths.
- The held-out QA benchmark retains its [frozen questions and reference bindings](../data/manifests/qa-benchmark-v1/),
  factual scores and aggregate results. Raw system outputs, supplementary item
  text and judge packets require the original permitted local inputs.
  The supplementary item manifest SHA-256 is
  `6d848b87636d8d928984e74e672b2173ac60ca81ebf8e5663fac6deecf731f77`.
  The per-item results SHA-256 is
  `62ba36682cff40d7712ef961cc9a54734e7f492661c538189e22d128633ce733`.
- Exact v4 replay and enrichment audit rescoring require the original graph and
  source caches, reviewer packets, and completion exports. [The v4 reproduction guide](reproduce-remediation-v4.md)
  documents these prerequisites. The public graph carries redacted evidence and
  has a separate checksum.
- The enrichment development labels contain verbatim text spans. The public
  [label receipt](../data/manifests/enrichment-dev-labels-v1/receipt.json) retains
  their hash, counts, and annotation method. Exact development replay requires
  the local labels.
- The Topic Verification runner pins an earlier Main Benchmark manifest
  (`dfa11fec…`). The submitted Main Benchmark manifest (`4250b046…`) matches
  the completed Topic Verification report's input record. Its published
  aggregates can be verified by hash. Exact runner replay requires the original
  input revision and its corresponding code.
