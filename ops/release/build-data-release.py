#!/usr/bin/env python3
"""Build the versioned Research Trend Navigator data release bundle locally.

Packs the enriched graph v3 (with abstract-sentence evidence excerpts removed), the enrichment,
quality and analysis outputs, the QA benchmark questions and references, the community reports and
entity descriptions, a MANIFEST.json with SHA-256 hashes, a README and per-source licence and
attribution notes. Follows docs/source-policy.md: no abstract text, no raw downloads, no PDFs.

The build scans bundled text for verbatim 10-word windows at every position in the local
OpenAlex abstracts. It excludes windows inside the source paper's title and fails on any
remaining match.

Usage (from the repository root):
  uv run python ops/release/build-data-release.py \
      --out-dir reports/runs/WORK-2026-11-26-001/data-release
Pass --config ops/release/data-v2.json to build the two data-v2 archives.
"""

from __future__ import annotations

import argparse
import csv
from collections import Counter
from datetime import datetime, timezone
import gzip
import hashlib
from io import TextIOWrapper
import json
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
from tempfile import TemporaryDirectory
import time
from typing import Any, Iterator, TextIO
from xml.etree import ElementTree

from scientific_network.enrich.graph5 import split_layers, v4_layer_sha256, validate_enriched
from scientific_network.enrich.public_graph import PublicGraphArtifact, read_public_graph
from scientific_network.graph.validate import validate_graph

RELEASE_ID = "research-trend-navigator-data-v1"
PUBLIC_GRAPH_PATH = "graph/enriched-graph-v3.public.json.gz"
GRAPH_PATH = Path("data/processed/enriched-graph-v3/graph.json")
GRAPH_SHA256 = "37ee8c59d8245d452e42575b7afbb13808b5f835d51c9ee838bd5581434633e3"
GRAPH_VERSION = "enriched-cb371912e308"
BASE_GRAPH_VERSION = "release-d3c788c3114a"
WORKS_JSONL = Path("data/interim/release-v1/works.jsonl")

LICENCE_CLASSES: dict[str, str] = {
    "graph": "mixed: see LICENSES.md and LICENSE-DATA.md (OpenAlex/ROR/Wikidata-derived facts CC0 1.0; Wikipedia titles, URLs and revision IDs; project-derived edges CC BY 4.0)",
    "project": "CC BY 4.0 (project-authored derived data; see LICENSE-DATA.md and LICENSES.md)",
    "ai_generated": "CC BY 4.0; AI-generated text (labelled 'AI-generated from graph data')",
    "wikipedia_mixed": "mixed: Wikipedia lead excerpts CC BY-SA 4.0 with per-record attribution; project/AI-generated descriptions CC BY 4.0",
    "source_manifest": "CC BY 4.0 (project-authored manifest of third-party sources; URLs, revision IDs, hashes; no source text)",
}

# (source path or directory, bundle path, licence class, description)
INCLUDES: list[tuple[str, str, str, str]] = [
    ("LICENSE-DATA.md", "LICENSE-DATA.md", "project", "Data licence terms (CC BY 4.0 for project-authored data; third-party terms preserved)"),
    ("data/processed/enriched-graph-v3/summary.json", "graph/summary.json", "project", "Graph v3 node/edge counts by label and predicate"),
    ("reports/enrichment-v1/sources.json", "enrichment/sources-e1.json", "source_manifest", "E1 enrichment source manifest (counts, licences, selection rules)"),
    ("reports/enrichment-v1/entities.json", "enrichment/v1/entities.json", "project", "E2 entity extraction outputs (v1)"),
    ("reports/enrichment-v1/linking.json", "enrichment/v1/linking.json", "project", "E2 Wikidata/Wikipedia linking outputs (v1)"),
    ("reports/enrichment-v1/cooccurrence.json", "enrichment/v1/cooccurrence.json", "project", "Method/task/dataset co-occurrence counts"),
    ("reports/enrichment-v1/k1-model-selection.json", "enrichment/v1/k1-model-selection.json", "project", "K1 extraction-arm model comparison"),
    ("reports/enrichment-v1/k1-model-selection.md", "enrichment/v1/k1-model-selection.md", "project", "K1 model selection report (with 2026-11-26 answer-quality arm)"),
    ("reports/enrichment-v3/graph-summary.json", "enrichment/v3/graph-summary.json", "project", "Enrichment v3 graph summary"),
    ("reports/enrichment-v3/link-guard.json", "enrichment/v3/link-guard.json", "project", "Linking guard decision"),
    ("reports/enrichment-v3/applied-to-decision.json", "enrichment/v3/applied-to-decision.json", "project", "APPLIED_TO adoption decision"),
    ("reports/enrichment-v3/type-conflicts.json", "enrichment/v3/type-conflicts.json", "project", "Entity type conflicts"),
    ("reports/enrichment-v1/quality.json", "quality/enrichment-v1/quality.json", "project", "E4 quality v1 (AI-assessed)"),
    ("reports/enrichment-v1/quality.md", "quality/enrichment-v1/quality.md", "project", "E4 quality v1 report"),
    ("reports/enrichment-v2/quality.json", "quality/enrichment-v2/quality.json", "project", "E4 quality v2 (AI-assessed)"),
    ("reports/enrichment-v2/quality.md", "quality/enrichment-v2/quality.md", "project", "E4 quality v2 report"),
    ("reports/enrichment-v3/quality.json", "quality/enrichment-v3/quality.json", "project", "E4 quality v3 (AI-assessed)"),
    ("reports/enrichment-v3/quality.md", "quality/enrichment-v3/quality.md", "project", "E4 quality v3 report"),
    ("reports/final-exam/analysis-v2", "analysis/analysis-v2", "project", "S1-S3 network analysis v2 (small world, ranking, communities, trends)"),
    ("data/manifests/qa-benchmark-v1/questions.jsonl", "benchmark/questions.jsonl", "project", "QA benchmark questions (frozen)"),
    ("data/manifests/qa-benchmark-v1/references-v1.jsonl", "benchmark/references-v1.jsonl", "project", "Deterministic Cypher reference answers (frozen)"),
    ("data/manifests/qa-benchmark-v1/receipt.json", "benchmark/receipt.json", "project", "Question freeze receipt"),
    ("data/manifests/qa-benchmark-v1/references-v1-receipt.json", "benchmark/references-v1-receipt.json", "project", "Reference freeze receipt"),
    ("reports/final-exam/qa-eval-v1/results.json", "evaluation/qa-eval-v1/results.json", "project", "QA benchmark results (graph agreement; AI-assessed citation, pairwise and supplementary sections)"),
    ("reports/final-exam/qa-eval-v1/results.md", "evaluation/qa-eval-v1/results.md", "project", "QA benchmark results report"),
    ("reports/final-exam/k1-answer/results.json", "evaluation/k1-answer/results.json", "project", "K1 answer-quality arm (development figures)"),
    ("reports/final-exam/k1-answer/results.md", "evaluation/k1-answer/results.md", "project", "K1 answer-quality arm report"),
    ("reports/final-exam/rag-v1/community-reports.json", "graphrag/community-reports.json", "ai_generated", "GraphRAG community reports (AI-generated from graph data)"),
    ("reports/final-exam/rag-v1/research-communities.json", "graphrag/research-communities.json", "project", "Research-graph Leiden communities used by GraphRAG"),
    ("reports/final-exam/rag-v1/entity-descriptions.json", "graphrag/entity-descriptions.json", "wikipedia_mixed", "Entity descriptions: Wikipedia lead excerpts (CC BY-SA 4.0, attributed), AI-generated and template text"),
    ("reports/final-exam/rag-v1/index-summary.json", "graphrag/index-summary.json", "project", "GraphRAG index summary"),
    ("reports/final-exam/rag-v1/report-stats.json", "graphrag/report-stats.json", "project", "Community report statistics"),
]

EXCLUSIONS: list[tuple[str, str]] = [
    ("Evidence `excerpt` text in graph v3 (14,222 inferred_topic records)", "Abstract sentences; source policy publishes IDs, locators and hashes, not abstract text. Replaced by `excerpt_sha256`."),
    ("data/processed/rag-v1/chunks.json", "Abstract sentence chunks (abstract text)."),
    ("data/processed/rag-v1/vectors.sqlite", "Stores abstract-chunk text next to the embeddings."),
    ("Generated entity descriptions with verbatim abstract matches", "Matched descriptions are replaced by `description_sha256` in `graphrag/entity-descriptions.json`."),
    ("data/interim/release-v1/works.jsonl and all OpenAlex responses", "Raw downloads; contain abstracts (inverted indexes); immutable local cache."),
    ("data/raw/** (including data/raw/enrichment-v1 Wikipedia/Wikidata fetches)", "Raw downloads; Wikipedia page text stays local (source policy)."),
    ("Paper PDFs and GROBID TEI", "Not redistributable; none are bundled."),
    ("LLM caches and call logs (data/interim/**/llm-cache, reports/runs/**)", "Prompts contain abstract text; run logs are local."),
    ("reports/final-exam/qa-eval-v1/raw-outputs.jsonl and judging packets", "System answers can quote abstract sentences; packets contain abstracts. Results summaries are included instead."),
    ("Audit and topic-label review sheets (reports/release-v*/audit, completed/*)", "Show abstracts or abstract excerpts to reviewers (see reports/final-exam/repo-hygiene-2026-11-26.md)."),
    ("Frozen v4 graph file (data/processed/release-graph-v4)", "The v3 graph already contains the full v4 core layer; the v4 file stays frozen and local."),
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def git_head() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def write_public_graph(dest: Path) -> dict[str, Any]:
    actual = sha256_file(GRAPH_PATH)
    if actual != GRAPH_SHA256:
        raise SystemExit(f"graph SHA-256 mismatch: expected {GRAPH_SHA256}, got {actual}")
    g = json.loads(GRAPH_PATH.read_text(encoding="utf-8"))
    if g.get("graph_version") != GRAPH_VERSION:
        raise SystemExit(f"unexpected graph_version {g.get('graph_version')}")
    source_base_layer_sha256 = g["base_layer_sha256"]
    redacted = 0
    for ev in g.get("evidence") or []:
        x = ev.get("excerpt")
        if isinstance(x, str) and x:
            ev["excerpt_sha256"] = hashlib.sha256(x.encode("utf-8")).hexdigest()
            ev["excerpt"] = None
            redacted += 1
    base_layer, _ = split_layers(g)
    public_base_layer_sha256 = v4_layer_sha256(base_layer)
    g["public_release"] = {
        "release_id": RELEASE_ID,
        "derived_from_graph_sha256": GRAPH_SHA256,
        "base_layer_sha256": public_base_layer_sha256,
        "evidence_excerpts_redacted": redacted,
        "note": "Identical to graph v3 except evidence excerpts (abstract sentences) are replaced by their SHA-256.",
    }
    dest.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(dest, "wt", encoding="utf-8", compresslevel=9) as fh:
        json.dump(g, fh, ensure_ascii=False, separators=(",", ":"))
    return {
        "path": PUBLIC_GRAPH_PATH,
        "source_base_layer_sha256": source_base_layer_sha256,
        "public_base_layer_sha256": public_base_layer_sha256,
        "redacted_excerpts": redacted,
        "nodes": len(g["nodes"]),
        "edges": len(g["edges"]),
    }


_TOK = re.compile(r"[a-z0-9]+")


def _windows(words: list[str], window: int) -> Iterator[str]:
    for i in range(len(words) - window + 1):
        yield " ".join(words[i:i + window])


def abstract_scan_inputs(window: int = 10, *, works_path: Path | None = None) -> tuple[set[str], set[str]]:
    """Collect overlapping corpus windows, excluding windows from the same paper's title."""
    works_path = works_path or WORKS_JSONL
    if not works_path.is_file():
        raise SystemExit(f"{works_path} is required for the abstract scan")
    shingles: set[str] = set()
    titles: set[str] = set()
    with works_path.open(encoding="utf-8") as fh:
        for line in fh:
            o = json.loads(line)
            oa = o.get("openalex") or {}
            words = _TOK.findall((oa.get("abstract") or "").lower())
            title = _TOK.findall((oa.get("title") or "").lower())
            if title:
                titles.add(" ".join(title))
            title_windows = set(_windows(title, window))
            shingles.update(w for w in _windows(words, window) if w not in title_windows)
    return shingles, titles


def _has_window(text: str, shingles: set[str], window: int = 10) -> bool:
    words = _TOK.findall(text.lower())
    return any(w in shingles for w in _windows(words, window))


def sanitize_entity_descriptions(path: Path, shingles: set[str]) -> int:
    """Redact the few generated descriptions that copied a clause verbatim from an abstract."""
    data = json.loads(path.read_text(encoding="utf-8"))
    n = 0
    for rec in data.get("descriptions") or []:
        desc = rec.get("description")
        if isinstance(desc, str) and _has_window(desc, shingles):
            rec["description_sha256"] = hashlib.sha256(desc.encode("utf-8")).hexdigest()
            rec["description"] = None
            rec["description_redacted"] = "generated text quoted an abstract verbatim; not redistributed (docs/source-policy.md)"
            n += 1
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return n


def _json_text_fields(value: Any, *, is_title: bool = False) -> Iterator[tuple[str, bool]]:
    if isinstance(value, str):
        yield value, is_title
    elif isinstance(value, list):
        for item in value:
            yield from _json_text_fields(item)
    elif isinstance(value, dict):
        is_paper = value.get("label") == "Paper"
        for key, item in value.items():
            yield key, False
            yield from _json_text_fields(item, is_title=_title_field(key, is_paper))


def _title_field(key: str, is_paper: bool) -> bool:
    return key in {"title", "paper_title"} or (is_paper and key == "name")


def _text_fields(stream: TextIO, suffix: str) -> Iterator[tuple[str, bool]]:
    if suffix == ".json":
        yield from _json_text_fields(json.load(stream))
    elif suffix == ".jsonl":
        for line in stream:
            yield from _json_text_fields(json.loads(line))
    elif suffix == ".csv":
        reader = csv.DictReader(stream)
        for column in reader.fieldnames or []:
            yield column, False
        for row in reader:
            is_paper = row.get("label") == "Paper"
            for column, value in row.items():
                if isinstance(value, str):
                    yield value, _title_field(column, is_paper)
    else:
        yield from ((line, False) for line in stream)


def abstract_scan(bundle: Path, shingles: set[str], titles: set[str], window: int = 10,
                  *, check_privacy: bool = False) -> dict[str, Any]:
    """Count matches in logical text fields, exempting verified bibliographic titles."""
    hits: dict[str, int] = {}
    for path in sorted(bundle.rglob("*")):
        if not path.is_file():
            continue
        compressed = path.suffix == ".gz"
        opener = gzip.open if compressed else open
        suffix = path.with_suffix("").suffix if compressed else path.suffix
        n = 0
        with opener(path, "rt", encoding="utf-8") as fh:  # type: ignore[operator]
            fields = _text_fields(fh, suffix)
            if check_privacy and suffix == ".svg":
                fields = ((s, False) for s in ElementTree.parse(fh).getroot().itertext())
            for field, is_title in fields:
                if check_privacy and PRIVATE_TEXT.search(field):
                    raise ValueError(f"possible private credential or local user path in {path.relative_to(bundle)}")
                if len(field) < 2 * window - 1:
                    continue
                words = _TOK.findall(field.lower())
                if is_title and " ".join(words) in titles:
                    continue
                n += sum(w in shingles for w in _windows(words, window))
        if n:
            hits[str(path.relative_to(bundle))] = n
    return {"status": "run", "window_words": window, "window_stride_words": 1,
            "abstract_shingles": len(shingles), "files_with_hits": hits}


PRIVATE_TEXT = re.compile(
    r"\b(?:gh[pousr]_[A-Za-z0-9]{25,}|github_pat_[A-Za-z0-9_]{25,}|"
    r"sk-(?:proj-)?[A-Za-z0-9_-]{25,}|AIza[A-Za-z0-9_-]{30,})\b|"
    r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----|(?<![\w./])/(?:home|Users)/[\w.-]+/|"
    r"^(?:session_id|access_token|api_key|authorization|raw_response|system_prompt)$",
)


def redact_replay_excerpts(value: Any) -> int:
    if isinstance(value, dict):
        count = sum(redact_replay_excerpts(child) for child in value.values())
        if excerpt := value.get("excerpt"):
            value["excerpt"] = None
            value["excerpt_sha256"] = hashlib.sha256(excerpt.encode("utf-8")).hexdigest()
            return count + 1
        return count
    if isinstance(value, list):
        return sum(redact_replay_excerpts(child) for child in value)
    return 0


def public_graph_v2(spec: dict, dest: Path, release_id: str, titles: set[str]) -> dict:
    source, base_source = map(Path, (spec["source"], spec["base_source"]))
    if sha256_file(source) != spec["sha256"] or sha256_file(base_source) != spec["base_sha256"]:
        raise ValueError(f"source graph SHA-256 mismatch for {release_id}")
    graph = json.loads(source.read_bytes())
    base = json.loads(base_source.read_bytes())
    if (graph["graph_version"] != spec["version"] or graph["base_graph_version"] != spec["base_version"]
            or graph["base_graph_file_sha256"] != spec["base_sha256"]
            or base["graph_version"] != spec["base_version"]
            or graph["base_layer_sha256"] != v4_layer_sha256(base)):
        raise ValueError(f"source graph lineage mismatch for {release_id}")
    del base
    if errors := validate_enriched(graph):
        raise ValueError(f"invalid source graph: {errors[:5]}")
    redacted: Counter[str] = Counter()
    other_hashes = {}
    for record in graph["evidence"]:
        excerpt = record.get("excerpt")
        if not excerpt:
            continue
        digest = hashlib.sha256(excerpt.encode("utf-8")).hexdigest()
        record["excerpt"] = None
        kind = record["kind"]
        if kind == "inferred_topic":
            record["excerpt_sha256"] = digest
        else:
            # The v1 public importer accepts inline hashes only for topic evidence.
            other_hashes[record["id"]] = digest
        redacted[kind] += 1
    base, _ = split_layers(graph)
    public_sha = v4_layer_sha256(base)
    graph["public_release"] = {
        "release_id": release_id, "derived_from_graph_sha256": spec["sha256"],
        "base_layer_sha256": public_sha, "evidence_excerpts_redacted": sum(redacted.values()),
        "other_excerpt_sha256_by_evidence_id": other_hashes,
    }
    nodes = Counter(record["label"] for record in graph["nodes"])
    edges = Counter(record["relation"] for record in graph["edges"])
    counts = {"nodes": sum(nodes.values()), "edges": sum(edges.values()), "papers": nodes["Paper"],
              "evidence": len(graph["evidence"]), "base_nodes": len(base["nodes"]),
              "base_edges": len(base["edges"]), "base_evidence": len(base["evidence"])}
    if counts != spec["counts"] or any(record.get("excerpt") for record in graph["evidence"]):
        raise ValueError(f"unexpected source counts or unredacted evidence for {release_id}")
    titles.update(" ".join(_TOK.findall(n["name"].lower())) for n in graph["nodes"] if n["label"] == "Paper")
    dest.parent.mkdir()
    with dest.open("xb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as gz:
        with TextIOWrapper(gz, encoding="utf-8") as fh:
            json.dump(graph, fh, ensure_ascii=False, separators=(",", ":"))
    return {
        **counts, "schema_version": graph["schema_version"], "nodes_by_label": dict(nodes),
        "edges_by_relation": dict(edges), "evidence_by_kind": dict(Counter(e["kind"] for e in graph["evidence"])),
        "source_base_layer_sha256": graph["base_layer_sha256"], "public_base_layer_sha256": public_sha,
        "redacted_excerpts_by_kind": dict(redacted), "sha256": sha256_file(dest),
    }


def verify_public_bundle(bundle: Path) -> dict:
    manifest = json.loads((bundle / "MANIFEST.json").read_bytes())
    files = {f["path"]: f for f in manifest["files"]}
    present = {p.relative_to(bundle).as_posix() for p in bundle.rglob("*") if p.is_file()}
    if set(files) | {"MANIFEST.json"} != present or len(files) != len(manifest["files"]):
        raise ValueError("bundle file inventory differs from manifest")
    for name, record in files.items():
        path = bundle / name
        if path.stat().st_size != record["bytes"] or sha256_file(path) != record["sha256"]:
            raise ValueError(f"bundle member checksum mismatch: {name}")
    info = manifest["graph"]
    graph, _, base_sha = read_public_graph(bundle / info["path"], bundle / "MANIFEST.json")
    if (len(graph["nodes"]) != info["nodes"] or len(graph["edges"]) != info["edges"]
            or len(graph["evidence"]) != info["evidence"]
            or sum(n["label"] == "Paper" for n in graph["nodes"]) != info["papers"]
            or any(record.get("excerpt") for record in graph["evidence"])):
        raise ValueError("public graph counts or redaction differ from manifest")
    errors = validate_enriched(graph, public_base_layer_sha256=base_sha, base_validator=lambda base: validate_graph(
        PublicGraphArtifact.model_validate(base),
    ))
    if errors:
        raise ValueError(f"graph failed public import validation: {errors[:5]}")
    return manifest


def verify_archive(path: Path, manifest_path: Path, release_id: str) -> dict:
    with TemporaryDirectory() as tmp, tarfile.open(path, "r:gz") as archive:
        names = set()
        for member in archive.getmembers():
            parts = Path(member.name).parts
            if (not parts or parts[0] != release_id or ".." in parts or member.name in names
                    or not (member.isfile() or member.isdir())):
                raise ValueError(f"unexpected archive member: {member.name}")
            names.add(member.name)
        archive.extractall(tmp, filter="data")
        bundle = Path(tmp) / release_id
        if (bundle / "MANIFEST.json").read_bytes() != manifest_path.read_bytes():
            raise ValueError("standalone and archived manifests differ")
        return verify_public_bundle(bundle)


def v2_readme(manifest: dict) -> str:
    graph = manifest["graph"]
    release = manifest["release_id"]
    return f"""# Research Trend Navigator dataset v2

{manifest['purpose']}

This bundle covers {graph['papers']:,} AAAI and IJCAI main-track papers from 2021–2025.
Graph `{manifest['graph_version']}` has {graph['nodes']:,} nodes,
{graph['edges']:,} relationships and {graph['evidence']:,} evidence records.
Its base is `{manifest['base_graph_version']}`.

See `MANIFEST.json` for hashes, lineage and per-file snapshot bindings,
`docs/` for schema and field definitions, and `LICENSES.md` and
`LICENSE-DATA.md` for attribution and reuse terms. Evaluation labels are AI-assessed.
The held-out QA scores measure agreement with graph references. Sampling intervals
describe sampling variation conditional on the reviewer labels. Exact reviewer
replay requires the original permitted inputs and private outputs.

## Import

Verify the archive with the release's `SHA256SUMS.txt` and extract it.
Use the repository at commit `{manifest['code_commit']}` (tag `data-v2`),
Python 3.12, uv and Neo4j Community 5.26.12. Set `NEO4J_PASSWORD` in
the local `.env` following the repository README. Use a fresh local database.

```bash
git checkout data-v2
uv sync --locked --group dev --extra analysis
docker compose up -d --wait neo4j-enriched
BUNDLE=/absolute/path/to/{release}
NEO4J_URI=bolt://127.0.0.1:7690 uv run --no-sync research-network enrich load-graph \\
  --graph "$BUNDLE/{graph['path']}" \\
  --public-manifest "$BUNDLE/MANIFEST.json" \\
  --report reports/runs/{release}-load.json
```

The loader verifies the compressed graph and public base-layer fingerprint.
The research candidate requires its own fresh database and graph-bound artifacts.
Live GraphRAG requires a compatible model endpoint. Vector retrieval and abstract
search require a locally prepared index and permission to use the source text.
The supplied index summaries describe the original run.
"""


def build_v2(out_dir: Path, config_path: Path) -> dict:
    config = json.loads(config_path.read_bytes())
    commit = git_head()
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("cannot identify the compatible code commit")
    out_dir.mkdir(parents=True)
    works = config["abstract_source"]
    if sha256_file(Path(works["source"])) != works["sha256"]:
        raise ValueError("release abstract scanner input changed")
    shingles, base_titles = abstract_scan_inputs(works_path=Path(works["source"]))
    if not shingles:
        raise ValueError("release abstract scanner has no input windows")
    published = []
    receipts = []
    for variant in config["bundles"]:
        release_id = variant["release_id"]
        bundle = out_dir / release_id
        bundle.mkdir()
        spec = variant["graph"]
        titles = base_titles.copy()
        graph = public_graph_v2(spec, bundle / spec["path"], release_id, titles)
        graph["path"] = spec["path"]
        records = [{"path": spec["path"], "source": spec["source"], "licence": LICENCE_CLASSES["graph"],
                    "binding": {"version": spec["version"], "source_sha256": spec["sha256"]}}]
        redacted_descriptions = redacted_replay = 0
        for group in config["common"] + variant["groups"]:
            for name, sha in group["files"].items():
                src = Path(group["source"]) / name
                rel = Path(group["destination"]) / name
                if rel.is_absolute() or ".." in rel.parts:
                    raise ValueError(f"invalid bundle path: {rel}")
                suffix = rel.with_suffix("").suffix if rel.suffix == ".gz" else rel.suffix
                if suffix not in {".json", ".jsonl", ".csv", ".svg", ".md", ".yaml", ""}:
                    raise ValueError(f"no redistribution scanner for {rel}")
                if group.get("from_git"):
                    data = subprocess.run(["git", "show", f"{commit}:{src}"], check=True, capture_output=True).stdout
                else:
                    if not src.is_file() or src.is_symlink():
                        raise ValueError(f"missing regular input file: {src}")
                    data = src.read_bytes()
                if hashlib.sha256(data).hexdigest() != sha:
                    raise ValueError(f"approved input SHA-256 mismatch: {src}")
                dest = bundle / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                with dest.open("xb") as fh:
                    fh.write(data)
                if rel == Path("graphrag/entity-descriptions.json"):
                    for record in json.loads(data)["descriptions"]:
                        if record["source_kind"] == "wikipedia" and (
                            record.get("license") != "CC BY-SA 4.0" or not all(record.get(k) for k in (
                                "wikipedia_url", "wikipedia_revision_id", "attribution",
                            ))
                        ):
                            raise ValueError("Wikipedia excerpt lacks reuse attribution")
                    redacted_descriptions = sanitize_entity_descriptions(dest, shingles)
                if rel == Path("graphrag/demo-cache-v4.json"):
                    replay = json.loads(data)
                    redacted_replay = redact_replay_excerpts(replay)
                    dest.write_text(json.dumps(replay, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                records.append({"path": rel.as_posix(), "source": src.as_posix(), "source_sha256": sha,
                                "licence": group["licence"], "binding": group["binding"]})
        manifest = {
            "release_id": release_id, "tag": config["tag"], "manifest_schema_version": 2,
            "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "code_commit": commit,
            "release_config_sha256": sha256_file(config_path),
            "purpose": variant["purpose"], "graph_version": spec["version"], "base_graph_version": spec["base_version"],
            "source_graph_sha256": spec["sha256"], "base_graph_source": spec["base_source"],
            "base_graph_source_sha256": spec["base_sha256"], "base_graph_lineage": spec["lineage"],
            "graph": graph, "ai_assessed_quality": True, "files": records,
            "redaction": {"entity_descriptions": redacted_descriptions, "replay_excerpts": redacted_replay,
                          "method": config["redaction"]},
            "evaluation_design": variant.get("evaluation_design"),
            "abstract_scan_source_sha256": works["sha256"], "excluded": config["excluded"],
            "import": {"command": "research-network enrich load-graph", "format": "gzip JSON",
                       "python": "3.12", "database_test_target": "Neo4j Community 5.26.12", "bolt_port": 7690},
        }
        (bundle / "README.md").write_text(v2_readme(manifest), encoding="utf-8")
        records.append({"path": "README.md", "licence": LICENCE_CLASSES["project"], "source": "generated"})
        for record in records:
            path = bundle / record["path"]
            record.update(bytes=path.stat().st_size, sha256=sha256_file(path))
        manifest_path = bundle / "MANIFEST.json"
        manifest["abstract_text_scan"] = {"method": "overlapping token windows in logical text fields"}
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        scan = abstract_scan(bundle, shingles, titles, check_privacy=True)
        if scan["files_with_hits"]:
            raise ValueError(f"abstract overlap in {release_id}: {scan['files_with_hits']}")
        manifest["abstract_text_scan"].update(scan, files_scanned=len(records) + 1)
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        standalone = out_dir / variant["manifest_asset"]
        shutil.copyfile(manifest_path, standalone)
        tar_path = out_dir / f"{release_id}.tar.gz"
        with tarfile.open(tar_path, "x:gz", compresslevel=6) as tar:
            tar.add(bundle, arcname=release_id)
        verify_archive(tar_path, standalone, release_id)
        assets = [{"name": file.name, "bytes": file.stat().st_size, "sha256": sha256_file(file)}
                  for file in (tar_path, standalone)]
        published.extend(assets)
        receipts.append({"release_id": release_id, "graph": graph, "assets": assets, "scan": scan})
    (out_dir / "SHA256SUMS.txt").write_text(
        "".join(f"{asset['sha256']}  {asset['name']}\n" for asset in published), encoding="utf-8",
    )
    receipt = {"tag": config["tag"], "code_commit": commit, "bundles": receipts}
    (out_dir / "release-receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return receipt


def readme(manifest: dict[str, Any]) -> str:
    files = "\n".join(
        f"| `{f['path']}` | {f['bytes']:,} | {f['description']} |" for f in manifest["files"]
    )
    excl = "\n".join(f"- **{what}**: {why}" for what, why in EXCLUSIONS)
    return f"""# {RELEASE_ID}

Data release of the **Research Trend Navigator** (course final exam, Social Media Network Analysis for
Business): an enriched knowledge graph of AAAI and IJCAI main-track papers, 2021–2025, with network
analysis, GraphRAG community reports and a multi-hop QA benchmark.

- Graph: `{GRAPH_VERSION}` (enriched v3), built on the frozen release graph `{BASE_GRAPH_VERSION}` (v4).
- Source graph SHA-256: `{GRAPH_SHA256}`. The bundled graph differs only in redacted evidence excerpts
  (`public_release` block inside the file).
- Built {manifest['built_at']} from code commit `{manifest['code_commit']}`.
- File checksums, redaction counts and the public base-layer fingerprint are in `MANIFEST.json`.

## Contents

| File | Bytes | Description |
| --- | --- | --- |
{files}

## Excluded and why

{excl}

## Quality statement

All quality figures in this bundle (entity and relation precision, linking accuracy, citation
validity, pairwise and supplementary precision) are **AI-assessed** by isolated LLM evaluators. They
are not human annotations or verified course accuracy, and Wilson and bootstrap intervals exclude
evaluator error. The QA factual scores measure agreement with the graph's edges, not truth. Generated
text (community reports, many entity descriptions) is labelled "AI-generated from graph data".

## Licences and attribution

See `LICENSES.md` and `LICENSE-DATA.md`. Project-authored derived data is licensed under **CC BY 4.0**
(<https://creativecommons.org/licenses/by/4.0/>). Code in the repository is licensed under the **MIT
License**. Wikipedia excerpts are CC BY-SA 4.0, and each record carries its page URL, revision ID
and attribution. OpenAlex, ROR and Wikidata facts are CC0 1.0.

## Loading

Download `{RELEASE_ID}.tar.gz` from the [data-v1 release](https://github.com/HSandz/scientific-network/releases/tag/data-v1)
and extract it. From a clone of the repository at tag `data-v1`, follow the README's Python, uv,
Docker and Neo4j password setup. Point `BUNDLE` to the extracted bundle with an absolute path.
Use a fresh local `neo4j-enriched` database on Bolt port 7690.

```bash
uv sync --locked --group dev
docker compose up -d --wait neo4j-enriched
BUNDLE=/absolute/path/to/{RELEASE_ID}
NEO4J_URI=bolt://127.0.0.1:7690 uv run research-network enrich load-graph \\
  --graph "$BUNDLE/{PUBLIC_GRAPH_PATH}" \\
  --public-manifest "$BUNDLE/MANIFEST.json" \\
  --report reports/runs/public-data-v1-load.json
```

The import verifies the compressed graph's SHA-256 and the redacted base-layer fingerprint.
Expected database totals are {manifest['graph']['nodes']:,} nodes and {manifest['graph']['edges']:,}
relationships. The bundle supports graph and benchmark reuse. Abstract-based search in the full
Navigator also needs a locally rebuilt text index.
"""


LICENSES_MD = """# Licences and attribution by source

| Source | What this bundle contains from it | Licence |
| --- | --- | --- |
| OpenAlex (works, authorships, institutions, references) | IDs, titles, years, authorship and affiliation links, citation edges, DOIs; **no abstract text** | CC0 1.0 (OpenAlex data). Abstract redistribution is not assumed, so abstracts are excluded. |
| ROR | organization identifiers | CC0 1.0 |
| Wikidata | QIDs, types, parents, countries, inception, short descriptions | CC0 1.0 |
| English Wikipedia | page titles, URLs, revision IDs; lead excerpts in `graphrag/entity-descriptions.json` (records with `license: "CC BY-SA 4.0"`) | CC BY-SA 4.0. Each excerpt carries `wikipedia_url`, `wikipedia_revision_id` and an attribution line; reuse must keep the attribution and share alike. |
| AAAI and IJCAI official proceedings pages | paper roster membership, official URLs and PDF URLs (links only; no PDFs) | Licence of the pages not stated; factual bibliographic metadata and links only. |
| AI-generated text (Qwen3.5-4B, Q4_K_M, local llama.cpp) | community reports; entity descriptions marked `generation_method` LLM | **CC BY 4.0** (project output, labelled `"AI-generated from graph data"` / `"AI-generated from mentions"`). The model weights are Apache-2.0. |
| Project-authored derived data | enrichment entities and relations, analysis outputs, benchmark questions and references, evaluation results | **CC BY 4.0** (<https://creativecommons.org/licenses/by/4.0/>; see `LICENSE-DATA.md`). Repository source code is separately **MIT** licensed (`LICENSE`). |
"""


def build(out_dir: Path) -> dict[str, Any]:
    bundle = out_dir / RELEASE_ID
    if bundle.exists():
        shutil.rmtree(bundle)
    bundle.mkdir(parents=True)
    graph_info = write_public_graph(bundle / PUBLIC_GRAPH_PATH)
    files: list[dict[str, Any]] = [{
        "path": PUBLIC_GRAPH_PATH,
        "source": str(GRAPH_PATH),
        "licence": LICENCE_CLASSES["graph"],
        "description": f"Enriched graph v3 (gzip JSON), evidence excerpts redacted ({graph_info['redacted_excerpts']:,})",
    }]
    for src, dst, lic, desc in INCLUDES:
        sp = Path(src)
        if not sp.exists():
            raise SystemExit(f"missing input {src}")
        targets = [(p, Path(dst) / p.relative_to(sp)) for p in sorted(sp.rglob("*")) if p.is_file()] if sp.is_dir() else [(sp, Path(dst))]
        for s, d in targets:
            (bundle / d).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(s, bundle / d)
            files.append({"path": str(d), "source": str(s), "licence": LICENCE_CLASSES[lic], "description": desc})
    shingles, titles = abstract_scan_inputs()
    redacted_desc = sanitize_entity_descriptions(bundle / "graphrag" / "entity-descriptions.json", shingles)
    graph_info["redacted_entity_descriptions"] = redacted_desc
    for f in files:
        p = bundle / f["path"]
        f["bytes"] = p.stat().st_size
        f["sha256"] = sha256_file(p)
    manifest: dict[str, Any] = {
        "release_id": RELEASE_ID,
        "built_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "code_commit": git_head(),
        "graph_version": GRAPH_VERSION,
        "base_graph_version": BASE_GRAPH_VERSION,
        "source_graph_sha256": GRAPH_SHA256,
        "graph": graph_info,
        "ai_assessed_quality": True,
        "files": files,
        "excluded": [{"what": w, "why": y} for w, y in EXCLUSIONS],
    }
    (bundle / "LICENSES.md").write_text(LICENSES_MD, encoding="utf-8")
    (bundle / "README.md").write_text(readme(manifest), encoding="utf-8")
    scan = abstract_scan(bundle, shingles, titles)
    manifest["abstract_text_scan"] = scan
    manifest["readme_sha256"] = sha256_file(bundle / "README.md")
    manifest["licenses_sha256"] = sha256_file(bundle / "LICENSES.md")
    (bundle / "MANIFEST.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if scan.get("files_with_hits"):
        raise SystemExit(f"abstract text found in bundle: {scan['files_with_hits']}")
    tar_path = out_dir / f"{RELEASE_ID}.tar.gz"
    with tarfile.open(tar_path, "w:gz", compresslevel=9) as tar:
        tar.add(bundle, arcname=RELEASE_ID)
    receipt = {
        "release_id": RELEASE_ID,
        "tarball": str(tar_path),
        "tarball_bytes": tar_path.stat().st_size,
        "tarball_sha256": sha256_file(tar_path),
        "manifest_sha256": sha256_file(bundle / "MANIFEST.json"),
        "files": len(files) + 3,
        "uncompressed_bytes": sum(p.stat().st_size for p in bundle.rglob("*") if p.is_file()),
        "graph": graph_info,
        "abstract_text_scan": {k: v for k, v in scan.items() if k != "files_with_hits"} | {"files_with_hits": len(scan.get("files_with_hits") or {})},
        "code_commit": manifest["code_commit"],
    }
    (out_dir / f"{RELEASE_ID}.receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return receipt


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out-dir", type=Path, required=True, help="Output directory (keep it under an ignored path).")
    ap.add_argument("--config", type=Path, help="Explicit release configuration. Omit for the historical v1 builder.")
    args = ap.parse_args()
    print(json.dumps(build_v2(args.out_dir, args.config) if args.config else build(args.out_dir), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
