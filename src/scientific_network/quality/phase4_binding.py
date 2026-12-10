"""Immutable graph pins and local package verification for Phase 4."""
import json
from pathlib import Path

from scientific_network.quality.provenance import sha256_file

BASE_GRAPH = Path("data/processed/release-graph-v5-candidate-phase3-v1/graph.json")
GRAPH = Path("data/processed/enriched-graph-phase3-v1-candidate/graph.json")
BASE_VERSION = "release-phase3-candidate-558997c42d8162bd9d87c503"
GRAPH_VERSION = "enriched-eb4276f1526b"
BASE_SHA = "6b7f402b6b9e70d170d71237e40b1860468966556436fba0fb5c9e825bcadd6b"
GRAPH_SHA = "43d87f4b40afcc84e138807306e5cddd2607bdcd7e87a5b0f552fe084beef648"

BINDING = {"base_graph_version": BASE_VERSION, "base_graph_sha256": BASE_SHA,
           "graph_version": GRAPH_VERSION, "graph_sha256": GRAPH_SHA}


def check_binding(value, name):
    for key, expected in BINDING.items():
        observed = value.get(key)
        if observed != expected:
            raise ValueError(f"{name} {key}: expected {expected}, observed {observed}")


def verified_path(root, name, digest):
    relative = Path(name)
    if relative.is_absolute() or ".." in relative.parts or not relative.parts:
        raise ValueError(f"invalid manifest member: {name}")
    path = root / relative
    if path.resolve() != root.resolve() / relative or not path.is_file() or sha256_file(path) != digest:
        raise ValueError(f"missing or SHA-256 mismatch for {name}")
    return path


def package(root, format_name, statuses, required):
    path = root / "manifest.json"
    if not path.is_file() or path.is_symlink():
        raise ValueError(f"required {format_name} manifest is unavailable")
    manifest = json.loads(path.read_bytes())
    check_binding(manifest, format_name)
    if manifest["format"] != format_name or manifest["status"] not in statuses:
        raise ValueError(f"ineligible {format_name} format or status")
    files = manifest["output_sha256"]
    if not set(required) <= files.keys():
        raise ValueError(f"{format_name} manifest lacks required members: {sorted(set(required) - files.keys())}")
    for name, digest in files.items():
        verified_path(root, name, digest)
    return manifest
