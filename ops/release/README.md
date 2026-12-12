# Dataset release builds

Run from the repository root using the Python 3.12 environment at the compatible
source commit. The existing `data-v1` tag keeps the historical builder and assets.

```bash
uv run --no-sync python ops/release/build-data-release.py \
  --config ops/release/data-v2.json --out-dir reports/runs/data-release-v2-new
```

Choose a new output directory on each run. The config lists each approved
artifact and SHA-256. Tracked inputs come from the compatible commit, including
the sanitized replay fixtures. The frozen graph sources, Phase 4 candidate
analysis and GraphRAG artifacts, and abstract scanner corpus are local inputs.
A public checkout can validate and use the release, while rebuilding requires
access to these original inputs.

## Redistribution review

Apply [source policy](../../docs/source-policy.md) and [data terms](../../LICENSE-DATA.md).
Reassess any changed input before updating its allowlisted hash.

- Graph fields include bibliographic facts, controlled labels, short entity names
  and surface forms, identifiers, affiliations, relation properties, evidence
  locators and digests. Topic sentences and publisher evidence excerpts are
  removed. The candidate retains a separate digest map for observed excerpts so
  the v1 public importer can read both bundles without a schema change.
- Analysis exports contain graph identifiers, metadata, annotations, derived
  metrics and visualizations. Historic baselines retain their original snapshot
  and hash. Production analysis v3 was run on a decompressed draft of the public
  v1 graph. The candidate comparison preserves that historical binding.
- GraphRAG metadata includes index counts and model identity. Production
  Wikipedia text retains per-record CC BY-SA attribution and revision IDs.
  Candidate descriptions and community reports are deterministic templates.
  Replay excerpts are redacted recursively. Raw abstract chunks, vector stores,
  raw model output and prompts are outside the allowlist.
- Evaluation summaries retain denominators, sampling weights, agreement,
  sensitivity analyses, and interval limitations. The topic design in the
  candidate manifest carries only the aggregate strata and counts from the
  digest-bound assignment manifest. Run-related paths in hash manifests locate
  original inputs for authorized reproducers. Those manifests contain hashes,
  not the private artifacts. The v5 preparation report retains its original
  preparation-only status. The Main Benchmark and Topic Assignment Verification
  publish the completed results separately.
- The abstract scanner checks overlapping ten-token windows in decoded JSON and
  JSONL values, CSV cells, SVG text and other plain text, with a bibliographic
  title exception. Exact-phrase overlap is one check alongside the allowlist,
  source terms, nested field review and credential checks.

The builder safely extracts and verifies each archive, checks all member hashes,
and uses the public graph importer and structural validators against the extracted
graph. The detached manifests duplicate the archived manifests. `SHA256SUMS.txt`
covers both archives and detached manifests.
