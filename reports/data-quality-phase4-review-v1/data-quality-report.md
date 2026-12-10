# Phase 4.1 staging and literal evidence review

Candidate `enriched-eb4276f1526b` remains ready for independent local staging review. Candidate Ask is disabled. Live answer generation and semantic answer quality are untested, which blocks full production feature parity.

## Shutdown and recovery

The independent reviewer reported that the initial default 10-second stop forced a SIGKILL (exit 137, OOM false). Retained Neo4j logs show shutdown began at 19:03:18 UTC on 9 December. Docker’s current state reflects the later exit, so the original exit code and OOM flag are historical reviewer evidence.

The reviewer restarted the same container and verified 50,356 application nodes, 243,343 application relationships, 13,617 Paper, 32,402 Researcher, 12,000 RagChunk, 4,315 RagEntityDesc and 235 RagReport. Amii was `nonprofit`, and the observed graph version was `enriched-eb4276f1526b`. The reviewer then passed a 60-second timeout to Docker. Phase 4.1 independently verified Neo4j’s `Stopped.` marker at 19:55:54 UTC, Docker exit 0 with OOM false, both volumes with the expected Compose project labels, and no HTTP, Bolt, API or frontend listener on the staging ports. The database stayed stopped during Phase 4.1. The index version `rag-phase4-candidate-v1` comes from the original staging health and bundle. The recovery check verified index label counts. [Final-state receipt](../runs/WORK-2026-12-10-002/staging-final-state.json)

The stop action now passes 60 seconds to Docker for the verified container ID. The original identity and import receipts remain intact. Use `data/processed/phase4-candidate-bundle-v3/manifest.json` with the Phase 4 restart commands. It updates only the staging module hash in the v2 manifest. The API command accepts that single change against the original import receipt. The v3 manifest passed full offline bundle verification. [Restart instructions](../data-quality-phase4-v1/data-quality-report.md#local-staging-restart)

## Literal evidence census

| Source type | Rows | Exact string match | Surface difference | No stored surface |
| --- | ---: | ---: | ---: | ---: |
| `openalex_abstract_or_title` | 15,465 | 14,918 | 311 | 236 |
| `official_roster_title` | 2 | 2 | 0 | 0 |
| **Total** | **15,467** | **14,920** | **311** | **236** |

All extracted graph evidence IDs resolve, all source text SHA-256 values agree, and all recorded spans are in bounds and match the graph offsets. The 18 records pinned to `extraction-title-variants.jsonl` give 17 exact matches and one two-span relation with no stored surface. The other 15,449 records use `texts.jsonl`.

Code inspection confirmed that extraction can expand an acronym before writing the graph’s single-mention `surface`. All 311 differences reproduce that expansion on the exact pinned snapshot. Acronym-only examples include `CNN` (5 rows), `GNNs` (17), and `DRL` (2). The audit compares strings and does not adjudicate the scientific claims or the meaning of an expansion. Quote from `raw_surface_parts`, which preserves each literal span in recorded order. `canonical_surface` retains the original graph mention label, which may be acronym-expanded. The 236 two-span relations have null `canonical_surface` and `exact_match` because the graph stores no string surface for them. [Candidate normalization](../../src/scientific_network/enrich/candidates.py) · [Evidence writer](../../src/scientific_network/enrich/relations.py) · [Historical span check](../../src/scientific_network/quality/phase3_enriched.py)

Run from the repository root with a fresh ignored output directory.

```bash
UV_OFFLINE=1 uv run --locked python -m scientific_network.quality.phase4_review \
  --output data/processed/data-quality-phase4-review-v1
```

The local restricted manifest records candidate bindings, input, code and configuration hashes, and ledger SHA-256 `acfaab6368c8b17e0297a97f9e6252c168479359fe889f2d5e1aed6ce75d9a10`. The ledger and manifest live in a mode-0700 ignored directory. [Local audit manifest](../../data/processed/data-quality-phase4-review-v1/manifest.json)

## Preserved SHA-256 values

| Artifact | SHA-256 |
| --- | --- |
| Phase 3 base graph | `6b7f402b6b9e70d170d71237e40b1860468966556436fba0fb5c9e825bcadd6b` |
| Phase 3 enriched graph | `43d87f4b40afcc84e138807306e5cddd2607bdcd7e87a5b0f552fe084beef648` |
| Original Phase 4 bundle v2 | `1d7b268bf51f4d1f6bea03cc11585ce403a4a059b3dd2ef6ef8e0d028538f6e2` |
| RAG vector SQLite | `4be82067a40e2679b16bb0124ac8831339fa459e6abc723ce416e70a5f8e2abe` |
| Evidence and affiliation SQLite ledger | `a05fb2bd000880a7f5149602ad24be40ded0ad40b348fcb172bfca7b22e155e0` |
| Separate compressed affiliation index | `1ccd48a02ab126efb542009b10658fef130e5cd20a002c8bdd32b8d973eb31dd` |

All eight earlier Phase 4 package and replay manifests and the selected original run receipts matched their pre-work hashes. The new v3 review bundle SHA-256 is `6e90f241d9280af81d741b71305e3ca87b4e055eeb9752f83ab08c131d4ce139`. [Preservation check](../runs/WORK-2026-12-10-003/protected-after.log)
