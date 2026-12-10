# multihop-benchmark-v1

The one question set for comparing Ask's reasoning methods (user decision, 10 December 2026). Nothing in it is new: it
brings together two sets of the Plan-on-Graph study, whose questions and answers are unchanged.

| File | Was | Questions | 1 hop | 2 hops | 3 hops | Multi-hop (2 or more) | Use |
|---|---|---|---|---|---|---|---|
| `dev.jsonl` | `qa-benchmark-v2` | 42 | 15 | 17 | 10 | 27 | Compare and tune; failures may be read |
| `test.jsonl` | `qa-benchmark-v3` | 41 | 15 | 16 | 10 | 26 | Only for a method that is already fixed |

Each line holds the question (`text`), the answer (`reference_answer`) and the template. Both files use the same 22 templates
and rules; the test names no entity of the dev set or of `qa-benchmark-v1`. A hop is an edge the reference query must cross.
Answers are counted from graph `enriched-cb371912e308` in plain Python (`evaluation/qa_benchmark_v2.py`, `qa_benchmark_v3.py`).

**Main metric:** mean score from 0 to 1 (`dev_eval._score_dev_item`): set F1 for lists, exact match for numbers and years. Given
for all questions and for multi-hop alone. Two methods are compared question by question with a paired bootstrap 95% interval.
**Also reported:** fully right answers, number or year present in the answer text, unfinished questions, median time.

Run and compare: `src/scientific_network/evaluation/multihop_benchmark.py`.

Limits:

- The scorer reads the rows of the last non-empty step, not the sentences, so it measures finding the right data.
- The test set was run once with the hosted 9B model in the Plan-on-Graph study. The 4B model ran it once, on 10 December 2026, so it is no longer untouched.
- 41 questions show only a gain of about 0.15 or more.
- Scores measure agreement with the extracted graph, not truth about the literature.
- Not comparable with the 0.427 of `qa-eval-v1`: other questions, other code, other paper attribution.
- The `multihop-check-v1` to `-v5` sets are separate side checks of 10 December and are not part of this benchmark.
