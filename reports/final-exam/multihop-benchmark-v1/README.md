# multihop-benchmark-v1: results

Questions, metric and limits: [benchmark README](../../../data/manifests/multihop-benchmark-v1/README.md).

## Dev, thinking off against on (10 December 2026)

Qwen3.5-4B Q4_K_M, temperature 0, commit `965b071`, 16 questions at once on Modal L4, at most 1,024 reasoning tokens a reply.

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

The test set has not been run. Every answer with its tool steps: `dev/`.
