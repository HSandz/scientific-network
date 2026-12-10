"""Regression checks for preparation review v2. No evaluator calls."""
import json

import pytest

from scientific_network.evaluation.phase5_metrics import (
    score_claim_task, score_multilabel_topics, score_author_identity_positions,
    validate_verdict_records, _stratified_srs_ratio_ci,
)
from scientific_network.evaluation.phase5_packets import _assert_blind_reference_packet, _BLIND_KEYS


def verdict(uid, value, refs):
    return {"unit_id": uid, "verdict": value, "evidence_refs": refs, "reason_code": "fixture",
            "justification": "synthetic only", "reviewer_metadata": {
                "reviewer_id": "fixture", "model_family": "fixture", "model_id": "fixture",
                "model_version": "1.0", "provider": "local", "run_id": "fixture",
                "session_id": "sess-fixture", "prompt_sha256": "a" * 64,
                "config_sha256": "b" * 64, "sample_manifest_sha256": "c" * 64,
                "evidence_manifest_sha256": "d" * 64, "timestamp": "2026-12-10T00:00:00+00:00"}}


def test_blind_packet_rejects_topic_stratum_and_weights():
    packet = dict.fromkeys(_BLIND_KEYS)
    packet["text_scope"] = "official_title_only"
    _assert_blind_reference_packet(packet)
    for k, value in (("stratum", "AAAI_2021__topic_1"), ("design_weight", 17), ("has_topic", True)):
        with pytest.raises(ValueError, match="unexpected or missing fields"):
            _assert_blind_reference_packet({**packet, k: value})
    with pytest.raises(ValueError, match="contains labels"):
        _assert_blind_reference_packet({**packet, "gold_topics": []})


def test_decided_requires_supplied_evidence_even_if_packet_empty():
    packets = [{"unit_id": "u", "evidence": []}]
    assert not validate_verdict_records(packets, [verdict("u", "CORRECT", [])])["is_complete"]
    assert validate_verdict_records(packets, [verdict("u", "UNVERIFIABLE", [])])["is_complete"]
    with pytest.raises(ValueError, match="Duplicate packet"):
        validate_verdict_records(packets * 2, [])


def test_unknown_sector_excluded_from_known_estimand():
    pkts = [{"unit_id": "a", "task": "organization_sector", "claim": {"stated_sector": "academia"},
             "stratum": "known_sector", "design_weight": 5,
             "evidence": [{"evidence_id": "e", "has_accessible_content": True, "task_evidence_usable": True, "excerpt": "official legal doc", "source_locator": "https://example.org/about", "eligible_for_factual_correctness": True}]},
            {"unit_id": "b", "task": "organization_sector", "claim": {"stated_sector": "unknown"},
             "stratum": "unknown_sector", "design_weight": 100, "evidence": []}]
    labels = [verdict("a", "CORRECT", ["e"]), verdict("b", "UNVERIFIABLE", [])]
    r = score_claim_task("organization_sector", pkts, labels)
    assert r["verified_correct_fraction"] == 1 and r["unverifiable_rate"] == 0
    assert r["counts"]["unknown_sector_abstentions"] == 1
    assert r["n_scorable_planned"] == 1
    assert r["correctness_bounds_planned"] == [1, 1]


def test_stratified_ratio_census_and_singleton():
    rows = [{"stratum": "census", "stratum_population_n": 2, "stratum_sample_n": 2,
             "design_weight": 1, "y": y} for y in (0, 1)]
    assert _stratified_srs_ratio_ci(rows, lambda r: r["y"], lambda r: 1) == [0.5, 0.5]
    assert _stratified_srs_ratio_ci(rows + [{"stratum": "s", "stratum_population_n": 3,
          "stratum_sample_n": 1, "design_weight": 3, "y": 1}], lambda r: r["y"], lambda r: 1) is None


def test_unmeasured_identity_and_invalid_taxonomy():
    p = [{"unit_id": "u", "evidence": []}]
    s = score_author_identity_positions(p, [verdict("u", "UNVERIFIABLE", [])],
                                       independent_cluster_reference={})
    assert s["global_identity_recall"] == "not_measured"
    with pytest.raises(ValueError, match="Unknown topic"):
        score_multilabel_topics({"p": set()}, {"p": {"unknown"}}, ["leaf"])
