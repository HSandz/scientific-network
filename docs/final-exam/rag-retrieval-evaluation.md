# R14 development retrieval protocol

Register paper relevance before running the retrievers. The frozen
`qa-eval-v1` manifest has four global-family development questions,
including one trend question. The fifteen global cases in its protocol
config belong to the test split and are outside this evaluation. The Ask
group is `text-1` through `text-3` and the text-capable `entity-2`.

One ranked unit is a distinct paper. Count the hits among the first ten
distinct paper IDs in chunk order and divide by the number of relevant
papers. Report the macro mean for each group and across the eight questions.
The all-question macro mean for hybrid must exceed the `rag-v1` mean. The
three engines use the verbatim question and the same cached MiniLM revision.
The v2 vector ablation retains MMR and the paper cap, omitting the lexical
ranking and fusion. Warm each engine once. Include encoding in elapsed time,
exclude setup, and rotate retrieval order. All gold proxies use papers with
abstracts in the text input. They are deterministic proxies for evidence
retrieval, with the graph's existing enrichment and AI-assessed topic
coverage limits.

| Case | Relevant abstract-bearing papers |
|---|---|
| `qa-v1-d017` | IJCAI 2022 papers linked to any topic or method in the development reference's top-share lists. |
| `qa-v1-d018` | Papers from the two endpoint years linked to the top five topics with positive distinct-paper gains from 2022 to 2024. Ties are resolved by topic ID. |
| `qa-v1-d019` | Papers linked to Trustworthy machine learning. This retrieves subject evidence for the leaders and collaborators question. |
| `qa-v1-d020` | 2021 or 2023 graph machine learning papers with a method edge. |
| `entity-2` | Papers linking contrastive learning to the abstract through a method edge and carrying at least one task edge. |
| `text-1` | Papers with method edges for both contrastive learning and graph neural networks. |
| `text-2` | Abstract text has a word beginning with “hallucinat” and mentions language models or LLMs. |
| `text-3` | Papers linked to few-shot learning as a task or method and to at least one other method. |

`ask_retrieval_eval.py prepare` saves the paper sets and source hashes.
`measure` reads the saved frame and its reported hash binds the scores to
the predeclared relevance definition. This measures retrieval only.

## R15 protocol v2

R14's Recall@10 ceiling is 10 divided by the relevance-set size. Its
global and aggregate questions also require synthesis across papers.
The four-answer prose comparison was sensitive to a single verdict.
This protocol evaluates non-inferiority on a larger local-text frame.
The R14 record remains as measured.

`retrieval-dev-v1` contains the four original Ask text questions and
36 questions generated with seed 1501. For each of Method, Task and
Dataset, sort entities by linked abstract-bearing paper count and
stable ID, split into three equal-population bands, and sample four
per band. Choose a type-appropriate template with the same RNG. Freeze
questions, subjects and the unscored Ask suite together. QA test and
held-out questions are outside this frame.

The proxy treats an abstract-bearing paper as relevant when accepted
graph links cover every subject slot. Alternative IDs within one slot
are equivalent for this proxy. On the four original cases, the
subjects are contrastive learning, contrastive learning plus graph
neural networks, hallucination detection as a conservative graph
proxy for hallucination research, and few-shot learning. Report
macro P@10 with denominator ten and binary nDCG@10 over distinct papers.
Report Recall@50 only on queries with one to fifty relevant papers.
Rank chunks, choose the first chunk per paper, and use separate chunk
budgets of 20 and 100 for the two cutoffs. Legacy retrieval uses the
original vector engine and requests enough ranked chunks to obtain the
distinct-paper cutoff. The graph links are proxies with the
enrichment layer's coverage limitations.

Compare the frozen v1 vectors, v2 vector, the **first R14 hybrid**
(`3c4d608`, plain token BM25, RRF k=60, MMR λ=0.7), and that same
hybrid with W5.3. Use the same pinned cached encoder. W5.3 links the
verbatim question using Ask's existing mention linker and takes its
top subject candidate per mention. Scope the first pass to papers
linked to all resolved subjects. If fewer than k chunks survive,
top up from the corpus with the same MMR penalty and paper cap across
both passes. No extra neighbours in this round. Report exact template
ID accuracy and subject-link coverage separately. Time warm retrieval
including query encoding and guidance, excluding one-time setup.
Rotate system order and report median, p95 and retrieved year shares.

Pool the top ten distinct papers' first-ranked chunks from all four
systems. Dedupe identical question, paper and normalized chunk text;
different chunks of the same paper retain their own judgments. Two
fresh `gpt-6.2-sol` medium-effort graders see shuffled opaque IDs,
questions and chunk text. Grade 0 for irrelevant, 1 for partly relevant,
and 2 when the excerpt directly answers a material part of the
question. Report exact agreement and unweighted Cohen's κ. Judged
P@10 treats grades 1 and 2 as relevant. Use graded nDCG with gain
2^grade − 1 and the per-paper maximum across the pooled chunks to
form each evaluator's ideal ranking. Pad missing ranks with zeros
and report zero when no graded relevant paper is available. Label the
judgments AI-assessed.

Select the v2 system with the highest mean judged nDCG@10, averaged
over questions and both graders. Resolve a tie by higher proxy P@10,
then vector, hybrid, graph-guided order. Adopt it only if both metrics
meet or exceed v1. Report a 95% percentile interval for each v2-minus-v1
judged nDCG difference with 10,000 paired question bootstrap resamples,
seed 1502. The interval describes variation across the dev questions.
The live check then uses the regular dev suite against R13 and
two unscored `retrieval-dev-v1` runs through the normal Ask entry
point. Blindly pool their 80 answers with the canonical evidence
format. Each grader must score at least its v1 complete count minus
two. Only a mechanically and prose-qualified candidate runs ×3.
