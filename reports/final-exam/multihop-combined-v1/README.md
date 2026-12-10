# multihop-combined-v1: both question sets as one (10 December 2026)

275 questions, 196 of them multi-hop: the 192 chain questions of `multihop-check-v1` to `-v5` (the demo question left out) and the 83
of [`multihop-benchmark-v1`](../multihop-benchmark-v1/README.md). Combined on the user's decision after both had been run; no
model was run again. Questions: `data/manifests/multihop-combined-v1/questions.jsonl`. Rebuild: `combine.py`.

**One rule for all:** right means the answer data is fully right and the text does not say it is missing. Unfinished is wrong.

Qwen3.5-4B Q4_K_M, thinking off against on:

| Questions | n | off | on | better / worse | sign test p | unfinished on |
|---|---|---|---|---|---|---|
| **All** | 275 | 165 (60.0%) | 206 (74.9%) | 63 / 22 | < 0.001 | 14 |
| **All**, multi-hop | 196 | 93 (47.4%) | 130 (66.3%) | 57 / 20 | < 0.001 | 14 |
| **All**, single | 79 | 72 (91.1%) | 76 (96.2%) | 6 / 2 | 0.289 | 0 |
| chain part | 192 | 107 (55.7%) | 144 (75.0%) | 50 / 13 | < 0.001 | 12 |
| chain part, multi-hop | 143 | 62 (43.4%) | 95 (66.4%) | 46 / 13 | < 0.001 | 12 |
| chain part, single | 49 | 45 (91.8%) | 49 (100.0%) | 4 / 0 | 0.125 | 0 |
| templates part | 83 | 58 (69.9%) | 62 (74.7%) | 13 / 9 | 0.523 | 2 |
| templates part, multi-hop | 53 | 31 (58.5%) | 35 (66.0%) | 11 / 7 | 0.481 | 2 |
| templates part, single | 30 | 27 (90.0%) | 27 (90.0%) | 2 / 2 | 1.000 | 0 |

**How to read it**

- The gain is clear on the 275 questions, but 70% of them are chain questions, nearly all "partners of X, then measure them", written
  around a known weakness. The templates part alone shows no reliable gain, so the total depends on the mix.
- Always show the two parts next to the total. Why they differ: [benchmark results](../multihop-benchmark-v1/README.md).
- All questions have been seen. This is a development result, not an untouched test.
- "Multi-hop" is not the same count in both parts: tool steps in the chain part, graph edges in the templates part.
