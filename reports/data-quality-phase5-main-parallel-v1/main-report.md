# Phase 5 — Main evaluation results

**Completed three-family LLM-reference evaluation, not human-verified gold.**

Frozen v5: 527 claims, 100 papers, 1,881 accepted Low-effort blind reviews, three distinct model-family roles. No additional inference, web acquisition, graph changes, or E4 sample expansion during scoring.

Majority: 276 correct, 11 incorrect, 240 unverifiable, 0 unresolved. Decided-sample correctness: 96.17%, not all-graph accuracy.
Agreement: 513/527 unanimous, Fleiss kappa 0.9661.
Paper reference: 1112 exact entity occurrences and 179 leaf-topic assignments.

## Claim-level support and linking

Design-weighted decided precision is C/(C+I). Verified fraction includes unverifiable/unresolved in the denominator. Unknown-sector abstentions excluded from the sector estimand. Counts are unweighted. Eight relation tasks measure accepted-edge evidence support, not global recall or independent factual correctness.

| Task | N | C | I | U | Unresolved | Weighted decided precision | 95% CI | Weighted verified fraction |
|---|---:|---:|---:|---:|---:|---:|---|---:|
| addresses_task | 30 | 29 | 1 | 0 | 0 | 97.64% | 93.03% – 100.00% | 97.64% |
| affiliation_observation | 80 | 0 | 0 | 80 | 0 | N/A | N/A (zero_denominator) | 0.00% |
| applied_to | 30 | 30 | 0 | 0 | 0 | 100.00% | 100.00% – 100.00% | 100.00% |
| author_identity_assignment | 80 | 0 | 0 | 80 | 0 | N/A | N/A (zero_denominator) | 0.00% |
| cites | 40 | 0 | 0 | 40 | 0 | N/A | N/A (zero_denominator) | 0.00% |
| entity_linking | 50 | 43 | 7 | 0 | 0 | 89.63% | 81.89% – 97.38% | 89.63% |
| evaluated_on | 31 | 31 | 0 | 0 | 0 | 100.00% | 100.00% – 100.00% | 100.00% |
| member_of | 30 | 30 | 0 | 0 | 0 | 100.00% | 100.00% – 100.00% | 100.00% |
| organization_sector | 40 | 0 | 0 | 40 | 0 | N/A | N/A (zero_denominator) | 0.00% |
| part_of | 40 | 40 | 0 | 0 | 0 | 100.00% | 100.00% – 100.00% | 100.00% |
| related_to | 16 | 16 | 0 | 0 | 0 | 100.00% | 100.00% – 100.00% | 100.00% |
| uses_dataset | 30 | 30 | 0 | 0 | 0 | 100.00% | N/A (singleton_noncensus_stratum) | 100.00% |
| uses_method | 30 | 27 | 3 | 0 | 0 | 90.72% | 79.96% – 100.00% | 90.72% |

Combined eight relation frames: 233/237 sample support (98.31%), design-weighted decided support 94.84%. Pool uses task-prefixed strata and population weights.

Independent factual accuracy is not estimable: all 240 factual claims abstained; eight of them are unknown-sector abstentions. Do not interpret this as 0% factual accuracy. Correctness bounds are retained in JSON. Census intervals have zero sampling variance; singleton noncensus strata withhold intervals. Boundary-degenerate linearization intervals do not imply perfect truth.

## Reviewer agreement

| Scope | N | Unanimous | Split | All distinct | Fleiss kappa |
|---|---:|---:|---:|---:|---:|
| all | 527 | 513 | 14 | 0 | 0.9661 |
| in_source | 287 | 273 | 14 | 0 | 0.6500 |
| independent_factual | 240 | 240 | 0 | 0 | Undefined |

| Pair | Claim agreement | Cohen kappa | Exact entity F1 | Relaxed entity F1 | Topic F1 | Topic exact sets |
|---|---:|---:|---:|---:|---:|---:|
| gpt__claude | 97.72% | 0.9565 | 66.95% | 73.64% | 86.02% | 58/100 |
| gpt__gemini | 97.91% | 0.9603 | 82.84% | 88.12% | 89.40% | 68/100 |
| claude__gemini | 99.05% | 0.9817 | 69.79% | 75.21% | 86.96% | 61/100 |

## Paper extraction and topic classification

Primary: exact occurrence-level spans and design-weighted micro ratio-of-totals. Topic classification uses 16 assignable leaves. Relaxed one-to-one span matching and normalized unique surfaces are secondary.

| Comparator | Weighted precision | Weighted recall | Weighted micro F1 | Sample F1 |
|---|---:|---:|---:|---:|
| Encoder-only | 40.15% | 48.28% | 43.84% | 43.05% |
| Encoder+SLM | 71.85% | 33.61% | 45.79% | 44.93% |
| Graph topics | 72.70% | 39.82% | 51.46% | 51.80% |

| Entity type | Encoder P | R | F1 | Encoder+SLM P | R | F1 |
|---|---:|---:|---:|---:|---:|---:|
| Method | 49.05% | 43.71% | 46.22% | 70.72% | 31.75% | 43.82% |
| Task | 41.59% | 52.27% | 46.32% | 72.55% | 30.69% | 43.13% |
| Dataset | 16.28% | 85.15% | 27.34% | 76.75% | 80.22% | 78.45% |

Graph topic macro-F1: 49.39%; weighted coverage: 84.99%.
Normalized unique-surface graph admission coverage (sample diagnostic): 14.08%; not global KG recall.
Encoder+SLM minus encoder-only (paired point estimates): precision +31.71 pp, recall -14.67 pp, f1 +1.96 pp. This is not a statistical significance claim.

| Reference sensitivity | Encoder F1 | Encoder+SLM F1 | Topic F1 |
|---|---:|---:|---:|
| majority_2_of_3 | 43.84% | 45.79% | 51.46% |
| unanimous_3_of_3 | 41.31% | 52.74% | 50.57% |
| union_1_of_3 | 46.36% | 42.04% | 49.59% |
| gpt | 44.44% | 43.05% | 51.92% |
| claude | 45.70% | 52.19% | 47.88% |
| gemini | 42.43% | 43.65% | 51.91% |

Full per-type/per-leaf metrics, CIs and withholding reasons, reference sensitivity, and claim-task agreement are in main-summary.json.

## Frozen graph structural quality

13,617 papers; 50,356 nodes; 243,343 edges; 160,576 evidence records. Unique IDs; zero dangling endpoints and evidence references. Structural integrity is distinct from semantic accuracy.

## Methodological notes

- Model-majority reference, not human gold. Agreement includes easy factual abstentions; in-source agreement reported separately. GPT is configured through 9router; upstream model identity is not independently exposed. Gemini isolation waived; no detected tool use.
- Sampling intervals condition on fixed reviewer labels and do not include model error. Reference sensitivity is descriptive.
- SLM-only excluded (2/100 overlapping papers, no occurrence offsets); no complete three-way ablation. E4 extension not executed; exact E4 requirements not claimed met.
- No graph promotion/deployment or new inference.

## Reproduction

Run .venv/bin/python scripts/phase5_score_main.py after strict majority export. Report manifest binds frozen inputs, script and results. Detailed evidence and references remain private in the run directory.
