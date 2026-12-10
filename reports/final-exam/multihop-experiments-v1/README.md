# Ask multi-hop experiments, 10 December 2026

Every change tried on `feature/multihop-reasoning` to make Ask follow a chain such as "partners of X, then which of those
has most papers on Y": what worked, what did not, why, and the code of each. Work log:
[WORK-2026-12-10-002](../../../docs/work-log/2026-12-10-002-multihop-replan.md).

**Outcome.** On 40 locked questions run once (v5), multi-hop went from 4/30 on `main` to **12/30** (8 better, 0 worse;
sign test p = 0.008); one-hop controls 9/10 to 8/10. Three small fixes did the work. Every form of "plan first" was dropped.

Model: Qwen3.5-4B Q4_K_M, temperature 0, Modal L4, 16 questions in parallel. The questions are AI-written templates with
references counted from the raw graph, so this is agreement with the graph on these question shapes, not general accuracy.
Nothing here was run on the hosted 9B model, and nothing is merged or deployed.

## Attempts in order

Scores are right answers on multi-hop questions, `before -> after` in the same run. All use the strict rule (below).

| # | Idea | Code | Score | Verdict |
|---|---|---|---|---|
| 1 | Replan once when a step found a set no later step used, plus a worked two-hop example in the prompt | [patch](code/01-chain-check-and-two-hop-example.patch) | 17 -> 15 of 53 | Example dropped: it changed unrelated plans. Check kept: rarely fires, costs nothing otherwise |
| 2 | The writer replies `INCOMPLETE: ...` when data is missing; that goes back to the planner once | [patch](code/02-writer-incomplete-mark.patch) | 18 -> 15 of 82 | Seemed unused; it was a bug of ours, see 9 |
| 3 | Answer from the call that finished the chain, not the step the planner named before its calls had numbers | [patch](code/03-answer-from-finishing-call.patch) | with 4: 18 -> 30 of 83 | **Kept** |
| 4 | A ranked set reports the papers of that set, not of everything the filters match | [patch](code/04-paper-total-of-the-given-set.patch) | see 3; tool totals 11/11 right | **Kept** |
| 5 | Plan-on-Graph idea: write sub-steps before the calls, rewritten each round | [patch](code/05-plan-rewritten-each-round.patch) | 29 -> 33 of 81 (17 better, 13 worse) | Dropped: later plans add conditions the question never had ("co-authored with X") |
| 6 | Write the plan once and keep it | [patch](code/06-plan-written-once.patch) | 29 -> 28 of 79 against no plan (two runs) | Dropped: plans were right, but the model answered after the first step |
| 7 | One extra model call reads the draft: does it say something is missing? | [patch](code/07-missing-data-read-from-draft.patch) | 23 -> 26 of 68 (8 better, 5 worse); 20 of 113 did not finish | Dropped: the change is noise, since it fired 11 times and repaired none; +5 s a question |
| 8 | Structured plan (`find`, `from`, `kind`) and no answer while the plan is longer than the executed chain | [patch](code/08-structured-plan-with-finish-check.patch) | 28 -> 20 of 83 | Dropped: the 4B model wrote empty plans (one item four times, `from` always empty), so the check never fired |
| 9 | Read the `INCOMPLETE:` mark anywhere in the text | [patch](code/09-missing-data-mark-anywhere.patch) | with 2, on top of 3 and 4: 30 -> 33 of 83 (two runs; within noise) | **Kept**, on the user's advice. Fires on 20 of 153, 9 then right |
| 10 | Tell the writer which earlier result a step measures (`starts_from`) | [patch](code/10-step-origin-for-the-writer.patch) | 43 -> 52 of 113 | **Kept**: the writer saw only the last step and denied right answers |
| 11 | Let the model reason before each reply (Qwen thinking, at most 1,024 tokens a reply); no change to Ask itself | option `--thinking` of the check, `363987d` | 62 -> 95 of 131 (46 better, 13 worse) | **Best result so far, not adopted**: about 3 to 5 times slower, seen questions only (below) |

Whole version against `main`: [final-against-main.patch](code/final-against-main.patch). Full plan version (5 to 8):
[plan-full-against-main.patch](code/plan-full-against-main.patch).

Not finished: Colab T4 (llama.cpp did not find the GPU libraries; moved to Modal) and Qwen3.5-9B (stopped by the user).

## Attempt 11: reasoning on

Same code (`f6682e7`), all 193 questions of v1 to v5, reasoning off against on. Every one of the 568 replies did contain reasoning.

- Multi-hop 62/131 -> 95/131 (46 better, 13 worse, sign test p < 0.001). Controls 45/49 -> 49/49.
- 12 multi-hop questions did not finish with reasoning, even after one more run. Reasoning off got all 12 wrong too, so
  counting them as wrong gives 62/143 -> 95/143.
- By set: v3 12 -> 22 of 28, v4 13 -> 20 of 28, v5 9 -> 23 of 27, but v2 only 23 -> 24 of 39 (9 better, 8 worse).
- Time per question, 16 in parallel on one L4: median 31 s off; 90 s on in the first run and 154 s in the second, which held
  the slow questions. This is load, not what one user waits; that was not measured.
- All these questions had been used or seen before. Reasoning was not tuned on them, but a number for the report needs a new set.
- 4B only. The hosted 9B was not tried.
- **This gain did not carry over** to the agreed benchmark: overall 0.749 -> 0.754 on its test set ([results](../multihop-benchmark-v1/README.md)).

## Earlier Plan-on-Graph branch

`feature/pog-schema-reasoning` (2 December) has objectives, status memory, reflection and a schema guide
(`docs/final-exam/pog-reasoning-method.md` and `reports/final-exam/pog-study-v1/` on that branch). On 41 questions with the
**hosted 9B** model, objectives alone went 0.722 -> 0.827 (95% interval of the difference -0.001 to +0.221), at about three
times the latency. It was never run on the 4B model. Attempts 5 to 8 are lighter versions of the same idea and failed on 4B.
They do not show that the idea fails on 9B.

## Mistakes in the measuring itself

1. **"The 4B model never uses the missing-data mark" was wrong.** It wrote the mark after a sentence, the code looked only at
   the start, and the mark leaked into answers shown to users. Commit `2254ece` carries the wrong claim in its message.
2. **The first scoring was too easy.** It accepted an answer whose step held the right row even when the text said the data was
   missing. The first final test read 6 -> 10 of 30; strictly it is 5 -> 6. The strict rule was added after that run, so a
   fresh set (v5) was locked and run once.
3. **Small differences are noise.** The same commit run twice differed on 10 of 83 questions (4 better, 6 worse), because parallel batching
   is not deterministic. A change of a few answers says nothing.
4. Two organizations can share one name (Korea University, Northeastern University). Checking references against the correct
   tool chain caught this before v4 was locked.

## What is still wrong

- **The subject becomes a filter on the partner lookup** (most `partner-method` and `partner-growth` failures, 1 of 12 right on
  v5): `neighbors(X, method=Y)` finds only papers X wrote with the partner on Y. A note in that empty result saying so is the
  next thing to try. It needs a new question set.
- "The closest partner of X's closest partner" is usually answered with X itself.

## Files

- `code/`: one `git diff` per attempt. Each applies to its parent: 1 `f69bc3f`, 2 `510e896`, 3 `2254ece`, 4 `aacf808`,
  5 `77d2a3f`, 6 `ee2f255`, 7 `d512810`, 8 `7e0238e`, 9 `ef7595e`, 10 `dd09c36`; the two whole versions apply to `f69bc3f`.
  To try one: `git switch --detach <parent> && git apply <patch>`.
- `results/`: one line per answer, named `<run>-<base|new>-<commit>.jsonl`: score, tool chain, start of the answer.
- `extract_results.py`: rebuilds `results/` from the raw, git-ignored run folders and prints the table below.
- Questions: `data/manifests/multihop-check-v1` to `-v5`. v1 to v4 were used for tuning; v5 is now seen too.
- Run again: `MULTIHOP_BASE=<commit> modal run apps/research-explorer/scripts/ask_multihop_modal.py --out <new folder> --sets v5`.

## All runs

| run | version | commit | multi-hop right | controls right | not finished |
|---|---|---|---|---|---|
| run1 | base | `f69bc3f` | 17/53 | 18/19 | 0 |
| run1 | new | `9cc622c` | 15/53 | 18/19 | 0 |
| run2 | base | `f69bc3f` | 18/83 | 27/29 | 0 |
| run2 | new | `2bdc7c5` | 15/82 | 27/29 | 1 |
| run3 | base | `77d2a3f` | 30/83 | 27/29 | 0 |
| run3 | new | `ee2f255` | 33/81 | 28/29 | 2 |
| run4 | base | `d512810` | 28/79 | 27/28 | 5 |
| run4 | new | `7e0238e` | 26/68 | 21/23 | 20 |
| run5 | base | `77d2a3f` | 28/83 | 27/29 | 0 |
| run5 | new | `6c8b748` | 20/83 | 26/29 | 0 |
| final-v4 | base | `f69bc3f` | 5/30 | 10/10 | 0 |
| final-v4 | new | `ef7595e` | 6/30 | 10/10 | 0 |
| run7 | base | `dd09c36` | 43/113 | 37/39 | 0 |
| run7 | new | `f6682e7` | 52/113 | 37/39 | 0 |
| final-v5 | base | `f69bc3f` | 4/30 | 9/10 | 0 |
| final-v5 | new | `f6682e7` | 12/30 | 8/10 | 0 |
| thinking | base | `363987d` | 62/143 | 45/49 | 0 |
| thinking | new | `363987d` | 95/131 | 49/49 | 12 |

Multi-hop questions: run 1 uses v1 and v2; runs 2 to 5 v1 to v3; run 7 v1 to v4; `final-v4` and `final-v5` one set each. `thinking`
uses v1 to v5, base = reasoning off and new = reasoning on at one commit. The Tsinghua demo question is not counted. There is no run 6.

## Papers behind the attempts

[Plan-on-Graph](https://arxiv.org/abs/2410.23875) (5, 6, 8), [ReWOO](https://arxiv.org/abs/2305.18323) (references between
planned steps), [RJE](https://arxiv.org/abs/2510.01257) (judge whether the evidence is enough: 2, 7),
[RETO](https://arxiv.org/abs/2602.18968) (a coarse plan and local repair for small models). Plan-on-Graph and RJE were read from
their abstract pages, ReWOO from search summaries.
