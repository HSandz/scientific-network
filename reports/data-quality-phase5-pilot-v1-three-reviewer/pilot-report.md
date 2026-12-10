# Three-Reviewer Majority-Vote Pilot

**Status:** COMPLETE — 30 frozen pilot items only. Main benchmark NOT STARTED.

## Method

- Three independent model families: GPT-6.2 Sol Low, Claude Opus 5.5 Low, Gemini 4 Neon Low.
- GPT and Claude outputs were retained from the completed Low pilot. Gemini C was newly run in two fresh sessions: claims-only and blind-paper-only.
- Gemini C received the same role-specific frozen inputs as A/B, without A/B outputs, previous Gemini adjudications, predictions for blind annotation, or main-sample items.
- Final decisions use deterministic 2-of-3 voting. No adjudicator was used. Three different claim verdicts are UNRESOLVED.
- Historical Gemini adjudications were excluded because those sessions had seen A/B outputs.
- This is a model-assisted consensus reference, not human-verified ground truth.

## Execution

| Item | Result |
|---|---:|
| Claim units per reviewer | 22/22 |
| Paper annotations per reviewer | 8/8 |
| New Gemini reviewer sessions | 2 |
| Effort for all three families | Low |
| Tool-use detected | 0 |
| Total invocations incl. prior interrupted Medium attempt | 10/12 |
| New HTTP requests | 0 |
| Human annotation | Not performed |

## Claim majority votes

| Verdict | Items |
|---|---:|
| CORRECT | 14 |
| INCORRECT | 0 |
| UNVERIFIABLE | 8 |
| UNRESOLVED | 0 |

- Unanimous 3/3: 21; majority 2/3: 1; no majority: 0.
- The sole split was MEMBER_OF: GPT voted INCORRECT; Claude and independent Gemini voted CORRECT. Majority = CORRECT. The earlier dependent Gemini adjudication had selected INCORRECT; it is excluded from the vote.
- Three-rater Fleiss' kappa (3 verdict categories): 0.9370829361296471.
- Pairwise claim agreement:
  - A_vs_B: raw agreement 0.955; Cohen's kappa 0.9075630252100841.
  - A_vs_C: raw agreement 0.955; Cohen's kappa 0.9075630252100841.
  - B_vs_C: raw agreement 1.000; Cohen's kappa 1.0.

- Independent factual claims: 8/8 were UNVERIFIABLE by all three. No factual precision estimate is available.
- Per-task majority verdict counts:
  - addresses_task: CORRECT=2
  - affiliation_observation: UNVERIFIABLE=2
  - applied_to: CORRECT=2
  - author_identity_assignment: UNVERIFIABLE=2
  - cites: UNVERIFIABLE=2
  - entity_linking: CORRECT=2
  - member_of: CORRECT=2
  - organization_sector: UNVERIFIABLE=2
  - part_of: CORRECT=2
  - uses_dataset: CORRECT=2
  - uses_method: CORRECT=2

## Blind paper annotations

- Majority reference status: three_llm_majority_vote_reference_not_human_verified.
- Papers with complete majority status: 8/8.
- Entity occurrences retained by 2/3 or 3/3: 85; vote distribution: {3: 41, 2: 44}.
- Topic labels retained by 2/3 or 3/3: 13; vote distribution: {3: 11, 2: 2}; three one-vote labels were not accepted.
- Twelve entity occurrences received only one vote and were not accepted. GPT/Claude/Gemini annotated 93/42/88 occurrences respectively; the majority reference retained 85.
- Pairwise annotation agreement:
  - A_vs_B: exact entity-occurrence F1 0.6222222222222222; normalized surface F1 0.7289719626168224; topic micro-F1 0.8148148148148148; mean Jaccard 0.7083333333333334.
  - A_vs_C: exact entity-occurrence F1 0.9281767955801105; normalized surface F1 0.9076923076923077; topic micro-F1 0.8461538461538461; mean Jaccard 0.7708333333333334.
  - B_vs_C: exact entity-occurrence F1 0.6307692307692307; normalized surface F1 0.7524752475247525; topic micro-F1 0.9629629629629629; mean Jaccard 0.9375.

## Existing pipeline vs majority reference (8-paper pilot only)

- Raw encoder: exact occurrence P=0.46774193548387094, R=0.6823529411764706, F1=0.5550239234449761.
- Encoder + SLM: exact occurrence P=0.8, R=0.5176470588235295, F1=0.6285714285714286.
- Graph topics: micro P=0.6, R=0.46153846153846156, F1=0.5217391304347826; macro F1=0.34074074074074073.

## Interpretation and limitations

- Majority voting reduces dependence on one adjudicator but does not establish truth: models can share training-data, taxonomy and reasoning biases.
- Pairwise agreement and Fleiss kappa are pilot diagnostics, not corpus-wide reliability estimates.
- GPT was routed through configured 9router; upstream provider/model independence cannot be cryptographically established from the CLI alias alone.
- All independent factual claims lacked sufficient independent evidence and remained UNVERIFIABLE.
- The earlier A/B-dependent Gemini adjudicated reference exactly matched the new independent majority on only 1/8 entity sets and 5/8 topic sets. This illustrates why the previous adjudicator outputs were excluded.
- Eight papers are too few for population-level entity/topic performance claims; metrics are descriptive only.
- No SLM-only ablation was run. No human validation was performed.
- Main benchmark NOT STARTED; graphs unchanged; no commit or push.

Detailed labels, source excerpts and session receipts remain in the local-restricted run directory reports/runs/phase5-pilot-v1-three-reviewer/.
