# Ask improvement plan (proposal, 6 December 2026)

Status: **approved by the user for implementation on 6 December 2026**; to be recorded as
decision D049, which amends spec §6.2–§6.4. Implementation brief:
[`docs/prompts/implement-ask-improvement-plan.md`](../prompts/implement-ask-improvement-plan.md). Evidence: [Ask audit, 6 December](ask-audit-2026-12-06.md). Defect numbers such as
"A2" or "C14" refer to its section 3. Work entry:
[WORK-2026-12-06-002](../work-log/2026-12-06-002-ask-improvement-plan.md).

## 1. Goal and principle

Ask should answer the questions people actually type, with the right numbers, and show views that
agree with the answer. It must stay inside the course limits: a ≤9B model (Qwen3.5-4B for course
evidence), no Cypher written by the model, and every number taken from the graph.

The principle has three parts:

- **The model interprets; code decides everything that has one right answer.** The model reads the
  question, chooses what to compute and writes prose. Code links names to entities, checks and
  repairs calls, picks the steps that answer the question, fills numbers into the text, and
  chooses the chart and graph layout.
- **Constrain while the model generates, not after.** Every structured reply is generated under a
  JSON-schema grammar that allows only valid tools, parameters and enum values. Today the grammar
  checks only the outer envelope.
- **No phrase routing.** Nothing maps words in the question to tools. All checks are structural:
  what the model declared it would compute is compared with what ran, and with the kinds of the
  rows that came back.

## 2. Constraints

| Constraint | Consequence for this plan |
| --- | --- |
| `qa-eval-v1` is final and bound to `36f0a65` | Leave it as it is. Never tune on its test questions. Run them once at the end as a separately labelled "Ask v2" result (§8.4). |
| `rag-v1` index is what was evaluated | A new index is `rag-v2` in new paths. `rag-v1` stays as it is. |
| v4 is frozen; `neo4j-enriched` is read-only for the app | No graph changes. Data fixes happen at query time (venue counts, sector) or go into new artifacts. |
| Spec §6.3: the model chooses queries, the graph answers | Kept. The tools change shape; the model still never writes Cypher. |
| D046 + D047 not yet released; production uses Qwen3.5-9B on OpenRouter | Every phase is tested on 4B (local) and 9B (production) before release (§8.5). Whether OpenRouter honours a strict JSON schema must be checked. |
| AI-assessment labelling | Correctness checks in the regression suite are structural. Any judgement of prose is labelled as AI-assessed. |

## 3. Target pipeline

```
message + history
  │
  ├─ S1 Conversation context    history = earlier calls + result handles (whole sets, not 10 names)
  ├─ S2 Mention linking         code: lexical + acronym + alias + embedding over entity names → candidates
  ├─ S3 Plan (model, grammar)   intent sketch + tool calls; per-tool argument schemas; assumptions
  ├─ S4 Check and repair        argument repair, rejection limits, coverage check (sketch vs what ran)
  ├─ S5 Execute                 graph tools and GraphRAG retrieval (rag-v2), read-only, bounded
  ├─ S6 Result model            answer_steps, result kind, measure, view spec (code)
  ├─ S7 Write (model, grammar)  claims with references to cells; code fills in values and counts
  └─ S8 Render                  view chosen by result kind; graph built only from answer_steps
```

The pipeline stays one bounded loop. S3–S5 repeat for at most 5 replies and 8 calls. The new stages
S2, S4 and S6 are deterministic code, so they add no model calls. The token budget should fall,
because fewer failed rounds should be needed.

## 4. Workstreams

Each task lists the files it touches and an acceptance check. Priorities: "Must" items fix defects
that users see directly; "Should" and "Could" items improve quality further.

### W0. Measurement first (Must)

The audit showed that `outcome=answered` hides wrong answers, and that prompt tuning was checked
against its own tuning questions. Before changing anything:

- **W0.1 Regression runner.** Move the audit harness into
  `apps/research-explorer/scripts/ask_regression.py`. It replays questions through the SSE API or
  in-process, renders each payload with the frontend's `buildTurnModel` (esbuild bundle, as in the
  audit) and writes JSONL plus a summary under `reports/runs/<work-id>/`.
- **W0.2 Structural assertions per question.** These live in
  `apps/research-explorer/tests/ask-regression/dev-v1.jsonl`, are drawn from the 67 audit turns
  and can be tuned against. Fields:
  - `expect.row_kind` (Organization, Researcher, …), `expect.dims` (e.g. `year`),
    `expect.filters`, `expect.entities` (IDs that must be used), `expect.outcome_in`
    (answered/clarify/…), `expect.not_declined`;
  - render checks: no graph edge inside one layout column, chart measure equals the answer
    measure, no view drawn from a superseded step.
- **W0.3 Held-out paraphrase set** (`holdout-v1.jsonl`, about 40 questions). It covers the same 20
  categories in new wording, including Vietnamese, informal wording and conversations. Write and
  freeze it (git commit) **before** any tuning. Never look at its failures while tuning; run it
  only at the end of each phase.
- **W0.4 Stability.** Each question runs 3 times; report the pass rate and how often the plan
  changes between runs. For deterministic runs, serve the course model with one llama.cpp slot
  (`--parallel 1`) and record that setting (A9).

Acceptance: the runner reproduces the audit's numbers on the current code (±3 questions, because
runs vary). The held-out set is committed before W1 starts.

### W1. Evidence views (Must) — fixes C14–C19

The demo audience sees this first, and it is mostly deterministic code.

- **W1.1 `answer_steps`.**
  - The decision schema gets `answer_steps: [int]`, required when `then`/`action` is `answer`.
  - Code checks it: the steps exist, ran successfully and are not `find`. If it is missing or
    invalid, code falls back to a better default than today's "final steps": a step is superseded
    when a later successful step called the same tool on the same anchor, and superseded steps
    are excluded.
  - Use it in place of `conversation.final_steps` in `agent.py` (graph, writer, outcome), in
    `answerSteps` in `askModel.ts` and in `result_context`.
  - Acceptance: collab-3, path-1 and sector-1 views show only the answering step.
- **W1.2 Graph built only from answer steps.**
  - `run.graph()` joins only `answer_steps`, plus the anchors and connectors of the steps they
    depend on.
  - `_assemble` (`graph_evidence.py:154`) keeps only induced edges of the relation(s) the result is
    about, plus computed `SHARED_PAPERS` edges. No co-authorship or collaboration edges are added
    around a count ranking.
  - Rankings drop the "leader's researchers and papers" decoration by default; it can be shown on
    request in the inspector.
- **W1.3 View spec from the result kind.** Code adds `view` to each answer step: `primary`
  (chart | graph | table | papers | excerpts | card), `chart` and `graph_layout`.

  | result_kind | primary | chart | graph |
  | --- | --- | --- | --- |
  | ranking, comparison | chart | bars; grouped bars for several measures | anchor → results, counted edges only |
  | series, trend | chart | one line per entity; measure as asked (count or share) | none or optional |
  | growth | chart | dumbbell | anchor → results |
  | neighborhood | graph | bars of edge weight | radial ego layout, edge width = papers |
  | path | graph | none | the chain only, highlighted |
  | paper_list | papers | citations bar when sorted by citations | small: anchor → papers |
  | context, findings, report | excerpts | none | papers ↔ subjects, ≤20 nodes |
  | profile (new, W3.1) | card | small multiples | ego network of top partners |

  The frontend opens the `primary` tab first and still offers the other tabs.
- **W1.4 Layout by graph shape** (`walkLayout.ts`, `askModel.ts`).
  - Layered layout only for graphs whose edges all cross between layers.
  - Ego graphs get a radial layout: the centre, a ring of neighbours, and an optional outer ring of
    papers.
  - Anything else gets a small force layout with fixed anchors. Write it in-house (about 80 lines)
    or add `graphology-layout-forceatlas2` through `package.json` and the lockfile.
  - An edge inside one layer is never drawn as a straight overlapping line. Either the layout
    changes, or the edge is drawn as an arc.
  - Acceptance: 0 edges inside one column across the regression set (today 43%).
- **W1.5 Chart from the declared measure.**
  - `chooseChart` takes the measure and dimensions from the step's view spec, not from the tool's
    fixed chart. W2.2 below lets the model declare what it measured.
  - Add a grouped bar chart and one-line-per-entity series (needs W3.4).
  - A one-row ranking with context rows still gets a chart (cite-3).
- **W1.6 Tables.** Hide `find` lookups behind "Name matches". Default to the first answer step's
  table.
- **W1.7 Plan text.** "Recognised …" lists the linked mentions from S2, not only the IDs used in
  arguments. Today it says "No specific names" while a trend of a named subject is running.

Acceptance: the render assertions in W0.2 pass for every dev question. Browser tests
`ask-evidence.spec.ts` and `navigator.spec.ts` are updated and pass in the `browser` tier.

### W2. Planner robustness (Must) — fixes A1, A2, A5–A9

- **W2.1 Argument grammar.** `decision_schema()` in `agent.py` emits `calls.items` as `anyOf`
  over the tools. Each tool's branch is `{"tool": {"const": name}, "args": <that tool's
  parameters>}`, built from `catalog.TOOLS[name].params`:
  - enums and integer types are enforced;
  - `additionalProperties: false`;
  - ID parameters get `pattern: "^(\\$step\\d+(\\.\\w+)?(\\[\\d+\\])?|[a-z]+:\\S+)$"`.

  Check that llama.cpp's schema-to-grammar conversion accepts this; keep the schema small if it
  does not, and test with the smoke test. For OpenRouter, keep the existing validate-and-retry
  path when strict schemas are not honoured.
- **W2.2 Intent sketch.** At round 1 the decision includes a short `intent` object, filled by the
  model:
  `{"rows": "organization|researcher|paper|method|…|year", "measure": "paper_count|share|…|none", "per": ["year"|"venue"|…], "entities": ["<mention>"], "parts": ["<sub-question>"]}`.
  Code uses it for the coverage check (W2.5), the chart (W1.5) and the writer (W4). The model
  states its interpretation once, and code holds the plan to it. This is structure, not phrase
  matching.
- **W2.3 Mention linking before planning (S2).** New `rag/linking.py`:
  - **Candidates:** run `find` over word n-grams of the standalone question (1–6 tokens, stop
    words stripped) and over the model's `intent.entities` from earlier turns. Wire the existing
    `vector_search_fn` into `RAGToolset` (it is never passed today) using the `entity_description`
    vectors, as a fallback after lexical matching fails.
  - **Main entity over fragments.** When several candidates match, prefer the one whose
    `surfaces` or acronym fits and which has the most papers. Extend `name_acronym` from
    organizations to Method, Task and Dataset ("GNN" → graph neural networks, 296 papers; not
    "GNN", 17 papers). Keep the fragments as alternatives, as `kind_choices` already does in the
    UI.
  - **Into the prompt:** "Mentioned: Tsinghua University → organization:I99065089 (Organization,
    485 papers)". IDs listed there count as allowed, so `find` becomes optional for linked names
    (fewer rounds).
  - **Venues** are not linked as entities. A venue mention becomes `filters.venue`, and the venue
    row's "Papers: 0" bug (`_paper_totals`, tools.py:1309) is fixed to count papers by venue.
  - **Vietnamese:** linking runs on the model's English `question` rewrite. The prompt says to
    write `question` in English while keeping `language` for the reply. See W5.4 for a
    multilingual embedding.
- **W2.4 Rejection handling.**
  - Record rejected calls in `seen_calls`, and after the second identical rejection, stop asking
    the model for it.
  - Every rejection carries a fix:
    - a case-insensitive ID that is already known ("did you mean venue:aaai");
    - the nearest valid enum value;
    - the tool that fits ("a ranking of papers by citations is `papers(sort="citations")`";
      "a venue is a filter: `filters.venue`").
  - Where the fix is lossless (ID case, `by="paper"` → `papers(sort=citations)` with the same
    filters, `entity_ids=["venue:…"]` → `filters.venue`), apply it automatically and record it in
    the step note, as D047's existing repairs do.
- **W2.5 Coverage check before "answer".** When the model chooses `answer`, code compares
  `intent` with the steps in `answer_steps`:
  - `intent.rows` equals the row kind;
  - every `intent.per` dimension is present (e.g. a series by year);
  - every linked mention was used as a group or a filter;
  - every `parts` item has a step.

  On a mismatch, one extra round runs with a precise message ("the question asks for researchers;
  step 2 returned organizations"). If the second attempt still fails, the answer is marked
  `partial` and says which part is missing.
- **W2.6 Clarify and decline gating.**
  - `decline` is removed from the schema when S2 linked anything.
  - `clarify` is allowed in round 1 only for people who share a name. Otherwise it is allowed only
    after a tool ran or failed.
  - The prompt tells the model to **state an assumption** instead: `assumptions: ["'unis' read
    as organizations; sector filter academia"]`, shown in the answer.
  - Acceptance: entity-1, informal-1, informal-3, text-1, cite-1 and "show more" are answered on
    the dev set.

### W3. Tool surface (Must/Should, alongside W2) — fixes A3, A4, A5, A10, B11

| ID | Change | Where | Priority |
| --- | --- | --- | --- |
| W3.1 | `profile(entity_id)`: papers by year, top topics/methods/tasks, top partners (collaborators or co-authors), most cited papers, community; for organizations also sector, country, Wikipedia line. Result kind `profile`; view = card | `tools.py`, `catalog.py`, new `ProfileCard` in the frontend | Must |
| W3.2 | `sector` filter (`academia`, `industry`, `government`, `nonprofit`) and `by=sector` grouping, from `Organization.sector` (data is there: 2,047 organizations with a sector) | `tools.py` (`normalize_filters`, `GROUPINGS`), affiliation index | Must |
| W3.3 | Filters that require all values: `<kind>_all` keys (e.g. `dataset_all: [ImageNet, CIFAR-10]`) | `_FILTER_PROPERTIES`, `matching_paper_ids` | Should |
| W3.4 | `series(entity_ids, measure, years)`: one series per entity per year, for organizations, researchers and subjects (count or share). Replaces `by=organization_year` and the share-only trend chart for "per year" questions | `tools.py`, chart contract | Must |
| W3.5 | `trend` rows expose `papers_by_year` as columns and a chart measure chosen by the call (`measure: share or paper_count`) | `tools.py:2781`, 2793 | Must |
| W3.6 | Specialisation: "specialize" goes to `rank(scope, measure=lift)` with a minimum number of papers; `aggregate(metric=share)` gets `min_group_papers` (default 5) so one-paper organizations are not listed at 100% | `tools.py`, catalog text | Should |
| W3.7 | `path`: by default, avoid hub nodes (Topic and Venue) unless the question names one. Prefer evidence chains through papers and people. Return up to 3 paths with their support counts | `shortest_path`, `tools.py:1632` | Should |
| W3.8 | Collaborator lists omit the organization's own sub-units (`PART_OF`), with a note ("Tsinghua Shenzhen International Graduate School is part of Tsinghua University; excluded") | `neighbors` | Should; record the decision |
| W3.9 | `community`: members sorted by centrality, including the queried entity and its rank; the report title is in the rows | `tools.py:2515` | Could |
| W3.10 | Result handles for follow-ups: history stores each answer step's call. `"$turnN.ids"` re-runs that call to get the whole set (221 collaborators, not 10). The step note says how many were used | `conversation.py`, `agent.py _resolve` | Must |

The catalog descriptions are rewritten to match (W6). `aggregate` keeps counts, shares, citations
and growth only. Per-year series move to `series`, and the "entity_ids are either groups or
restrictions" rule is stated once with an example.

### W4. Generation: claims with references (Should) — fixes B12, B13

- **W4.1 Writer input.**
  - Only `answer_steps`, plus the `intent` and any `assumptions`.
  - Each column gets a `meaning` in the result contract, for example `share`: "this
    organization's papers on the subject ÷ all its own papers". The writer sees the meaning next to
    the value.
  - `shown`/`total` is stated as data: `{"rows_shown": 10, "rows_total": 635}`.
- **W4.2 Grammar-constrained output** (`answer.py`):
  ```json
  {"lead": "{a} has the most papers on reinforcement learning, {n}.",
   "items": [{"text": "{a}: {n}", "refs": {"a": [2, 0, "name"], "n": [2, 0, "paper_count"]}}],
   "refs": {"a": [2, 0, "name"], "n": [2, 0, "paper_count"]},
   "notes": ["caveat text"], "papers": ["paper:aaai:2024:…"]}
  ```
  Code fills every `{x}` from `[step, row, field]` using `format_value`. So:
  - numbers and names cannot be invented or taken from another step (multi-1 is impossible);
  - "N of M shown" is added by code only when `rows_total > rows_shown`;
  - `[step N]` footnotes are attached from the refs, so the model writes no brackets.
- **W4.3 Checks.** For text with references:
  - The reference must resolve.
  - A literal number in the prose outside a placeholder is rejected, except years and numbers in
    the question.
  - Papers must come from answer-step rows.

  The capitalized-name check stays only for text without references: excerpts, findings and
  replies. It is fixed so that "in", "at" and "on" no longer join two names ("Tsinghua
  University in AAAI").
- **W4.4 Fallback without a row dump.** When the writer fails twice, code writes one sentence per
  result kind from the same reference model ("Tsinghua University leads with 60 papers, then CAS
  (50) and UCAS (39); the table lists the top 10 of 635."). The "could not write a summary"
  message is not used unless no rows exist.
- **W4.5 Text answers** (`search_text`, `search_communities`) keep prose. Each sentence must cite at
  least one paper or finding from the rows. Duplicate excerpts from one paper are merged before
  writing.

Acceptance: dev questions multi-1, cmp-1, trend-1 and trend-4 produce no misattributed values
and no false "the table has the rest". Fallback rate < 5% of dev turns (2 of 67 today, both false
positives).

### W5. GraphRAG retrieval, index `rag-v2` (Should) — fixes the gaps found in local and global search

Findings, in addition to the audit:

- **Coverage.** `rag-v1` abstract chunks cover only **5,893 of 13,617 papers (43%)**: single
  sentences that mention an extracted entity, capped at 12,000 and ranked by in-citations. 2025 has
  29.7% of papers but only 17.3% of chunks.
- **Entity linking in local search** uses vector similarity of entity descriptions only
  (`retrieval.py:68`). It ignores the graph lookup and S2.
- **No lexical retrieval, no diversity:** duplicate excerpts from one paper appeared (text-3).
- **Global search is not global.** It maps over the 14 reports closest to the query. A "main
  themes" question therefore reads 14 reports selected by similarity to the words "main themes",
  not the 16 Level-1 research communities. Map batches run one after another (22–27 s).
- **Community-report numbers lose their meaning** in map claims ("Multimodal learning: 1702 papers"
  is a community size).

Tasks:

- **W5.1 Full-corpus chunks.** For every paper with an abstract (13,617 available in
  `data/interim/enrichment-v1/texts.jsonl`), make windows of 2–3 sentences prefixed with the title.
  Store year, venue and linked entity IDs per chunk. This is about 60–80K vectors at 384 dimensions,
  roughly 100 MB as float32. Store as float16, or keep the full set only in the local index if the
  deployment artifact size matters. Output: `data/processed/rag-v2/`, config
  `configs/rag-v2.yaml`; `rag-v1` stays as it is.
- **W5.2 Hybrid retrieval.** Add SQLite FTS5 (BM25) over the same chunks, fused with the vector
  results (reciprocal rank fusion, k = 60). Then MMR (λ ≈ 0.7) and at most 2 chunks per paper.
- **W5.3 Graph-guided local search.** When S2 linked entities, search only chunks whose papers link
  to those entities first, and use the whole corpus only as a top-up. Add the top 1-hop neighbours
  that share papers with the linked entities, and the reports of their L0 and L1 communities.
  This is the entity-centred local search of spec §6.2, with real linking.
- **W5.4 Embedding model.** Keep `all-MiniLM-L6-v2` by default: the planner writes English
  queries. Option: `intfloat/multilingual-e5-small` (384 dimensions, needs the
  `query:`/`passage:` prefixes), measured on the held-out Vietnamese items before adoption. The
  model revision must be pinned (the audit noted it is unpinned today).
- **W5.5 Global search as map-reduce over a level.**
  - For questions about the whole corpus (intent `rows: none`, no linked subject), map over **all
    16 Level-1 research reports**.
  - For a global question about one subject, map over the L0 children of the L1 communities that
    contain the linked subject.
  - Map batches run in parallel: llama.cpp has slots, and OpenRouter takes concurrent requests.
    Expected global latency is about 8–10 s instead of 22–27 s; this is a target to measure, not a
    measured value.
  - Map claims carry typed numbers, for example `{"value": 1702, "meaning": "papers in the
    community"}`, so the writer cannot present a community size as a topic count.
- **W5.6 Optional reranker.** A cross-encoder (`cross-encoder/ms-marco-MiniLM-L-6-v2`, CPU) over
  the top 40 fused chunks. Adopt only if the held-out text questions improve and latency stays
  below +1 s.
- **W5.7 Evaluation of retrieval.** Recall@10 of the papers behind the 15 `qa-eval-v1`
  *development* global and trend questions and the dev text questions, `rag-v1` against `rag-v2`.
  Test questions are not used.

### W6. Prompts and instructions (Must, with W2)

- **W6.1 `ask-agent-v2` system prompt.** Shorter than today's, with five sections:
  1. Role and scope: any question about these papers, people, organizations and subjects is in
     scope. "Tell me about X" uses `profile`.
  2. The reply object, including `intent`, `assumptions` and `answer_steps`.
  3. How to choose tools. This is guidance for the model, not code routing:

     | Shape of the answer | Tool |
     | --- | --- |
     | one entity overview | `profile` |
     | a count or ranking of a kind | `aggregate` |
     | per year | `series` |
     | a list of papers | `papers` |
     | partners or co-occurring entities | `neighbors` |
     | how two entities connect | `path` |
     | network importance | `rank` |
     | what papers say | `search_text` |
     | themes of the field | `search_communities` |

  4. Rules: write mentions or linked IDs; restrictions as stated; state an assumption instead of
     asking.
  5. Four or five compact worked examples from the **dev** set only: a ranking with a sector
     filter, a per-year comparison of two entities, a set followed by a query on it, a
     profile, a text question.
- **W6.2 Catalog text.** Each tool gets one example call and what its rows mean. The catalog is
  generated from `TOOLS` as now, so the descriptions, the grammar (W2.1) and the checks come from
  one source.
- **W6.3 Observation format.** Rows are shown with column meanings (W4.1). Rejected calls are shown
  with their fix (W2.4). Linked mentions are shown at the top (W2.3).
- **W6.4 `ask-answer-v2` writer prompt:** the reference-filled form (W4.2), one rule list, the
  meaning of each result kind, no format template that forces the model to claim "the table has
  the rest".
- **W6.5 Versioning.** New prompt versions get new cache keys. The LLM call log records
  `prompt_version`. Old versions stay for `qa-eval-v1` reproduction at `36f0a65`.

### W7. Conversation (Should)

- History holds per-turn result handles (W3.10), the intent and the restrictions. The venue list is
  also kept, which today is dropped (`conversation.py:188`).
- "Show more", "next 10" and "all of them" are answered by repeating the answer step's call with a
  larger `limit` or `offset`. The prompt has an example for this; there is no phrase rule. The
  coverage check accepts it.
- Ordinal references ("the second one") use the latest answer step's displayed order. When ranks
  are tied, the reply says so ("tied second: A, B, C").
- Follow-up suggestions come from the result kind, as today, and also from the intent.

### W8. Evaluation, release and documentation (Must)

- **W8.1 Decision D049** in `docs/decisions.md`: what changed, why, and the evidence (audit,
  dev/held-out results). Amend spec §6.2–§6.4 and add an Ask section to the data dictionary for
  the result contract (`answer_steps`, `intent`, `view`, column meanings).
- **W8.2 Tests.** Unit tests:
  - the schema builder;
  - argument repairs;
  - the coverage check;
  - reference filling;
  - layout choice;
  - superseded-step detection;
  - same-name researchers (no merging);
  - topic abstention in text answers;
  - repeated support records in neighbour counts.

  Browser tests: `ask-evidence.spec.ts` gets one case per result kind. Run `make test-quick`,
  `test-browser` and `test-live`.
- **W8.3 Demo cache.** Re-record `demo-cache-v4.json`; `v3` stays as it is.
- **W8.4 Course evidence.** Run `qa-eval-v1` test questions **once** on the final code with
  Qwen3.5-4B. Report it as "Ask v2 (post-evaluation revision)" next to the frozen v1 scores, with
  the same metrics. Do not tune on it afterwards. The held-out paraphrase results are reported as
  AI-assessed structural pass rates.
- **W8.5 Production.** Run the regression suite on OpenRouter Qwen3.5-9B. Check strict-schema
  support and token use per question. The D046 + D047 + D049 release follows
  `ops/azure/navigator-deployment.md` section 5 with a new artifact bundle (index `rag-v2`, demo
  cache v4).

## 5. Targets

These are targets for the plan, not measured results. They are measured on the held-out set
unless noted.

| Measure | Audit (dev set, 6 Dec) | Target |
| --- | --- | --- |
| Single questions correct and complete (AI-assessed) | 25 of 53 | ≥ 42 of 53 dev; held-out reported, not tuned |
| Declined or clarified although answerable | 7 | ≤ 1 |
| Views that contradict the answer | 4 | 0 |
| Graph edges inside one layout column | 43% | 0% |
| Row kind matches the question (structural) | not measured | ≥ 95% |
| Same plan in 3 runs | not measured | ≥ 90% with one slot |
| Median / p95 latency, 4B local | 5.5 s / ~25 s | ≤ 6 s / ≤ 15 s |
| Median tokens per turn | 5.5K | ≤ 5K |
| Text-index paper coverage | 43% | 100% of papers with abstracts |

## 6. What is deliberately not done

- **No keyword router**, no intent classifier trained on phrases, no regex per question type.
  Understanding stays with the model; code checks structure.
- **No Cypher written by the model** (spec §6.3).
- **No agent framework.** The loop stays the D047 loop with stronger contracts.
- **No full typed-query compiler in this plan** (§7). The intent sketch (W2.2) gives most
  of its checking power at a fraction of the cost.

## 7. Next stage: one typed query specification

As a next stage, replace the planning loop with one typed specification that the
model fills under a grammar and code compiles:

```json
{"measure": "...", "group_by": ["..."], "filters": [{"field": "...", "op": "any|all|not", "values": ["<mention>"]}],
 "population": {"related_to": "<mention>", "via": "collaborated_with|..."},
 "output": "ranking|series|comparison|list|path|profile|excerpts|findings", "limit": 10, "assumptions": ["..."]}
```

- Multi-hop questions become nested `population` specifications. Every specification that can be
  written can be executed.
- Short specifications allow three samples and a majority vote for stability.
- W2.2's `intent` is designed as a subset of this, so the move is incremental.

## 8. Risks

| Risk | Mitigation |
| --- | --- |
| llama.cpp rejects or slowly compiles a large `anyOf` grammar | Measure in W2.1. If needed, use a grammar for the tool name and one per-tool schema in a second short call, or keep only enums and `additionalProperties` |
| OpenRouter ignores strict schemas for the 9B model | Keep validate-and-repair. Measure the rejection rate in W8.5 |
| The writer's reference form reads stiffly | The lead sentence is free text with placeholders. Fallback is the per-kind summary (W4.4) |
| `rag-v2` artifact too large for the VM | float16 vectors; FTS5 index on disk; measure size before release |
| Overfitting prompts to the 67 audit turns | Held-out set frozen in W0.3. Its failures are never inspected during tuning |

## 9. Order of work

The order follows dependencies; each stage has an exit check.

| Order | Work | Depends on | Exit check |
| --- | --- | --- | --- |
| 1 | W0 runner, assertions, held-out set committed | — | Baseline reproduced |
| 2 | W1 views | W0 | Render assertions pass on dev; browser tier green |
| 3 | W2 + W3 + W6 | W0; W1.1 for `answer_steps` | Dev structural pass ≥ 90%; declines ≤ 1 |
| 4 | W4 writer; W7 handles and "show more" | W2.2 intent, W3.10 handles | No misattributed values on dev |
| 5 | W5 `rag-v2`, hybrid, graph-guided local, level-wide global | W2.3 linking | Retrieval recall on dev; global latency measured |
| 6 | W8: held-out run, `qa-eval-v1` once, 9B run, D049, docs, demo cache v4 | all above | All tiers pass; release decision |

Each stage ends with a local commit and a work-log checkpoint, as AGENTS.md requires. Pushing and
deploying happen only when the user asks.
