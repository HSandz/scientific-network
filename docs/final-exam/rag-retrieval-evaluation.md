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
