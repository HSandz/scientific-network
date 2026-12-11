# WORK-2026-12-11-001 — Phase 5 topic assignment verification

| Field | Value |
| --- | --- |
| Status | completed implementation and launch. Evaluation running |
| Recorded | 2026-12-11T10:12:04+07:00 (Asia/Bangkok) |
| Work performed | 2026-12-11 |
| Contributor | Codex |
| Git state | Base `ea6532c`. Existing uncommitted files preserved |

## Objective

Run independent AI verification of the frozen paper-topic assignments against the approved title and abstract.

## Changes and findings

- [Frozen input and output contract](../../src/scientific_network/evaluation/phase5_topic_protocol.py), [SQLite runner](../../src/scientific_network/evaluation/phase5_topic_verification.py), [aggregate metrics](../../src/scientific_network/evaluation/phase5_topic_scoring.py), and [focused tests](../../tests/test_phase5_topic_verification.py).
- Reconciled all 100 papers and 99 assignments against the canonical receipts and accepted `HAS_TOPIC` edges from `enriched-eb4276f1526b`. Verified the annotation hashes, paper strata, sampling weights and 16 leaves. The sample and taxonomy hashes are `a8058afd2381f6405e4e9d79904572ff97f1b7c72b7657f158111c89bc811e9f` and `7df4f6ad223a777be91db05f3567eaac904b0deba36d84dcaac08cff5d725ee4`.
- Cross-checked the completed Main Benchmark reviewer pins. The frozen prompts, queues, packets, private raw and result files, per-attempt receipts and SQLite event log are in `reports/runs/phase5-topic-assignment-verification-v1/`.

## Verification

| Check | Outcome |
| --- | --- |
| `UV_OFFLINE=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PYTHONDONTWRITEBYTECODE=1 uv run --no-sync pytest -q -p no:cacheprovider tests/test_phase5_topic_verification.py tests/test_phase5_parallel.py -k 'topic_verification or test_17_cli_commands or test_39_gemini_tool_events or test_45_structured_claude_quota or test_51_agy_individual_quota or test_52_gemini_quota_probe'` | Exit 0. 36 passed, 47 deselected. |
| `dry-run` and `preflight --accept-unisolated-gemini-risk` | Exit 0. 297 reviews planned, 0 model calls, 5 slots per provider, 15 total. AGY quota probe OK. GPT and Claude quota probes unavailable. Private run directory 0700, SQLite 0600. |
| Detached `start --accept-unisolated-gemini-risk` | Initial nohup process exited before dispatch. The setsid launch started at 10:10:54 +07:00 with PID `3537289`. Initial SQLite state was 99 pending per provider. At 10:12:04 +07:00, GPT 30 completed/64 pending, Claude 25/66 with 3 terminal schema failures, and Gemini 14/80, each with 5 live sessions. No provider was quota-blocked. |
| Launch integrity and `score` | Re-parsed the first 24 accepted results from raw streams and checked receipt and result hashes against SQLite. The aggregate snapshot at 10:12:04 contained 69 accepted reviews and 12 complete triplets. Verified both aggregate output hashes. |
| Preservation | `git diff --check` passed. Main Benchmark runner, config, tests and run manifest hashes matched their starting values. The existing dirty status and journal index were preserved. No full-suite tests, commits or pushes. |

## Decisions and limitations

Paper-cluster estimates use the frozen design and finite-population correction. Topic-free strata have known zero contributions. A domain with missing triplets has withheld verification estimates. Gemini's CLI can expose tools. Detected tool activity invalidates a response. GPT's upstream model identity may be unavailable beyond its configured alias.

## Next step

Inspect `launcher.log` and run `.venv/bin/python -m scientific_network.evaluation.phase5_topic_verification status` from the repository root. The launcher writes the aggregate report when the runnable queues drain. Use `score` for an updated snapshot. A paused provider can be resumed with `start --accept-unisolated-gemini-risk --resume-provider PROVIDER` after resolving its blocker. Ambiguous outcomes and exhausted schema repairs remain incomplete.

## Corrections

None.
