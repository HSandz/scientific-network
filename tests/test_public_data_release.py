import gzip
from hashlib import sha256
import json
from pathlib import Path
import runpy

import pytest
from pydantic import ValidationError

from scientific_network.contracts import GraphArtifact
from scientific_network.enrich.graph5 import build_enriched_graph, split_layers, v4_layer_sha256, validate_enriched
from scientific_network.enrich.public_graph import PublicGraphArtifact, read_public_graph


def test_redaction_finds_unaligned_abstract_window(tmp_path, monkeypatch):
    builder = runpy.run_path(str(Path(__file__).resolve().parents[1] / "ops/release/build-data-release.py"))
    works = tmp_path / "works.jsonl"
    quote = "one two three four five six seven eight nine ten"
    works.write_text(json.dumps({"openalex": {"abstract": f"intro {quote} end"}}) + "\n", encoding="utf-8")
    scan_inputs = builder["abstract_scan_inputs"]
    monkeypatch.setitem(scan_inputs.__globals__, "WORKS_JSONL", works)
    descriptions = tmp_path / "entity-descriptions.json"
    descriptions.write_text(json.dumps({"descriptions": [{"description": quote}]}), encoding="utf-8")
    shingles, _ = scan_inputs()
    assert builder["sanitize_entity_descriptions"](descriptions, shingles) == 1
    redacted, = json.loads(descriptions.read_text(encoding="utf-8"))["descriptions"]
    assert redacted["description"] is None
    assert redacted["description_sha256"] == sha256(quote.encode()).hexdigest()


def test_title_exemption_only_applies_to_bibliographic_fields(tmp_path):
    builder = runpy.run_path(str(Path(__file__).resolve().parents[1] / "ops/release/build-data-release.py"))
    title = "one two three four five six seven eight nine ten"
    graph = tmp_path / "graph.json"
    graph.write_text(json.dumps({"name": title, "label": "Paper"}), encoding="utf-8")
    descriptions = tmp_path / "descriptions.json"
    descriptions.write_text(json.dumps({"description": title}), encoding="utf-8")
    result = builder["abstract_scan"](tmp_path, {title}, {title})
    assert result["files_with_hits"] == {"descriptions.json": 1}


def test_public_graph_checks_manifest_and_validates_redacted_evidence(tmp_path):
    evidence = {
        "id": "evidence:topic", "kind": "inferred_topic", "source_url": "https://example.org/paper",
        "retrieved_at": "2026-11-01T00:00:00Z", "raw_sha256": "0" * 64, "source_locator": "sentence 1",
        "excerpt": "Example evidence text.",
    }
    source = {"graph_version": "release-example", "nodes": [], "edges": [], "evidence": [evidence],
              "affiliation_observations": []}
    graph = build_enriched_graph(source, {"nodes": [], "edges": [], "evidence": []},
                                 base_file_sha256="1" * 64, enrichment_version="test")
    assert validate_enriched(graph) == []
    evidence["excerpt_sha256"] = sha256(evidence["excerpt"].encode()).hexdigest()
    evidence["excerpt"] = None
    base, _ = split_layers(graph)
    public_sha256 = v4_layer_sha256(base)
    graph["public_release"] = {"release_id": "example", "base_layer_sha256": public_sha256,
                               "derived_from_graph_sha256": "2" * 64}
    assert validate_enriched(graph) == ["v4 layer differs from the base layer recorded at build time"]
    with pytest.raises(ValidationError):
        GraphArtifact.model_validate(base)
    assert PublicGraphArtifact.model_validate(base).evidence[0].excerpt is None

    path = tmp_path / "public.json.gz"
    data = gzip.compress(json.dumps(graph).encode())
    path.write_bytes(data)
    asset_path = f"graph/{path.name}"
    manifest_path = tmp_path / "MANIFEST.json"
    manifest = {
        "release_id": "example", "source_graph_sha256": "2" * 64,
        "graph_version": graph["graph_version"], "base_graph_version": graph["base_graph_version"],
        "graph": {"path": asset_path, "source_base_layer_sha256": graph["base_layer_sha256"],
                  "public_base_layer_sha256": public_sha256},
        "files": [{"path": asset_path, "sha256": sha256(data).hexdigest(), "bytes": len(data)}],
    }
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    loaded, file_hash, expected_base = read_public_graph(path, manifest_path)
    assert loaded == graph and file_hash == manifest["files"][0]["sha256"]
    assert validate_enriched(loaded, public_base_layer_sha256=expected_base) == []
    loaded["evidence"][0]["source_locator"] = "changed locator"
    assert validate_enriched(loaded, public_base_layer_sha256=expected_base) == [
        "redacted base layer differs from the public fingerprint",
    ]

    path.write_bytes(data + b"changed")
    with pytest.raises(ValueError, match="SHA-256"):
        read_public_graph(path, manifest_path)


def test_v2_replay_redaction_and_privacy_gate(tmp_path):
    builder = runpy.run_path(str(Path(__file__).resolve().parents[1] / "ops/release/build-data-release.py"))
    excerpt = "A short restricted excerpt"
    row = {"excerpt": excerpt, "title": "An allowed title"}
    replay = {"demos": [{"steps": [{"rows": [row]}]}]}
    assert builder["redact_replay_excerpts"](replay) == 1
    assert row == {"excerpt": None, "title": "An allowed title",
                   "excerpt_sha256": sha256(excerpt.encode()).hexdigest()}

    fixture = tmp_path / "demo.json"
    fixture.write_text(json.dumps(replay))
    assert builder["abstract_scan"](tmp_path, set(), set(), check_privacy=True)["files_with_hits"] == {}
    row["session_id"] = "fake"
    fixture.write_text(json.dumps(replay))
    with pytest.raises(ValueError, match="private credential"):
        builder["abstract_scan"](tmp_path, set(), set(), check_privacy=True)
