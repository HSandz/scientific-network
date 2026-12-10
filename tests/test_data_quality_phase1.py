from pathlib import Path

import pytest

from scientific_network.quality.phase1 import (
    position_counts, position_record, rates, record_input, validate_official_position, write_report,
)
from scientific_network.quality.provenance import execution_receipt


def test_official_positions_reject_duplicates_and_misalignment():
    names = ["Name One", "Name Two"]
    key = ("paper", 1)
    validate_official_position(names, 1, "Name One", key, set())
    for position, name, seen in [(1, "Name One", {key}), (2, "Name One", set()),
                                  (0, "Name One", set()), (True, "Name One", set())]:
        with pytest.raises(ValueError, match="invalid or duplicate"):
            validate_official_position(names, position, name, key, seen)


def test_phase1_quarantine_preserves_denominator_and_removes_v4_support():
    row = {"paper_id": "paper:1", "authors": ["Jane Doe", "John Roe"], "venue_id": "venue:ijcai",
           "year": 2024, "_doi": "10.0000/test"}
    author = {"author": {"id": "https://openalex.org/A1"}, "raw_author_name": "Jane Doe",
              "institutions": [{"id": "https://openalex.org/I1"}]}
    source = {"request_id": "r", "raw_sha256": "a" * 64, "locator": "$"}
    original = {"id": "https://openalex.org/W1", "doi": row["_doi"], "source": source,
                "authorships": [author, {"author": {"id": None}, "raw_author_name": "John Roe"}]}
    researcher = "researcher:openalex:A1"
    mapped, triples = {"I1": "organization:I1"}, {("paper:1", researcher): {"organization:I1"}}
    excluded = position_record(row, 1, original, False, researcher, mapped, triples, {})
    missing = position_record(row, 2, original, True, None, mapped, {}, {})
    before = position_counts(excluded, "baseline") + position_counts(missing, "baseline")
    after = position_counts(excluded, "candidate") + position_counts(missing, "candidate")
    assert before["resolved_authorship_positions"] == before["positions_with_affiliation_triples"] == 1
    assert after["official_author_positions"] == 2
    assert after["matched_author_positions"] == after["matched_positions_missing_provider_author_id"] == 1
    assert after["positions_missing_provider_author_id"] == 2
    assert missing["candidate_identity_reason"] == "missing_provider_author_id"
    assert excluded["candidate_identity_reason"] == "paper_not_matched"
    assert after["resolved_authorship_positions"] == after["positions_with_affiliation_triples"] == 0
    assert rates(before)["authorship_coverage"]["denominator"] == 2
    assert rates(after)["authorship_coverage_among_matched"]["denominator"] == 1


def test_phase1_report_is_deterministic_and_displays_both_denominators(tmp_path):
    from collections import Counter

    counts = Counter(official_papers=2, matched_papers=1, official_author_positions=5, matched_author_positions=3,
                     resolved_authorship_positions=2, positions_with_affiliation_triples=1)
    scenario = {key: {"counts": counts, "rates": rates(counts)} for key in ("baseline", "candidate")}
    summary = {"corpus": scenario, "venue_year": {"AAAI 2024": scenario},
               "review_reasons": {"baseline": {}, "candidate": {}}}
    first, second = tmp_path / "a", tmp_path / "b"
    first.mkdir()
    second.mkdir()
    write_report(first, summary)
    write_report(second, summary)
    report = (first / "data-quality-report.md").read_text()
    assert (second / "data-quality-report.md").read_text() == report
    assert "2/5 (40.0000%)" in report and "2/3 (66.6667%)" in report


def test_hash_mismatch_fails_and_receipt_tracks_transitive_modules(tmp_path):
    source = tmp_path / "source"
    source.write_bytes(b"frozen")
    with pytest.raises(ValueError, match="frozen hash mismatch"):
        record_input({}, source, "source", "a" * 64)
    receipt = execution_receipt("scientific_network.quality.phase1", configs=[Path("configs/release-v1.yaml")])
    assert "src/scientific_network/collect/storage.py" in receipt["source_modules_sha256"]
    assert "src/scientific_network/resolve/release_taxonomy.py" in receipt["source_modules_sha256"]
    assert len(receipt["dependency_lock_sha256"]) == 64
    assert receipt["configs_sha256"] and receipt["python"]["version"] and receipt["execution_environment"]
