# Phase 5.1 preparation review — v2

**Status: preparation-only, verified offline; not authorized to evaluate.**

- evaluation_status: NOT_STARTED
- real_review_labels: 0
- real_semantic_metrics: not_measured
- targeted_risk_sample: none
- pilot_status: NOT_RUN

## Scope and preservation

The original preparation implementation and reports are preserved at commit
`45e29cba13b6cbd0230d20aca73ddf5561bfa891` and under
`reports/data-quality-phase5-v1/`. Reviewed protocol:
`configs/evaluation-phase5-v2.yaml`. Local packet outputs are under
`data/processed/data-quality-phase5-v2/` (ignored, restricted).
The 527 claim units, 100 paper reference units, and 30 pilot units are exactly
the same as v1, in the same order and with identical sampling weights and
strata. The only difference in the frozen sample JSON is the description of
the paper-reference estimand (16 assignable leaves, four hierarchy parents).
All protected graph and historical artifact hash checks passed.

## Review corrections

- Removed topic-prediction-derived strata, selection weights and quarantine
  flags from blind reference packets; reference annotations remain null.
  The frozen sample manifest retains the sampling design for later scoring.
- Included the complete frozen taxonomy definitions and annotation rules:
  16 leaves and four parents. Only leaves are direct topic labels.
- Verified actual source package members against their pinned manifests,
  the frozen reference graphs and the local Wikipedia lead snapshot.
  Missing SQLite evidence now fails closed; supplementary source references
  and evidence depth are preserved. A Wikipedia lead is construction-source
  evidence, not independent corroboration.
- Decided verdicts require a valid supplied evidence reference. Unknown
  sectors are abstentions, excluded from known-sector precision. Fixed weighted
  unverifiable rates and correctness bounds. For complete stratified claim
  designs, ratio intervals use finite-population SRSWOR linearization; if a
  noncensus stratum has one sampled unit, variance cannot be estimated and
  the interval is withheld. Intervals are conditional on reviewer labels,
  not estimates of reviewer error. Bootstrap without design metadata is
  diagnostic only. No global identity or cluster metrics are reported as
  measured merely because a reference is supplied.
- Preparation refuses existing output directories and validation rejects
  unexpected private output files. Clean-clone tests do not require private
  packets.

## Verification

- Independent v2 validation: exit 0.
- Replayed with PYTHONHASHSEED=42 versus 17: 30/30 local files and 6/6 generated
  aggregate JSON files byte-identical.
- Main and pilot blind reference packets: 100 and 8, respectively; no topic
  stratum, design weights, predictions or labels, correct taxonomy content.
- Claim packets: 527 main and 22 pilot; all verdicts null. No verdict files.
- Focused regressions: 16 passed.
- Full offline suite (tests and Explorer backend tests; live Neo4j tools test
  deselected): 1,156 passed, 37 skipped, 1 deselected, 2 warnings. The skips
  include backend integration cases requiring the unavailable local Neo4j
  on port 7690. This is not a new live integration or deployment verification.
- All 15 protected input hashes passed.

## Before any real evaluation

Do not interpret packet or source-locator availability as independent proof.
The 40 organization-sector claim packets have metadata but no locally supplied
evidence reference; they require source preparation or an explicit abstention.
Author identity, affiliation, and citation checks still require independent
publisher or comparable source evidence for a factual-correctness estimand.
The reference-paper scorers currently give descriptive, unweighted sample
statistics (entity matching deduplicates surface/type per paper); implement
and verify design-weighted paper-level inference and occurrence-level span
matching before making population or mention-level claims. Complete reference
and adjudication inputs, evaluator validation, and E4 extension remain future
work. The execution gate is unchanged. No evaluation labels or performance
claims were produced.

## Reproduce without overwriting

Run from the repository root with the locked environment and unused output
directories:

```sh
UV_OFFLINE=1 PYTHONHASHSEED=17 uv run --locked python -m scientific_network.evaluation.phase5_cli prepare --config configs/evaluation-phase5-v2.yaml --local-output data/processed/data-quality-phase5-v2-new --report-output reports/runs/phase5-v2-new
UV_OFFLINE=1 uv run --locked python -m scientific_network.evaluation.phase5_cli validate --config configs/evaluation-phase5-v2.yaml --local-output data/processed/data-quality-phase5-v2-new --report-output reports/runs/phase5-v2-new
```

The generated aggregate artifact manifest pins the actual verified outputs.
