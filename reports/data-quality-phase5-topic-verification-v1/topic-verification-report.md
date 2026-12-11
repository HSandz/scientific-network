# Phase 5 graph topic assignment verification

Run `phase5-topic-assignment-verification-v1` evaluated the frozen candidate assignments from `enriched-eb4276f1526b` using `taxonomy-release-v1`.
Accepted reviews **297/297**. Complete reviewer triplets **99/99**.

Three fresh Low-effort AI reviewer sessions judged each assignment against its frozen title and approved abstract. Conditional verified precision is supported divided by decidable assignments. Verification coverage, confirmed support, unverifiable and unresolved rates use all candidate assignments as their denominator. The unanimous analysis classifies every split complete triplet as unresolved.

Weighted estimates use paper totals within the frozen strata. Intervals use stratified SRSWOR Taylor linearization with finite-population correction. Topic-free strata contribute known zero totals and variance. Intervals condition on reviewer judgments and cover sampling variation.

Overall and per-topic estimates require complete triplets for every candidate in the reported domain. While the run is incomplete, agreement uses available paired or complete-triplet judgments and may reflect completion order. AI judgments and abstract scope limit interpretation.

Gemini's CLI exposes tools despite its isolation controls. The runner rejects detected tool invocations or work-directory contamination. GPT's CLI may expose only the configured alias.

## Outcome sensitivity

### majority 2 of 3

| Supported | Not supported | Unverifiable | Unresolved | Awaiting complete triplet |
| ---: | ---: | ---: | ---: | ---: |
| 67 | 31 | 1 | 0 | 0 |

| Metric | Unweighted | Weighted | Weighted 95% CI or reason |
| --- | ---: | ---: | --- |
| conditional verified precision | 68.4% | 69.5% | 59.0% to 80.1% |
| verification coverage | 99.0% | 99.1% | 97.3% to 100.0% |
| unverifiable rate | 1.0% | 0.9% | 0.0% to 2.7% |
| unresolved rate | 0.0% | 0.0% | zero observed linearized variance in noncensus design |
| confirmed support rate | 67.7% | 68.9% | 58.5% to 79.3% |

| Topic | Candidates | Complete | Supported | Weighted verified precision | Weighted coverage |
| --- | ---: | ---: | ---: | ---: | ---: |
| Causal inference | 2 | 2 | 1 | 50.0% | 100.0% |
| Computer vision | 4 | 4 | 4 | 100.0% | 100.0% |
| Efficient machine learning systems | 7 | 7 | 5 | 70.8% | 100.0% |
| Generative modeling | 7 | 7 | 5 | 79.0% | 100.0% |
| Graph machine learning | 6 | 6 | 5 | 89.3% | 100.0% |
| Multi-agent systems | 3 | 3 | 2 | 76.6% | 100.0% |
| Multimodal learning | 7 | 7 | 5 | 78.3% | 86.5% |
| Natural language processing and language models | 4 | 4 | 3 | 70.8% | 100.0% |
| Optimization and learning theory | 2 | 2 | 2 | 100.0% | 100.0% |
| Planning and reasoning | 5 | 5 | 4 | 82.9% | 100.0% |
| Probabilistic and Bayesian learning | 4 | 4 | 2 | 54.7% | 100.0% |
| Reinforcement learning | 8 | 8 | 7 | 83.3% | 100.0% |
| Representation learning | 29 | 29 | 12 | 42.0% | 100.0% |
| Information retrieval and recommendation | 0 | 0 | 0 | — | — |
| Robotics and embodied AI | 2 | 2 | 1 | 47.9% | 100.0% |
| Trustworthy machine learning | 9 | 9 | 9 | 100.0% | 100.0% |

### unanimous 3 of 3

| Supported | Not supported | Unverifiable | Unresolved | Awaiting complete triplet |
| ---: | ---: | ---: | ---: | ---: |
| 58 | 24 | 0 | 17 | 0 |

| Metric | Unweighted | Weighted | Weighted 95% CI or reason |
| --- | ---: | ---: | --- |
| conditional verified precision | 70.7% | 71.3% | 59.4% to 83.1% |
| verification coverage | 82.8% | 83.4% | 74.9% to 91.8% |
| unverifiable rate | 0.0% | 0.0% | zero observed linearized variance in noncensus design |
| unresolved rate | 17.2% | 16.6% | 8.2% to 25.1% |
| confirmed support rate | 58.6% | 59.4% | 48.5% to 70.3% |

| Topic | Candidates | Complete | Supported | Weighted verified precision | Weighted coverage |
| --- | ---: | ---: | ---: | ---: | ---: |
| Causal inference | 2 | 2 | 1 | 50.0% | 100.0% |
| Computer vision | 4 | 4 | 3 | 100.0% | 69.3% |
| Efficient machine learning systems | 7 | 7 | 3 | 57.7% | 69.0% |
| Generative modeling | 7 | 7 | 4 | 76.2% | 88.2% |
| Graph machine learning | 6 | 6 | 5 | 100.0% | 89.3% |
| Multi-agent systems | 3 | 3 | 2 | 100.0% | 76.6% |
| Multimodal learning | 7 | 7 | 5 | 78.3% | 86.5% |
| Natural language processing and language models | 4 | 4 | 3 | 70.8% | 100.0% |
| Optimization and learning theory | 2 | 2 | 2 | 100.0% | 100.0% |
| Planning and reasoning | 5 | 5 | 4 | 82.9% | 100.0% |
| Probabilistic and Bayesian learning | 4 | 4 | 2 | 54.7% | 100.0% |
| Reinforcement learning | 8 | 8 | 6 | 80.0% | 83.3% |
| Representation learning | 29 | 29 | 8 | 42.1% | 70.6% |
| Information retrieval and recommendation | 0 | 0 | 0 | — | — |
| Robotics and embodied AI | 2 | 2 | 1 | 47.9% | 100.0% |
| Trustworthy machine learning | 9 | 9 | 9 | 100.0% | 100.0% |

## Reviewer agreement

Fleiss’ κ **0.744**. Unanimity **82.8%**.

| Reviewer | Supported | Not supported | Unverifiable |
| --- | ---: | ---: | ---: |
| gpt | 70 | 28 | 1 |
| claude | 67 | 31 | 1 |
| gemini | 62 | 37 | 0 |

| Pair | Paired assignments | Observed agreement | Cohen’s κ |
| --- | ---: | ---: | ---: |
| gpt/claude | 99 | 88.9% | 0.743 |
| gpt/gemini | 99 | 84.8% | 0.664 |
| claude/gemini | 99 | 91.9% | 0.824 |

The JSON summary contains all per-topic estimates, interval withholding reasons, and denominators.
