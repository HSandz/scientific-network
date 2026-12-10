# WORK-2026-12-09-003 — Corrective data-quality audit

| Field | Value |
| --- | --- |
| Status | completed |
| Recorded | 2026-12-09 23:30 +07:00 (Asia/Bangkok) |
| Finalized | 2026-12-09 23:48 +07:00 (Asia/Bangkok) |
| Contributor | Codex |
| Related task | User-authorized Phase 2.1 corrective audit |
| Git state | f69bc3f with pre-existing Phase 1/2, docs, prompts, acquisition and slides work |

## Objective

Audit Phase 2 final affiliations and sectors, trace analogous frozen cases, and generate a versioned offline candidate under the inherited Phase 1 eligibility rules.

## Changes and findings

- Reproduced all 29 Phase 2 final affiliations. Retained 16, replaced three
  US Augsburg mappings with Germany, and withheld three VRAIN and seven
  University of Alberta triples. The latter contradicted the published
  first-page markers. The corrective gates distinguish attribution and
  institutional identity and allow independently supported multiple affiliations.
- Seven existing observations have evidence for removal. Their seven
  independently supported counterparts retain all seven positions. The
  corpus diagnostic found 3,807 groups. The bounded review of six groups
  yielded 20 unresolved observation decisions.
- Four sector proposals passed, Amii changed to nonprofit, and 12 stayed
  unknown. NIWA has an inactive record and a documented 2025 merger.
- Rechecked and preserved all 473 authorship proposals. Verified 20 affiliation
  triples at 16 of those positions. The corrected projection has 50,887
  authored positions and 48,275 affiliated positions with 56,280 triples.
- The source snapshots contain 104 request descriptors and 77 usable
  responses. The PDF audit used 15 first pages. The unused and blocked routes
  are retained in the cache receipts. No source text was redistributed.

## Verification

| Command or check | Outcome |
| --- | --- |
| `UV_OFFLINE=1 uv run --locked python -m scientific_network.quality.phase2_corrective --output data/processed/data-quality-phase2-corrective-v1` | Exit 0. Wrote 15 files with 3,180 input pins. |
| Same generation with `PYTHONHASHSEED=17` and `--output data/processed/data-quality-phase2-corrective-v1-replay` | Exit 0. Recursive diff exited 0 and all 15 SHA-256 digests matched. |
| `python3 reports/runs/WORK-2026-12-09-003/reconcile.py data/processed/data-quality-phase2-corrective-v1` | Exit 0. Independently reconciled four scenarios, all 10 strata, 65,507 positions and 14 output hashes. |
| `UV_OFFLINE=1 uv run --locked pytest -q tests/test_data_quality_phase1.py tests/test_data_quality_phase2.py tests/test_data_quality_phase2_corrective.py tests/test_release_acquisition.py` | Exit 0, 76 passed. |
| `UV_OFFLINE=1 uv run --locked pytest -q -rs -k 'not live_neo4j_tools_integration'` | Exit 0, 1,052 passed, one empty-parameter skip, one live test deselected, one existing igraph warning. |
| `git diff --check` and pre/post SHA-256 inventory | Exit 0. Of 12,371 files, 12,368 matched. Intentional edits were limited to the status, decisions and work-log index. HEAD remained `f69bc3f`. |

The initial inventory command used an unavailable `python` executable. It was
rerun with `python3` before changes to protected paths. The first diagnostic
generation stopped on two PDF glyph/spelling differences in the ordered
byline. The source-specific spellings were pinned against the exact publisher
PDF and the official ordered byline. All 15 PDF checks and final replays passed.

## Decisions and limitations

[D053](../decisions.md#d053--phase-21-corrective-candidate-2026-12-09) records the
policy. Remaining affiliation gaps and inconclusive sectors are recorded as
unresolved. Semantic correctness is `not_measured`. Review-only observations
do not change projected coverage. No graph build, DB operation, model
evaluation, commit, push or deployment ran.

## Next step

The [candidate manifest](../../data/processed/data-quality-phase2-corrective-v1/candidate-change-manifest.json)
is ready for a separately authorized offline Phase 3 builder run. Validate
the eligible observation actions and derived-edge counts before any promotion
decision. The [aggregate report](../../reports/data-quality-phase2-corrective-v1/data-quality-report.md)
links the source, replay, reconciliation and preservation receipts.
