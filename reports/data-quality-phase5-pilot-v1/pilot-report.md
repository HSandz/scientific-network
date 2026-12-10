# Phase 5.5 Calibration Pilot Report (30 Residual Items)

- **Pilot status**: `COMPLETE`
- **Canonical v5 preparation status**: `NOT_STARTED` (unchanged)
- **Main evaluation status**: `NOT_STARTED` (0 main labels, 0 new HTTP requests, no production/push)
- **Protocol / Config**: `phase5-eval-v5` (`a362645595b098854039449e460a1b7769063aadfe8e10ba5285115e69605b61`)
- **Sample freeze SHA-256**: `a8058afd2381f6405e4e9d79904572ff97f1b7c72b7657f158111c89bc811e9f`
- **Head commit**: `6760d13317a9c065a3dd24dbbc656a1bc3600680`
- **Remaining-budget invocations (Low effort)**: `7` / `11` (total incl. prior interrupted Medium attempt: `8` / `12`)

## 0. Effort Amendment & Prior Interruption Record

- **Reviewer / Adjudicator effort**: `low` (no fallback to medium; controller kept at `neon_medium_planner_hydrogen_medium_executor`)
- **Prior interrupted attempt**: `1` attempt in `reports/runs/phase5-pilot-v1` — First GPT claim attempt launched at Medium and intentionally interrupted; 0-byte last_message, zero valid labels, preserved untouched and never reused.

## 1. Reviewer Routing & Independence Summary

| Role | CLI / Alias | Effort | Reported Model(s) | Family | Routing Caveat |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `reviewer_a_claims` | `codex` (`gpt-6.2-sol`) | `low` | `gpt-6.2-sol` | `gpt` | Codex CLI configured with model_provider=9router; CLI alias/routing recorded without asserting upstream OpenAI revision. |
| `reviewer_b_claims` | `claude` (`opus`) | `low` | `claude-opus-5-5` | `claude` | None |
| `reviewer_a_papers` | `codex` (`gpt-6.2-sol`) | `low` | `gpt-6.2-sol` | `gpt` | Codex CLI configured with model_provider=9router; CLI alias/routing recorded without asserting upstream OpenAI revision. |
| `reviewer_b_papers` | `claude` (`opus`) | `low` | `claude-opus-5-5` | `claude` | None |
| `adjudicator_c_claims` | `agy` (`gemini-4-neon-low`) | `low` | `gemini-4-neon-low` | `gemini` | None |
| `adjudicator_c_claims` | `agy` (`gemini-4-neon-low`) | `low` | `gemini-4-neon-low` | `gemini` | None |
| `adjudicator_c_papers` | `agy` (`gemini-4-neon-low`) | `low` | `gemini-4-neon-low` | `gemini` | None |

## 2. Claim Calibration Results (22 Pilot Claims — Descriptive Only)

*(No population weights or Wilson CIs applied to the 2-per-task residual pilot.)*

- **Raw A/B agreement (all 22)**: `0.9545` (kappa=`0.9075630252100841` `defined`)
- **14 in-source claims A/B agreement**: `0.9286` (kappa=`0.0`)
- **8 factual insufficient-evidence claims A/B agreement**: `1.0000` (100% factual abstention compliance: `True`)
- **Disagreements adjudicated**: `1` (unresolved: `0`)

### Consensus Subgroup Summary

| Subgroup | Planned | Scorable | C | I | U | Decided Prec | Verified Frac | Unverif Rate | Bounds |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| All 22 pilot claims | 22 | 22 | 13 | 1 | 8 | 0.929 | 0.591 | 0.364 | [0.591, 0.955] |
| 14 in-source claims | 14 | 14 | 13 | 1 | 0 | 0.929 | 0.929 | 0.000 | [0.929, 0.929] |
| 8 independent factual claims | 8 | 8 | 0 | 0 | 8 | n/a | 0.000 | 1.000 | [0.000, 1.000] |

### Per-Task Consensus Counts (2 Items Each)

| Task | Estimand Type | C | I | U | Unknown-Sector Abst. |
| :--- | :--- | ---: | ---: | ---: | ---: |
| `addresses_task` | in_source | 2 | 0 | 0 | 0 |
| `affiliation_observation` | factual_strict | 0 | 0 | 2 | 0 |
| `applied_to` | in_source | 2 | 0 | 0 | 0 |
| `author_identity_assignment` | factual_strict | 0 | 0 | 2 | 0 |
| `cites` | factual_strict | 0 | 0 | 2 | 0 |
| `entity_linking` | in_source | 2 | 0 | 0 | 0 |
| `member_of` | in_source | 1 | 1 | 0 | 0 |
| `organization_sector` | factual_strict | 0 | 0 | 2 | 0 |
| `part_of` | in_source | 2 | 0 | 0 | 0 |
| `uses_dataset` | in_source | 2 | 0 | 0 | 0 |
| `uses_method` | in_source | 2 | 0 | 0 | 0 |

## 3. Blind Paper Reference & Comparator Results (8 Pilot Papers — Descriptive Only)

- **Reference status**: `model_assisted_adjudicated_reference` (model-assisted consensus/adjudicated, NOT human-verified gold)
- **Disputed papers adjudicated**: `8`
- **A vs B IAA**: occurrence exact F1=`0.6222222222222222`, relaxed F1=`0.6222222222222222`, normalized surface F1=`0.7289719626168224`, topic micro-F1=`0.8148148148148148`, mean Jaccard=`0.7083333333333334`

### Entity Comparator Performance vs Frozen Pilot Reference

| Variant | Exact Micro P | Exact Micro R | Exact Micro F1 | Relaxed Micro F1 |
| :--- | ---: | ---: | ---: | ---: |
| raw_encoder_mentions (8/8 compatible) | 0.500 | 0.667 | 0.571 | 0.636 |
| slm_verified_mentions (8/8 compatible) | 0.836 | 0.495 | 0.622 | 0.662 |

- **Graph-admitted entities (separate concept-level admission)**: `10` / `68` (coverage=`0.14705882352941177`)
- **Graph topics (16 assignable leaves, 8/8 compatible)**: micro P=`0.7`, R=`0.4375`, F1=`0.5384615384615384`, macro F1=`0.39629629629629626`, coverage=`1.0`
- **SLM-only ablation**: `not_evaluated_incompatible_no_offsets_pilot_excluded`

## 4. Acceptance Gates & Recommendation

| Gate | Passed | Detail |
| :--- | :--- | :--- |
| `30_of_30_per_reviewer` | `True` | claims A=22/22 B=22/22; papers A=8/8 B=8/8 |
| `v5_strict_validators` | `True` | independence=distinct_model_families_independent_sessions |
| `zero_tool_use_and_leakage` | `True` | All invocations verified tool_use_detected=false in empty /tmp workdirs |
| `all_reviewers_low_effort_verified` | `True` | Verified low effort flags on 7/7 reviewer/adjudicator sessions |
| `factual_abstention_compliance` | `True` | 8/8 insufficient-evidence factual claims returned UNVERIFIABLE across A, B, and consensus |
| `disagreements_resolved` | `True` | claims_disagreed=1, papers_disagreed=8 |
| `provider_routing_caveat_documented` | `True` | Reviewer A (Codex gpt-6.2-sol) routed via configured model_provider=9router; documented explicitly. |

**Recommendation**: `PROCEED_WITH_CAVEATS` — All 30 pilot items passed strict v5 validation, tool-free isolation, and 100% factual abstention compliance. Main benchmark remains blocked pending independent user authorization, 9router/Codex provider-independence review, and resolution of independent factual source coverage gaps (cites 0/40, author_identity 0/80, sector 0/40, affiliation full-triple 0/80).
