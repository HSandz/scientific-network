# WORK-2026-12-09-001 — Deterministic data quality Phase 1

| Field | Value |
| --- | --- |
| Status | completed |
| Recorded | 2026-12-09 22:12 +07:00 (Asia/Bangkok) |
| Contributor | Codex |
| Related task | User-authorized Phase 1 |
| Git state | f69bc3f with existing documentation edits and untracked prompts and slide assets |

## Objective

Replay frozen OpenAlex matching, audit all official positions and measure coverage offline.

## Baseline checkpoint

Verified 714 frozen input files and matched all available SHA-256 pins. Independently reconciled roster and frozen works by paper ID and retained fields. Counted 13,617 papers, 65,507 positions, 13,606 accepted works and 11 review cases (9 duplicate DOI, 2 author-count disagreements). Seven accepted singleton responses disagree with the official DOI across 21 positions. A separate accepted work has a year disagreement. The original matcher at fba084d lacked exact DOI validation for singleton candidates. HEAD already includes that check.

## Changes and findings

- Centralized the DOI, title, author count, year and work identifier checks in
  the acquisition matcher. Batch, singleton and offline replay share candidate
  collection and matching. The existing title threshold and official landing-page
  tie-breaker are preserved.
- Added the offline Phase 1 CLI. It reconciles original work fields and review
  candidates with the cache, checks v4 position and affiliation references,
  and writes seven artifacts under `data/processed/data-quality-phase1-v2/`.
  The [aggregate report](../../reports/data-quality-phase1-v2/data-quality-report.md)
  can be tracked. Record-level evidence and ledger data are ignored.
- Candidate review contains 19 works. Eight previously accepted papers move
  to review: seven singleton DOI disagreements and one duplicate DOI whose
  previously selected official-page record has a year disagreement. The eight
  papers have 24 official positions and 23 existing v4 authorships and affiliations.
- The replay used 344 cache requests. Four other cached requests used a
  different field selection and were hash-checked but not replayed. All 85
  referenced proceedings source objects matched their roster hashes.

## Verification

| Command/check | Outcome |
| --- | --- |
| `uv run --locked pytest -q` | Exit 0, 1,035 passed, 2 skipped. Skips were an empty CLI parameter set and unavailable Neo4j integration. |
| `uv run --locked python -m scientific_network.quality.phase1 --output data/processed/data-quality-phase1-v2` | Exit 0, 789 inputs recorded and hash-checked again after processing. Initial v1 output was preserved. |
| `PYTHONHASHSEED=17 uv run --locked python -m scientific_network.quality.phase1 --output data/processed/data-quality-phase1-v2-replay` | Exit 0, seven independently regenerated artifacts. Both output paths must be unused when running these commands. |
| `diff -qr data/processed/data-quality-phase1-v2 data/processed/data-quality-phase1-v2-replay` | Exit 0, byte-identical outputs across both runs. Full hashes are in the local input manifest. |
| Independent CSV/JSONL count and key comparison | Exit 0, 13,617 papers and 65,507 unique, contiguous official positions. All 24 position eligibility changes trace to the eight paper decisions. |
| `sha256sum --quiet -c` on the saved baseline, proceedings and original-work inventories | Exit 0. Original work and all frozen inputs match. HEAD remains `f69bc3f`. |

## Decisions

[D051](../decisions.md#d051--offline-deterministic-matching-candidate-and-coverage-audit-2026-12-09)
defines the scope of the replay and v4 coverage projection.

## Open issues and limitations

The review queue needs exact DOI evidence, a unique official landing-page record,
a reconciled proceedings byline or date/version evidence, depending on the case.
Identity and affiliation gaps need position-specific source evidence. Semantic
quality is unmeasured. No live Neo4j validation or import was performed.

## Next step

Use the review rows and coverage report as frozen inputs if a later phase is
authorized. Any graph promotion requires a separate decision.

## Corrections

None.
