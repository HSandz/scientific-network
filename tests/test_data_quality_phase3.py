"""Offline regressions for Phase 3 projection, evidence and migration."""
from collections import Counter
from hashlib import sha256

import pytest

from scientific_network.quality.phase3 import coverage_view, position_state, tally_position, verify
from scientific_network.quality.phase3_base import source_record, write_graph
from scientific_network.quality.phase3_enriched import check_text, retained_relation


def original_position():
    return {
        "provider_author_id": None, "v4_identity_status": "unresolved", "source_institution_data": True,
        "mapped_v4_organization_ids": ["organization:I1"], "paper_raw_orcid": None, "profile_orcid_observed": [],
        "institution_count": 1, "raw_affiliation_available": True, "duplicate_source_institution_assignment": False,
    }


def test_status_and_affiliation_counts_follow_final_position():
    original = original_position()
    recovery = {"proposed_provider_id": "A1", "institution_ids": ["I1", "I2"]}
    upstream = position_state(original, True, None, None, ())
    recovered = position_state(original, True, "researcher:openalex:A1", recovery, {"organization:I1", "organization:I2"})
    before = tally_position(original, upstream)
    after = tally_position(original, recovered)
    assert (before["unresolved_positions"], before["positions_with_institutions_without_triples"]) == (1, 1)
    assert (after["unresolved_positions"], after["positions_without_resolved_author"],
            after["positions_with_institutions_without_triples"]) == (0, 0, 0)
    assert after["positions_with_affiliation_triples"] == 1
    assert after["affiliation_triples"] == 2
    assert after["positions_with_recovered_provider_author_id"] == 1
    assert after["matched_positions_missing_original_provider_author_id"] == 1
    assert after["matched_positions_missing_provider_author_id"] == 0
    assert not after["positions_with_profile_orcid"]
    quarantined = position_state({**original, "provider_author_id": "A1"}, False, None, None, ())
    assert quarantined["provider_author_id"] is None and not quarantined["source_institution_data"]


def test_ambiguous_and_unresolved_are_exclusive():
    row = {**original_position(), "v4_identity_status": "ambiguous", "provider_author_id": "A1"}
    eligible = tally_position(row, position_state(row, True, None, None, ()))
    withheld = tally_position(row, position_state(row, False, None, None, ()))
    assert (eligible["ambiguous_positions"], eligible["unresolved_positions"]) == (1, 0)
    assert (withheld["ambiguous_positions"], withheld["unresolved_positions"]) == (0, 1)
    with pytest.raises(ValueError, match="inconsistent projected position"):
        position_state(row, True, None, None, {"organization:I1"})


def test_conservation_checks_totals_and_null_denominator():
    counts = Counter(tally_position(original_position(), position_state(original_position(), False, None, None, ())))
    counts.update({"official_papers": 1, "review_papers": 1})
    assert coverage_view(counts)["rates"]["authorship_coverage_among_matched"] == {
        "numerator": 0, "denominator": 0, "rate": None}
    counts["resolved_authorship_positions"] += 1
    with pytest.raises(ValueError, match="coverage conservation"):
        coverage_view(counts)


def text_evidence(text, surface, end):
    return {"source": "openalex_abstract_or_title", "text_sha256": sha256(text.encode()).hexdigest(),
            "surface": surface, "start": 0, "end": end}


def test_quarantine_preserves_exact_official_title_only():
    title = "Policy Gradient"
    proof = text_evidence(title, title, len(title))
    assert check_text(proof, title, title, False) == (True, "official_title")
    abstract_text = title + "\nWork text"
    proof = text_evidence(abstract_text, title, len(title))
    assert check_text(proof, abstract_text, title, False) == (False, "work_dependent_text")
    assert check_text(proof, abstract_text, title, True) == (True, "work_dependent_text")
    with pytest.raises(ValueError, match="text hash mismatch"):
        check_text(proof, title, title, False)


def test_existing_acronym_expansion_does_not_change_source_span():
    text = "CNN models use a Convolutional Neural Network (CNN)."
    proof = text_evidence(text, "Convolutional Neural Network", 3)
    assert check_text(proof, text, text, True) == (True, "official_title")
    with pytest.raises(ValueError, match="surface differs"):
        check_text({**proof, "surface": "Not in the same document"}, text, text, True)


def test_extracted_relation_recomputes_remaining_distinct_support():
    edge = {"relation": "EVALUATED_ON", "source_id": "method:1", "target_id": "dataset:1",
            "evidence_ids": ["first", "second"], "properties": {
                "support_count": 2, "support_paper_ids": ["a", "b"], "same_sentence_papers": 1,
                "support_rule": "two_or_more_papers"}}
    records = {"first": {"id": "first", "paper_id": "a", "same_sentence": True},
               "second": {"id": "second", "paper_id": "b", "same_sentence": False}}
    eligible = {"a": {"method:1", "dataset:1"}, "b": {"method:1"}}
    result = retained_relation(edge, edge["evidence_ids"], records, eligible)
    assert result["properties"] == {"support_count": 1, "support_paper_ids": ["a"], "same_sentence_papers": 1,
                                    "support_rule": "single_paper_same_sentence"}
    assert result["evidence_ids"] == ["first"]
    assert retained_relation(edge, ["second"], records, eligible) is None


def test_related_to_drops_when_cooccurrence_falls_below_three():
    edge = {"relation": "RELATED_TO", "source_id": "method:1", "target_id": "task:1",
            "evidence_ids": ["wikipedia"], "properties": {"support_count": 4, "support_paper_ids": list("abcd")}}
    eligible = {p: {"method:1", "task:1"} for p in "abc"}
    assert retained_relation(edge, ["wikipedia"], {}, eligible)["properties"] == {
        "support_count": 3, "support_paper_ids": list("abc")}
    del eligible["a"]
    assert retained_relation(edge, ["wikipedia"], {}, eligible) is None


def test_affiliation_sources_keep_distinct_roles_and_immutable_locators(tmp_path):
    path = tmp_path / "snapshot"
    path.write_text("cached bytes")
    digest = sha256(path.read_bytes()).hexdigest()
    pins = {str(path): digest}
    source = {"path": str(path), "sha256": digest, "url": "https://example.org/",
              "retrieved_at": "2026-12-10T00:00:00Z", "locator": "position[1]"}
    publisher = source_record(source, "publisher_affiliation", pins)
    institution = source_record(source, "institution_identity", pins)
    assert publisher.id != institution.id
    assert publisher.source_locator == f"{path}#position[1]"
    assert publisher.raw_sha256 == institution.raw_sha256 == digest
    verify(pins)
    path.write_text("different cached bytes")
    with pytest.raises(ValueError, match="pinned input differs"):
        verify(pins)


def test_canonical_graph_serialization_refuses_overwrite(tmp_path):
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    write_graph(a, {"nodes": [], "evidence": []})
    write_graph(b, {"evidence": [], "nodes": []})
    assert a.read_bytes() == b.read_bytes()
    with pytest.raises(FileExistsError):
        write_graph(a, {"different": True})


def test_materialized_offline_candidate_acceptance():
    """Check the full local corpus outputs when the four offline stages have run."""
    from pathlib import Path

    from scientific_network.quality.phase1 import json_lines
    from scientific_network.quality.phase3 import CORRECTIVE, load

    data = Path("data/processed")
    quality = data / "data-quality-phase3-v1"
    base = data / "release-graph-v5-candidate-phase3-v1"
    enriched = data / "enriched-graph-phase3-v1-candidate"
    if not all((p / "input-manifest.json").is_file() for p in (quality, base, enriched)):
        pytest.skip("Phase 3 local offline candidate artifacts have not been generated")
    manifest = load(CORRECTIVE / "candidate-change-manifest.json")
    assert not manifest["proposed_entity_mappings"]
    reviewed = {x["paper_id"] for x in manifest["eligibility"] if not x["eligible"]}
    decisions = [r for _, r in json_lines(base / "quarantine-decisions.jsonl")]
    assert len(reviewed) == 19
    assert reviewed == {r["record_id"] for r in decisions if r["record_type"] == "Paper"}
    assert reviewed == {r["paper_id"] for r in decisions if r["record_type"] == "PUBLISHED_IN"}
    citations = [r for r in decisions if r["record_type"] == "CITES"]
    assert len(citations) == 27
    for row in citations:
        assert {row["source_id"], row["target_id"]} & reviewed
        assert set(row["supporting_referenced_work_ids"]) <= set(row["target_work_ids"])
        assert row["target_primary"].rsplit("/", 1)[-1] in row["target_work_ids"]
        assert row["action"] == "withhold"
    topics = [r for r in decisions if r["record_type"] == "HAS_TOPIC"]
    assert Counter((r["source_type"], r["action"]) for r in topics) == {("title", "retain"): 11, ("abstract", "withhold"): 2}
    assert all(e["candidate_locator"] for r in topics if r["source_type"] == "title" for e in r["evidence"])
    census = load(quality / "quality-summary.json")
    corrected = census["corpus"]["corrected"]["counts"]
    assert corrected["official_author_positions"] == 65507
    assert corrected["unresolved_positions"] == 5894
    assert corrected["ambiguous_positions"] == 8726
    assert corrected["positions_without_resolved_author"] == 14620
    assert corrected["positions_with_institutions_without_triples"] == 14988
    assert corrected["positions_with_recovered_provider_author_id"] == 473
    assert corrected["positions_with_affiliation_triples"] == 48275
    base_summary = load(base / "summary.json")
    assert base_summary["counts"]["edges_by_relation"]["AUTHORED"] == 50887
    assert base_summary["diff"]["nodes"]["added"] == {"Researcher": 217}
    assert base_summary["diff"]["nodes"]["changed"]["Organization"] == 5
    assert base_summary["diff"]["affiliation_observations"] == {
        "added": {"affiliation_observations": 44}, "removed": {"affiliation_observations": 37},
        "changed": {}, "unchanged": {"affiliation_observations": 56236}}
    assert Counter(r["new_value"] for r in manifest["proposed_organization_patches"]) == {"nonprofit": 4, "government": 1}
    assert not base_summary["validation"]
    enrichment_summary = load(enriched / "summary.json")
    assert enrichment_summary["base_graph_file_sha256"] == base_summary["graph_sha256"]
    assert enrichment_summary["exact_base_layer_equivalence"]
    assert not enrichment_summary["validation"]
    affected = [r for _, r in json_lines(enriched / "quarantine-decisions.jsonl") if r["record_type"] == "extracted_evidence"]
    assert {r["paper_id"]: r["action"] for r in affected} == {
        "paper:aaai:2021:16665": "withhold", "paper:aaai:2021:17091": "retain",
        "paper:aaai:2023:26269": "withhold", "paper:ijcai:2021:390": "retain",
    }
