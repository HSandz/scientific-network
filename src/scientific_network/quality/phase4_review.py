"""Audit literal spans against the pinned Phase 4 extraction snapshots."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
import shlex

from scientific_network.collect.storage import write_json, write_jsonl
from scientific_network.enrich.textutil import acronym_map, expand
from scientific_network.quality.phase1 import index_records, require
from scientific_network.quality.phase3_enriched import spans
from scientific_network.quality.phase4_binding import BINDING, GRAPH, GRAPH_SHA, GRAPH_VERSION, check_binding, verified_path
from scientific_network.quality.phase4_bundle import read
from scientific_network.quality.provenance import execution_receipt, sha256_file

MODULE = "scientific_network.quality.phase4_review"
BUNDLE = Path("data/processed/phase4-candidate-bundle-v2/manifest.json")
BUNDLE_SHA = "1d7b268bf51f4d1f6bea03cc11585ce403a4a059b3dd2ef6ef8e0d028538f6e2"
SNAPSHOTS = ("texts.jsonl", "extraction-title-variants.jsonl")
PROVENANCE = "extraction-evidence-provenance.jsonl"
LEDGER = "literal-surface-ledger.jsonl"


def literal_row(row, evidence, snapshots, graph_version):
    identifier = row["evidence_id"]
    record = evidence.get(identifier)
    require(record is not None, f"missing extracted graph evidence ID: {identifier}")
    paper_id = row["paper_id"]
    require(record["paper_id"] == paper_id and record["source"] == row["source_type"],
            f"graph provenance differs: {identifier}")
    snapshot = row["snapshot"]
    require(snapshot in snapshots and paper_id in snapshots[snapshot], f"missing extraction snapshot: {identifier}")
    text = snapshots[snapshot][paper_id]
    require(sha256(text.encode("utf-8")).hexdigest() == row["text_sha256"] == record["text_sha256"],
            f"source text hash mismatch: {identifier}")
    offsets = row["spans"]
    require(offsets and all(len(span) == 2 and all(type(offset) is int for offset in span)
                            and 0 <= span[0] < span[1] <= len(text) for span in offsets),
            f"out-of-range extraction span: {identifier}")
    require(offsets == spans(record), f"graph spans differ: {identifier}")
    raw_parts = [text[start:end] for start, end in offsets]
    canonical = record.get("surface")
    require("surface" not in record or isinstance(canonical, str), f"invalid graph surface: {identifier}")
    require(canonical is None or len(raw_parts) == 1, f"string surface with multiple spans: {identifier}")
    return {**row, "raw_surface_parts": raw_parts, "canonical_surface": canonical,
            "exact_match": None if canonical is None else raw_parts[0] == canonical, "graph_version": graph_version}


def audit(output):
    processed = Path("data/processed").resolve()
    require(processed in output.resolve().parents, "use a new ignored data/processed directory")
    bundle = read(verified_path(Path.cwd(), BUNDLE, BUNDLE_SHA))
    source = bundle["packages"]["source"]
    source_path = verified_path(Path.cwd(), source["manifest"], source["sha256"])
    manifest = read(source_path)
    check_binding(manifest, "Phase 4 source manifest")
    members = {name: manifest["output_sha256"][name] for name in (*SNAPSHOTS, PROVENANCE)}
    paths = {name: verified_path(source_path.parent, name, digest) for name, digest in members.items()}
    graph = read(verified_path(Path.cwd(), GRAPH, GRAPH_SHA))
    require(graph["graph_version"] == GRAPH_VERSION, "unexpected extraction graph version")
    extracted = [row for row in graph["evidence"] if row["kind"] == "extracted"]
    del graph
    evidence = {row["id"]: row for row in extracted}
    provenance = index_records(paths[PROVENANCE], "evidence_id")
    require(len(evidence) == len(extracted) == 15467 == len(provenance), "extracted evidence census differs")
    snapshots = {name: {pid: row["text"] for pid, (_, row) in index_records(paths[name], "id").items()}
                 for name in SNAPSHOTS}
    rows = []
    counts = Counter()
    by_source, by_snapshot = defaultdict(Counter), defaultdict(Counter)
    for _, row in provenance.values():
        result = literal_row(row, evidence, snapshots, GRAPH_VERSION)
        match = result["exact_match"]
        outcome = {True: "exact_match", False: "surface_difference", None: "no_graph_surface"}[match]
        counts[outcome] += 1
        by_source[row["source_type"]][outcome] += 1
        by_snapshot[row["snapshot"]][outcome] += 1
        if match is False:
            text = snapshots[row["snapshot"]][row["paper_id"]]
            if expand(result["raw_surface_parts"][0], acronym_map(text)) == result["canonical_surface"]:
                counts["differences_matching_acronym_expansion"] += 1
        rows.append(result)
    output.mkdir(parents=True, exist_ok=False, mode=0o700)
    write_jsonl(output / LEDGER, rows)
    summary = {"row_count": len(rows), "missing_evidence_ids": 0, "source_text_hash_failures": 0,
               "span_bounds_failures": 0, **counts, "by_source_type": dict(by_source), "by_snapshot": dict(by_snapshot)}
    write_json(output / "manifest.json", {
        "format": "data-quality-phase4-review-v1", "status": "candidate-local-restricted", **BINDING,
        "inputs": {str(BUNDLE): BUNDLE_SHA, str(source_path.relative_to(Path.cwd())): source["sha256"],
                   str(GRAPH): GRAPH_SHA, **{str(paths[name].relative_to(Path.cwd())): digest
                                            for name, digest in members.items()}},
        "execution": execution_receipt(MODULE, configs=(Path("pyproject.toml"),)),
        "output_sha256": {LEDGER: sha256_file(output / LEDGER)}, **summary,
        "reproduce": "UV_OFFLINE=1 uv run --locked python -m " + MODULE + " --output " + shlex.quote(str(output)),
    })
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    print(audit(parser.parse_args().output))
