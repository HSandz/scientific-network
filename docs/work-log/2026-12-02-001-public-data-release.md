# WORK-2026-12-02-001 — Research Trend Navigator public data release

| Field | Value |
| --- | --- |
| Status | partial |
| Recorded | 2026-12-02T17:40+07:00 (Asia/Bangkok) |
| Work performed | 2026-12-02 |
| Contributor | Codex |
| Related task | [WORK-2026-11-26-002](2026-11-26-002-final-non-report-fixes-release.md) |
| Git state | Started on `main` at `ea98ae9`, with existing documentation, CSV and prompt edits |

## Objective

Correct abstract redaction and the public graph import, verify the rebuilt bundle against a fresh Neo4j service, and publish the reviewed files as `data-v1`.

## Changes and findings

- The original draft matched its local asset checksums. An all-offset text scan found eight matching generated descriptions. The documented import rejected the draft graph at its v4 fingerprint check.
- The corrected builder checks overlapping ten-word windows in each text field. It allows exact known titles in bibliographic fields. It redacted 14,222 graph evidence excerpts and 14 generated descriptions in the new archive.
- The public loader checks the compressed asset and redacted base-layer fingerprints against the manifest and validates redacted topic evidence. Frozen graph files retain their original hashes.
- Published [GitHub release `data-v1`](https://github.com/HSandz/scientific-network/releases/tag/data-v1) at builder commit `1287bfa`. Remote `main` stayed at `ea98ae9`.

## Verification

| Check | Outcome | Evidence under `reports/runs/WORK-2026-12-02-001/` |
| --- | --- | --- |
| `uv run --locked pytest` | Exit 0, 876 passed and 2 skipped. The integration test on Bolt 7690 skipped during this suite. | `pytest.log` |
| `uv run --locked research-network validate --input tests/fixtures/synthetic_graph.json` | Exit 0, structural checks passed. | `offline-validate.json` |
| `uv run --locked python ops/release/build-data-release.py --out-dir …/data-release` | Exit 0 after allowing one exact known title in three bibliographic fields. Zero remaining ten-word matches. Checked all packaged file hashes and 231 Wikipedia attributions. | `build.log`, archive receipt |
| Source/export parity and a second text check | Node, edge, affiliation and enrichment records equal the source. The 14,222 graph evidence changes replace excerpts with hashes. An all-offset scan across line boundaries passed for all ten Markdown files. | Extracted archive and original graph |
| `research-network enrich load-graph --public-manifest` on extracted archive | Exit 0 on a fresh Neo4j 5.26.12 Community container. Direct Cypher counts matched 50,144 nodes, 242,048 relationships and 13,617 papers. Removed the temporary service and volumes. | `neo4j-public-load.json`, `neo4j-cleanup.log` |
| Signed-out GitHub downloads | Exit 0. Both downloaded assets byte-match the locally verified files. | `github-published.json`, `github-download/` |
| Zenodo draft transfer | Manifest completed with the matching MD5. Archive browser transfer stalled at 49%, the single-request retry timed out after 300 seconds, and multipart parts returned HTTP 403. Removed the failed archive entry with HTTP 204. | [Zenodo draft](https://zenodo.org/uploads/24746940) |

## Decisions

[D048](../decisions.md#d048--redacted-public-data-release-and-verified-neo4j-import-2026-12-02).

## Open issues and limitations

The public archive omits the abstract text index. Zenodo draft `24746940` uses the approved collective creator, public access, mixed licences and the GitHub release URL. DOI `10.5281/zenodo.24746940` is reserved in the draft. Zenodo verified the manifest. The browser upload stalled, the single-request retry timed out, and multipart part uploads returned HTTP 403. Removed only the failed archive entry. Workspace upload awaits authorization for a temporary `deposit:write` token.

## Next step

Upload the exact GitHub archive to the saved Zenodo draft after authorization for a temporary token or by browser. Compare the server checksum, publish the draft, then add the DOI to the GitHub release notes.

## Corrections

None.
