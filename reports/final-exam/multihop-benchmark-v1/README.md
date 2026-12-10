# multihop-benchmark-v1: results

Questions, metric and limits: [benchmark README](../../../data/manifests/multihop-benchmark-v1/README.md).

**Result: no overall gain. Thinking stays an option, off by default.** On the test set it helps two-hop questions and hurts
one-hop and three-hop ones.

## Test, thinking off against on (10 December 2026, run once)

Same model and settings as dev, commit `30ce109`, fixed before the run.

| Questions | n | off | on | difference [95% interval] | better / worse | fully right |
|---|---|---|---|---|---|---|
| All | 41 | 0.749 | 0.754 | +0.005 [-0.154, +0.164] | 7 / 6 | 30 -> 29 |
| Multi-hop | 26 | 0.604 | 0.684 | +0.080 [-0.147, +0.307] | 7 / 4 | 15 -> 16 |
| 1 hop | 15 | 1.000 | 0.876 | -0.124 [-0.307, +0.000] | 0 / 2 | 15 -> 13 |
| 2 hop | 16 | 0.544 | 0.862 | +0.317 [+0.043, +0.576] | 7 / 1 | 8 -> 12 |
| 3 hop | 10 | 0.700 | 0.400 | -0.300 [-0.600, +0.000] | 0 / 3 | 7 -> 4 |

- **Helps:** five two-hop questions go from 0 to 1 because the model now takes the last step (`qa-v3-018`, `-019`, `-025`, `-029`, `-030`).
- **Hurts:** it stops at a list of papers and says the datasets are missing (`-040`, `-041`), repeats empty lookups (`-036`), or
  adds a step after the right one and then denies it (`-011`). In `-012` it gives a wider reading of the question than the reference.
- The two-hop gain also shows on dev (+0.287). It is one of several subgroups, so it is a lead, not a finding.
- Median time 19 s -> 81 s at up to 16 questions at once; median tokens 4,051 -> 5,330.
- `qa-v3-040` and `-041` were cut off at the time limit and finished in a second run on one machine; no finished answer was
  run again. One machine was stopped by Modal and its questions restarted before any of its results were saved.
- The test set is now used: it cannot serve as an untouched test for a later change.

## Why the side check showed a large gain and this benchmark does not

On the side check (`multihop-check-v1` to `-v5`, [experiments](../multihop-experiments-v1/README.md)) thinking went 62 -> 95 of 131
multi-hop questions. One mechanism fits both results: **with thinking the model takes more steps.** Found after the runs, from the
stored answers, so it is an explanation and not a test.

| Multi-hop questions | Off: at most one successful step | On | Mean successful steps |
|---|---|---|---|
| Side check, 131 | 47 | 3 | 1.64 -> 2.48 |
| Benchmark test, 26 | 18 | 11 | 1.27 -> 1.85 |

- The side check was written around one known weakness: find the partners of X, then measure them. The answer always needs the
  second step, so more steps mostly help (`partner-method` 2 -> 10 of 15, `second-step` 1 -> 8 of 9).
- The benchmark mixes 22 templates. Where papers must be collected and then counted, thinking helps here too. Where the graph already
  stores the link, a short route is right and the longer one through papers goes wrong (T3e, T2c, T1f):

| Dev and test together (81 questions) | n | off | on |
|---|---|---|---|
| Papers must be collected or counted | 53 | 0.683 | 0.876 |
| Answer lies on stored links (T1a, T1b, T1e, T1f, T1h, T2c, T2d, T3e) | 28 | 0.856 | 0.686 |

- 15 of the 41 test questions are one-hop and already scored 1.000 without thinking, so they could only fall.
- The scoring differs (the check also rejects an answer that denies the data) but is not the cause: fully right answers on the
  benchmark's multi-hop test questions are flat as well, 15 -> 16 of 26.

The side check's 4 -> 12 of 30 is another comparison: `main` against the fixes of this branch, thinking off. Those fixes have not
been measured against `main` on this benchmark.

## Dev, thinking off against on (10 December 2026)

Qwen3.5-4B Q4_K_M, temperature 0, commit `ba5cf53`, 16 questions at once on Modal L4, at most 1,024 reasoning tokens a reply.

| Questions | n | before | after | difference [95% interval] | better / worse | fully right |
|---|---|---|---|---|---|---|
| All | 40 | 0.736 | 0.869 | +0.132 [-0.003, +0.273] | 9 / 3 | 28 -> 33 |
| Multi-hop | 25 | 0.635 | 0.830 | +0.195 [-0.014, +0.409] | 8 / 3 | 15 -> 19 |
| 1 hop | 15 | 0.905 | 0.933 | +0.029 [+0.000, +0.086] | 1 / 0 | 13 -> 14 |
| 2 hop | 16 | 0.606 | 0.894 | +0.287 [+0.017, +0.562] | 6 / 2 | 9 -> 13 |
| 3 hop | 9 | 0.686 | 0.716 | +0.030 [-0.303, +0.342] | 2 / 1 | 6 -> 6 |

Two multi-hop questions (`qa-v2-025`, `qa-v2-037`) were cut off at the time limit with thinking on and are left out above.
Counted as 0 instead: all 0.727 -> 0.827, difference +0.101 [-0.038, +0.240]; multi-hop 0.628 -> 0.768, +0.141 [-0.074, +0.358].

**Reading.** Thinking scores higher, mainly on two-hop questions, but both main intervals include zero, so 42 questions do not
establish the gain. Three-hop questions hardly move. Median time 19 s -> 115 s under this load, not what one user waits;
median tokens 3,988 -> 5,258.

- Better: the model went on to the last step (`qa-v2-029`) or chose the stored link (`qa-v2-016`, `-017`).
- Worse: it read "applied to", "evaluated on" in another way than the reference (`qa-v2-020`, `-042`) or took extra steps (`-022`).

Every answer with its tool steps: `dev/`.
