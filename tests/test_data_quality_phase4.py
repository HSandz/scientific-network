"""Deterministic fixtures for candidate release guards."""
from copy import deepcopy
import json

import pytest

from scientific_network.quality.phase4_binding import BINDING, package
from scientific_network.quality.phase4_sources import extracted_provenance, hash_text, project_paper
from scientific_network.quality.phase4_rag import annotate_chunks, checked_corpus
from scientific_network.quality.provenance import sha256_file


def emit(path, value):
    path.write_text(json.dumps(value) + "\n")


def test_quarantine_rejects_reintroduced_abstract_even_with_updated_text_hash(tmp_path):
    pid = "paper:aaai:2021:1"
    title = "Official title"
    paper = {"id": pid, "label": "Paper", "name": title,
             "properties": {"year": 2021, "official_url": "https://example.org/paper"}}
    work = {"paper_id": pid, "doi": "fixture", "year": 2021, "track": "main", "venue_id": "venue:aaai",
            "roster": {"title": title, "official_url": paper["properties"]["official_url"],
                       "source_url": "https://example.org/roster", "source_locator": "row1", "source_sha256": "a" * 64},
            "openalex": {"id": "https://openalex.org/W1", "title": title, "abstract": "Rejected abstract."},
            "match": {"status": "review"}}
    old = {"text": f"{title}\nRejected abstract."}
    text, accepted, provenance, variant = project_paper(work, old, {"eligible": False, "official_doi": "fixture"}, paper)
    assert text["text"] == title and accepted["openalex"] is None and variant is None
    record = {"id": "evidence:extracted:1", "paper_id": pid, "source": "official_roster_title",
              "source_url": "https://example.org/roster", "source_locator": "row1", "source_raw_sha256": "a" * 64,
              "text_sha256": hash_text(title), "start": 0, "end": 8, "surface": "Official"}
    assert extracted_provenance(record, text, None, provenance)["snapshot"] == "texts.jsonl"
    emit(tmp_path / "accepted-works.jsonl", accepted)
    emit(tmp_path / "texts.jsonl", text)
    emit(tmp_path / "text-provenance.jsonl", provenance)
    assert checked_corpus(tmp_path, {"nodes": [paper]}, {pid}) == {pid: text}

    text["text"] = old["text"]
    provenance["candidate_text_sha256"] = hash_text(old["text"])
    emit(tmp_path / "texts.jsonl", text)
    emit(tmp_path / "text-provenance.jsonl", provenance)
    with pytest.raises(ValueError, match="nonofficial text"):
        checked_corpus(tmp_path, {"nodes": [paper]}, {pid})


def test_provider_title_snapshot_preserves_offsets():
    pid = "paper:aaai:2021:2"
    source = {"raw_sha256": "b" * 64, "request_id": "1", "locator": "results[0]"}
    work = {"paper_id": pid, "doi": "fixture", "year": 2021, "track": "main", "venue_id": "venue:aaai",
            "roster": {"title": "Official", "official_url": "https://example.org/paper",
                       "source_url": "https://example.org/roster", "source_locator": "row2", "source_sha256": "a" * 64},
            "openalex": {"id": "https://openalex.org/W2", "title": "Provider Variant", "abstract": "Shared text",
                         "source": source}, "match": {"status": "matched"}}
    decision = {"eligible": True, "official_doi": "fixture", "openalex_work_id": work["openalex"]["id"],
                "phase1_openalex_source": {"sha256": source["raw_sha256"], "request_id": "1", "locator": "results[0]"}}
    paper = {"name": "Official", "properties": {"official_url": work["roster"]["official_url"], "openalex_id": "W2"}}
    text, _, _, variant = project_paper(work, {"text": "Provider Variant\nShared text"}, decision, paper)
    assert text["text"] == "Official\nShared text"
    assert variant["shared_abstract"] == {"extraction_start": 17, "canonical_start": 9, "length": 11}
    assert variant["provider_title_maps_to_canonical"] is False


@pytest.mark.parametrize("member", ["smallworld/smallworld.json", "vectors.sqlite", "ledger.sqlite"])
def test_candidate_package_rejects_missing_hash_or_version(tmp_path, member):
    file = tmp_path / member
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("synthetic artifact")
    manifest = {**BINDING, "format": "fixture", "status": "complete",
                "output_sha256": {member: sha256_file(file)}}
    emit(tmp_path / "manifest.json", manifest)
    assert package(tmp_path, "fixture", {"complete"}, {member}) == manifest
    file.write_text("stale artifact")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        package(tmp_path, "fixture", {"complete"}, {member})
    manifest["graph_version"] = "enriched-cb371912e308"
    manifest["output_sha256"][member] = sha256_file(file)
    emit(tmp_path / "manifest.json", manifest)
    with pytest.raises(ValueError, match="graph_version"):
        package(tmp_path, "fixture", {"complete"}, {member})


def test_chunk_requires_exact_candidate_text_and_graph_support():
    pid = "paper:aaai:2021:3"
    entity = "method:fixture"
    sentence = "The candidate includes a supported method."
    texts = {pid: {"text": sentence}}
    graph = {"edges": [{"relation": "USES_METHOD", "source_id": pid, "target_id": entity}]}
    chunk = {"id": f"{pid}#s0", "paper_id": pid, "text": sentence, "entity_ids": [entity]}
    annotated = deepcopy(chunk)
    annotate_chunks([annotated], texts, graph)
    assert annotated["spans"] == [[0, len(sentence)]]
    for changed in ({**chunk, "text": "Historical abstract."}, {**chunk, "entity_ids": ["dataset:Q3979425"]}):
        with pytest.raises(ValueError, match="unbound chunk"):
            annotate_chunks([changed], texts, graph)
