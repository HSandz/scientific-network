# Ask regression suites

`dev-v1.jsonl` preserves the 53 single questions and 14 conversation turns from the
6 December Ask audit. `holdout-v1.jsonl` was authored in a fresh context with only
the category list, the graph schema and read-only access to enriched Neo4j for
entity IDs. Its first Git checkpoint freezes it for D049. Keep per-turn holdout
results out of development.

Use Neo4j enriched on Bolt 7690 and the local Qwen3.5-4B server on 8081.
Run from the repository root with the Python environment and frontend dependencies
installed. The runner checks the model's active slot setting before it starts.
This command uses one llama.cpp slot.

```sh
uv run python apps/research-explorer/scripts/ask_regression.py \
  --in-process --slots 1 --suite dev --runs 3 \
  --out reports/runs/<work-id>/dev
```

Use `--api http://127.0.0.1:<port>` to replay the same cases through SSE on a local
Navigator API. Configure that API to use :7690 and the same local model. The
runner disables the demo cache. Its frontend bundle folds the events and constructs
history and evidence using the same code as the app.

Use a fresh output directory for each run. It contains raw payloads, runtime metadata,
a structural and render summary, and detailed dev assertions. The standard holdout
command takes one pass and emits only the aggregate summary. Preserve the raw holdout
payloads for reproducibility in ignored run directories and leave them unopened until
W8. Use `--holdout-final` for the final detailed holdout run.

A replay scores an existing complete run using stored payloads.

```sh
uv run python apps/research-explorer/scripts/ask_regression.py \
  --replay reports/runs/<work-id>/dev/payloads.jsonl --suite dev \
  --out reports/runs/<work-id>/dev-replay
```

The structural score checks outcome and compatible answer steps, row kinds,
dimensions, executed filters, graph IDs and the extra call requirements recorded
for individual development cases. The render score checks same-column edges,
chart measures and views that can be traced to unintended steps. Legacy chart
provenance is inferred from its step contract. The stable-plan rate requires the
executed tool sequence, arguments, statuses and outcome to agree on each repetition.
Report prose judgments separately, with the evaluator and its evidence.
