import json
from unittest.mock import Mock, call

import pytest

from scientific_network.quality import phase4_staging
from scientific_network.quality.phase4_review import SNAPSHOTS, literal_row
from scientific_network.quality.phase4_sources import hash_text
from scientific_network.quality.provenance import sha256_file


@pytest.fixture
def extraction():
    text = "é CNN and DRL"
    row = {"evidence_id": "e1", "paper_id": "p1", "source_type": "openalex_abstract_or_title",
           "snapshot": SNAPSHOTS[0], "spans": [[2, 5]], "text_sha256": hash_text(text)}
    evidence = {"e1": {"paper_id": "p1", "source": row["source_type"], "start": 2, "end": 5,
                       "text_sha256": row["text_sha256"], "surface": "CNN"}}
    snapshots = {SNAPSHOTS[0]: {"p1": text}, SNAPSHOTS[1]: {"p1": "Provider title\né CNN and DRL"}}
    return row, evidence, snapshots


@pytest.mark.parametrize(("surface", "exact"), [("CNN", True), ("Convolutional Neural Network", False)])
def test_literal_surface(extraction, surface, exact):
    row, evidence, snapshots = extraction
    evidence["e1"]["surface"] = surface
    result = literal_row(row, evidence, snapshots, "test-graph")
    assert result == {**row, "graph_version": "test-graph", "raw_surface_parts": ["CNN"],
                      "canonical_surface": surface, "exact_match": exact}


def test_multiple_spans_keep_head_tail_order_and_have_no_graph_surface(extraction):
    row, evidence, snapshots = extraction
    row["spans"] = [[10, 13], [2, 5]]
    evidence["e1"].pop("surface")
    evidence["e1"].update(head_span=[10, 13], tail_span=[2, 5])
    result = literal_row(row, evidence, snapshots, "test-graph")
    assert result["raw_surface_parts"] == ["DRL", "CNN"]
    assert result["canonical_surface"] is None and result["exact_match"] is None


def test_provider_title_snapshot_uses_provider_offsets(extraction):
    row, evidence, snapshots = extraction
    row.update(snapshot=SNAPSHOTS[1], spans=[[0, 8]], text_sha256=hash_text(snapshots[SNAPSHOTS[1]]["p1"]))
    evidence["e1"].update(start=0, end=8, text_sha256=row["text_sha256"], surface="Provider")
    result = literal_row(row, evidence, snapshots, "test-graph")
    assert result["raw_surface_parts"] == ["Provider"] and result["exact_match"] is True


def test_wrong_source_text_hash_fails(extraction):
    row, evidence, snapshots = extraction
    row["text_sha256"] = evidence["e1"]["text_sha256"] = hash_text("wrong snapshot")
    with pytest.raises(ValueError, match="source text hash mismatch"):
        literal_row(row, evidence, snapshots, "test-graph")


@pytest.mark.parametrize("span", [[-1, 5], [2, 14], [5, 2], [2, 2], [2.0, 5]])
def test_out_of_range_span_fails(extraction, span):
    row, evidence, snapshots = extraction
    row["spans"] = [span]
    evidence["e1"]["start"], evidence["e1"]["end"] = span
    with pytest.raises(ValueError, match="out-of-range extraction span"):
        literal_row(row, evidence, snapshots, "test-graph")


def test_missing_evidence_id_fails(extraction):
    row, _, snapshots = extraction
    with pytest.raises(ValueError, match="missing extracted graph evidence ID"):
        literal_row(row, {}, snapshots, "test-graph")


def test_staging_stop_uses_timeout_and_only_the_verified_container(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    run = tmp_path / "reports/runs/test"
    run.mkdir(parents=True)
    monkeypatch.setattr("sys.argv", ["phase4_staging", "stop", "--run", str(run), "--bundle", "unused.json"])
    identity = Mock(side_effect=[{"container_id": "verified-container", "state": "running"}, {"state": "exited"}])
    docker = Mock()
    compose = Mock()
    monkeypatch.setattr(phase4_staging, "checked_identity", identity)
    monkeypatch.setattr(phase4_staging, "docker", docker)
    monkeypatch.setattr(phase4_staging, "compose", compose)
    phase4_staging.main()
    assert identity.call_args_list == [call(run), call(run)]
    docker.assert_called_once_with("container", "stop", "--timeout", "60", "verified-container")
    compose.assert_not_called()
    assert capsys.readouterr().out == "exited\n"


def test_review_bundle_keeps_original_database_binding(tmp_path, monkeypatch):
    original, review, staging = (tmp_path / name for name in ("original.json", "review.json", "staging.py"))
    original.write_text(json.dumps({"code_sha256": {str(staging): "old-pin"}, "index_version": "original-index"}))
    staging.write_text("# hardened staging module\n")
    monkeypatch.setattr(phase4_staging, "ORIGINAL_BUNDLE", original)
    monkeypatch.setattr(phase4_staging, "STAGING_MODULE", str(staging))
    candidate = {"code_sha256": {str(staging): sha256_file(staging)}, "index_version": "original-index"}
    review.write_text(json.dumps(candidate))
    phase4_staging.check_import_bundle(review, sha256_file(original))
    candidate["index_version"] = "different-index"
    review.write_text(json.dumps(candidate))
    with pytest.raises(ValueError, match="differs beyond the staging module pin"):
        phase4_staging.check_import_bundle(review, sha256_file(original))
