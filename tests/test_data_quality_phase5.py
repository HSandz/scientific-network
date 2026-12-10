"""Unit and integration tests for Phase 5.1 data quality evaluation framework (PREPARATION ONLY)."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
import yaml

from scientific_network.evaluation.phase5_cli import main as phase5_cli_main
from scientific_network.evaluation.phase5_metrics import (
    compute_reviewer_agreement,
    score_author_identity_positions,
    score_claim_task,
    score_entity_mentions,
    score_multilabel_topics,
    score_paired_comparison,
    validate_verdict_records,
)
from scientific_network.evaluation.phase5_packets import _assert_no_forbidden_keys
from scientific_network.evaluation.phase5_protocol import (
    ExecutionAuthorizationError,
    ProtocolValidationError,
    load_protocol,
    require_execution_authorization,
)
from scientific_network.evaluation.phase5_sampling import (
    draw_canonical_samples,
    extract_sampling_frames,
    largest_remainder_allocation,
)


def _syn_meta() -> dict[str, str]:
    return {
        "reviewer_id": "rev-a",
        "model_family": "synthetic_family",
        "model_id": "syn-model-1",
        "provider": "local",
        "run_id": "syn-run-1",
        "timestamp": "2026-12-10T00:00:00+00:00",
    }


def test_rejects_targeted_risk_sampling(tmp_path: Path) -> None:
    cfg = {
        "protocol_version": "phase5-eval-v1",
        "evaluation_status": "NOT_STARTED",
        "execution_authorized": False,
        "targeted_risk_sampling": True,
        "targeted_risk_sample": "none",
    }
    p = tmp_path / "bad.yaml"
    p.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    with pytest.raises(ProtocolValidationError, match="targeted_risk_sampling"):
        load_protocol(p, verify_hashes=False)

    cfg2 = {
        "protocol_version": "phase5-eval-v1",
        "evaluation_status": "NOT_STARTED",
        "execution_authorized": False,
        "targeted_risk_sampling": False,
        "targeted_risk_sample": "none",
        "sampling": {"oversample_risk": 20},
    }
    p2 = tmp_path / "bad2.yaml"
    p2.write_text(yaml.safe_dump(cfg2), encoding="utf-8")
    with pytest.raises(ProtocolValidationError, match="Targeted risk sampling is prohibited"):
        load_protocol(p2, verify_hashes=False)


def test_hard_execution_gate_blocks_live_review(tmp_path: Path) -> None:
    cfg = {
        "protocol_version": "phase5-eval-v1",
        "evaluation_status": "NOT_STARTED",
        "execution_authorized": False,
        "targeted_risk_sampling": False,
        "targeted_risk_sample": "none",
    }
    p = tmp_path / "cfg.yaml"
    p.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    with pytest.raises(ExecutionAuthorizationError):
        require_execution_authorization(cfg, None)

    rc = phase5_cli_main(["--repo-root", str(tmp_path), "run-review", "--config", "cfg.yaml"])
    assert rc == 3


def test_hash_mismatch_fails_closed(tmp_path: Path) -> None:
    target = tmp_path / "dummy.json"
    target.write_text("{}", encoding="utf-8")
    cand = {
        k: "dummy.json"
        for k in (
            "base_graph_path",
            "enriched_graph_path",
            "source_manifest_path",
            "ledger_sqlite_path",
            "quarantine_path",
            "literal_surface_manifest_path",
            "bundle_manifest_path",
            "position_ledger_path",
            "corrective_change_manifest_path",
            "taxonomy_config_path",
        )
    }
    for k in (
        "base_graph_sha256",
        "enriched_graph_sha256",
        "source_manifest_sha256",
        "ledger_sqlite_sha256",
        "quarantine_sha256",
        "literal_surface_manifest_sha256",
        "bundle_manifest_sha256",
        "position_ledger_sha256",
        "corrective_change_manifest_sha256",
        "taxonomy_config_sha256",
    ):
        cand[k] = "0" * 64
    cfg = {
        "evaluation_status": "NOT_STARTED",
        "execution_authorized": False,
        "targeted_risk_sampling": False,
        "targeted_risk_sample": "none",
        "candidate": cand,
    }
    p = tmp_path / "cfg.yaml"
    p.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    with pytest.raises(ProtocolValidationError, match="SHA-256 mismatch"):
        load_protocol(p, repo_root=tmp_path, verify_hashes=True)


def test_forbidden_fields_and_quarantine_guard() -> None:
    with pytest.raises(ValueError, match="confidence"):
        _assert_no_forbidden_keys({"unit_id": "x", "claim": {"confidence": 0.9}})
    with pytest.raises(ValueError, match="predicted_topics"):
        _assert_no_forbidden_keys({"paper_id": "p1", "predicted_topics": ["topic:a"]})
    _assert_no_forbidden_keys({"unit_id": "x", "claim": {"relation": "CITES"}, "verdict": None}, allow_keys={"verdict"})


def test_synthetic_sampling_determinism_weights_and_pilot_disjointness() -> None:
    # Build tiny synthetic enriched graph with 2 venue/years and small populations
    nodes = [
        {"id": "venue:aaai", "label": "Venue", "name": "AAAI"},
        {"id": "venue:ijcai", "label": "Venue", "name": "IJCAI"},
    ]
    edges = []
    for i in range(10):
        pid = f"paper:aaai:2024:{i}"
        nodes.append({"id": pid, "label": "Paper", "name": f"P{i}", "properties": {"year": 2024}})
        edges.append({"edge_id": f"pub:{i}", "relation": "PUBLISHED_IN", "source_id": pid, "target_id": "venue:aaai"})
        if i % 2 == 0:
            edges.append({"edge_id": f"ht:{i}", "relation": "HAS_TOPIC", "source_id": pid, "target_id": "topic:a"})
    for i in range(10, 20):
        pid = f"paper:ijcai:2025:{i}"
        nodes.append({"id": pid, "label": "Paper", "name": f"P{i}", "properties": {"year": 2025}})
        edges.append({"edge_id": f"pub:{i}", "relation": "PUBLISHED_IN", "source_id": pid, "target_id": "venue:ijcai"})
    for i in range(5):
        nodes.append({"id": f"org:{i}", "label": "Organization", "name": f"O{i}", "properties": {"sector": "unknown" if i < 2 else "academia"}})
        nodes.append({"id": f"m:{i}", "label": "Method", "name": f"M{i}", "properties": {"linked": True}})
        edges.append({"edge_id": f"ev:{i}", "relation": "EVALUATED_ON", "source_id": f"m:{i}", "target_id": "d:0", "properties": {"support_paper_ids": [f"paper:aaai:2024:{i}"]}})
    nodes.append({"id": "d:0", "label": "Dataset", "name": "D0", "properties": {"linked": True}})
    syn_graph = {"nodes": nodes, "edges": edges, "affiliation_observations": []}

    frames = extract_sampling_frames(syn_graph, set())
    protocol = {
        "sampling": {
            "rng_algorithm": "sha256_hash_rank_v1",
            "seed": 123,
            "pilot_seed": 456,
            "claim_tasks": {
                "organization_sector": {
                    "target_n": 3,
                    "pilot_n": 1,
                    "unit": "org",
                    "estimand": "sector",
                    "stratification": "sector_known_unknown",
                    "allocations": {"known_sector": 2, "unknown_sector": 1},
                },
                "evaluated_on": {
                    "target_n": 5,
                    "pilot_n": 0,
                    "unit": "edge",
                    "estimand": "eval",
                    "stratification": "census",
                },
            },
            "paper_reference": {
                "target_n": 8,
                "pilot_n": 2,
                "unit": "paper",
                "estimand": "ref",
                "stratification": "venue_year_x_has_topic",
                "min_per_venue_year": 2,
                "min_no_topic_per_venue_year": 1,
            },
        }
    }
    s1 = draw_canonical_samples(protocol, frames)
    s2 = draw_canonical_samples(protocol, frames)
    assert s1 == s2
    assert s1["claim_tasks"]["evaluated_on"]["is_census"] is True
    assert s1["claim_tasks"]["evaluated_on"]["actual_n"] == 5

    # Weight sum equals stratum population
    for st_name, st in s1["paper_reference"]["strata"].items():
        if st["sample_n"] > 0:
            assert pytest.approx(st["sample_n"] * st["design_weight"]) == st["population_n"]

    # Pilot/main disjointness
    main_orgs = {r["unit_id"] for r in s1["claim_tasks"]["organization_sector"]["items"]}
    pilot_orgs = {r["unit_id"] for r in s1["pilot"]["claim_tasks"]["organization_sector"]["items"]}
    assert main_orgs.isdisjoint(pilot_orgs)
    main_papers = {r["unit_id"] for r in s1["paper_reference"]["items"]}
    pilot_papers = {r["unit_id"] for r in s1["pilot"]["paper_reference"]["items"]}
    assert main_papers.isdisjoint(pilot_papers)


def test_largest_remainder_allocation() -> None:
    alloc = largest_remainder_allocation({"A": 100, "B": 50, "C": 10}, target_n=16, min_per_stratum=1)
    assert sum(alloc.values()) == 16
    assert all(v >= 1 for v in alloc.values())


def test_verdict_validation_blocks_fabricated_evidence_and_incomplete() -> None:
    pkts = [
        {"unit_id": "u1", "stratum": "all", "design_weight": 1.0, "evidence": [{"evidence_id": "ev1", "has_accessible_content": True}]},
        {"unit_id": "u2", "stratum": "all", "design_weight": 1.0, "evidence": [{"evidence_id": "ev2", "has_accessible_content": True}]},
    ]
    bad_verdicts = [
        {
            "unit_id": "u1",
            "verdict": "CORRECT",
            "evidence_refs": ["ev_FAKE"],
            "reason_code": "ok",
            "justification": "bad ref",
            "reviewer_metadata": _syn_meta(),
        }
    ]
    val = validate_verdict_records(pkts, bad_verdicts, require_complete=True)
    assert val["is_complete"] is False
    assert val["missing_n"] == 1
    assert val["invalid_n"] == 1

    scored = score_claim_task("part_of", pkts, bad_verdicts)
    assert scored["status"] == "incomplete"
    assert scored["publishable"] is False
    assert scored["decided_precision"] is None


def test_metric_engine_conservation_ci_kappa_and_edge_cases() -> None:
    # 1. Hand-computable SRS + Wilson CI
    pkts = [{"unit_id": f"u{i}", "stratum": "all", "design_weight": 10.0, "evidence": [{"evidence_id": f"e{i}", "has_accessible_content": True}]} for i in range(4)]
    verdicts = [
        {"unit_id": "u0", "verdict": "CORRECT", "evidence_refs": ["e0"], "reason_code": "ok", "justification": "ok", "reviewer_metadata": _syn_meta()},
        {"unit_id": "u1", "verdict": "CORRECT", "evidence_refs": ["e1"], "reason_code": "ok", "justification": "ok", "reviewer_metadata": _syn_meta()},
        {"unit_id": "u2", "verdict": "INCORRECT", "evidence_refs": ["e2"], "reason_code": "no", "justification": "no", "reviewer_metadata": _syn_meta()},
        {"unit_id": "u3", "verdict": "UNVERIFIABLE", "evidence_refs": [], "reason_code": "unk", "justification": "unk", "reviewer_metadata": _syn_meta()},
    ]
    res = score_claim_task("part_of", pkts, verdicts, is_census=False, population_n=40)
    assert res["ci_method"] == "wilson_95_srs"
    assert res["decided_precision"] == pytest.approx(2 / 3)
    assert res["verified_correct_fraction"] == pytest.approx(0.5)
    assert res["unverifiable_rate"] == pytest.approx(0.25)
    assert res["correctness_bounds_evaluated"] == [0.5, 0.75]

    # 2. Census zero variance
    res_census = score_claim_task("related_to", pkts, verdicts, is_census=True, population_n=4)
    assert res_census["ci_method"] == "census_zero_sampling_variance"
    assert res_census["decided_precision_ci_95"] == [pytest.approx(2 / 3), pytest.approx(2 / 3)]

    # 3. Unequal weights -> stratified cluster bootstrap deterministic
    pkts_w = [
        {"unit_id": "u0", "stratum": "s1", "design_weight": 1.0, "paper_context": {"paper_id": "p1"}, "evidence": [{"evidence_id": "e0", "has_accessible_content": True}]},
        {"unit_id": "u1", "stratum": "s1", "design_weight": 1.0, "paper_context": {"paper_id": "p1"}, "evidence": [{"evidence_id": "e1", "has_accessible_content": True}]},
        {"unit_id": "u2", "stratum": "s2", "design_weight": 5.0, "paper_context": {"paper_id": "p2"}, "evidence": [{"evidence_id": "e2", "has_accessible_content": True}]},
        {"unit_id": "u3", "stratum": "s2", "design_weight": 5.0, "paper_context": {"paper_id": "p3"}, "evidence": [{"evidence_id": "e3", "has_accessible_content": True}]},
    ]
    r_w1 = score_claim_task("uses_method", pkts_w, verdicts, bootstrap_seed=77, bootstrap_replicates=200)
    r_w2 = score_claim_task("uses_method", pkts_w, verdicts, bootstrap_seed=77, bootstrap_replicates=200)
    assert r_w1["ci_method"] == "stratified_cluster_bootstrap_95_diagnostic_only"
    assert r_w1["decided_precision_ci_95"] == r_w2["decided_precision_ci_95"]
    # Weighted decided precision: (1*1 + 1*1 + 5*0) / (1 + 1 + 5) = 2/7
    assert r_w1["decided_precision"] == pytest.approx(2 / 7)

    # 4. All unverifiable -> zero denominator for decided_precision
    all_unv = [
        {"unit_id": f"u{i}", "verdict": "UNVERIFIABLE", "evidence_refs": [], "reason_code": "unk", "justification": "unk", "reviewer_metadata": _syn_meta()}
        for i in range(4)
    ]
    r_unv = score_claim_task("part_of", pkts, all_unv)
    assert r_unv["decided_precision"] is None
    assert r_unv["verified_correct_fraction"] == 0.0

    # 5. Degenerate & non-degenerate 3-label kappa
    ag_deg = compute_reviewer_agreement(all_unv, all_unv)
    assert ag_deg["kappa_status"] == "degenerate_zero_variance"
    assert ag_deg["human_validation"]["status"] == "not_performed"

    verdicts_b = [
        {"unit_id": "u0", "verdict": "CORRECT"},
        {"unit_id": "u1", "verdict": "INCORRECT"},
        {"unit_id": "u2", "verdict": "INCORRECT"},
        {"unit_id": "u3", "verdict": "UNVERIFIABLE"},
    ]
    ag = compute_reviewer_agreement(verdicts, verdicts_b)
    assert ag["kappa_status"] == "defined"
    assert ag["raw_agreement"] == pytest.approx(0.75)

    # 6. Author identity not_measured cluster recall
    auth_res = score_author_identity_positions(pkts, verdicts)
    assert auth_res["global_identity_recall"] == "not_measured"
    assert auth_res["cluster_merge_split_error"] == "not_measured"

    # 7. Paired comparison
    paired = score_paired_comparison(verdicts_b, verdicts, bootstrap_seed=99, bootstrap_replicates=100)
    assert paired["common_n"] == 3
    assert paired["candidate_only_correct"] == 1


def test_entity_mentions_and_multilabel_topics_synthetic() -> None:
    gold_ent = {
        "p1": [{"type": "Method", "span": "Graph Neural Network"}, {"type": "Dataset", "span": "Cora"}],
        "p2": [],
    }
    pred_ent = {
        "p1": [{"type": "Method", "span": "graph neural  network"}, {"type": "Task", "span": "Link Prediction"}],
        "p2": [],
    }
    admitted = {"p1": [{"type": "Method", "span": "Graph Neural Network"}], "p2": []}
    res = score_entity_mentions(gold_ent, pred_ent, mode="normalized", graph_admitted_by_paper=admitted)
    assert res["per_type"]["Method"]["precision"] == 1.0
    assert res["per_type"]["Method"]["recall"] == 1.0
    assert res["graph_admission_separation"]["paper_level_graph_admission_coverage"] == pytest.approx(0.5)

    taxonomy = [f"topic:{i}" for i in range(20)]
    gold_top = {"p1": {"topic:0", "topic:1"}, "p2": set(), "p3": None}
    pred_top = {"p1": {"topic:0", "topic:2"}, "p2": set(), "p3": {"topic:0"}}
    top_res = score_multilabel_topics(gold_top, pred_top, taxonomy)
    assert top_res["reviewed_papers"] == 2
    assert top_res["unreviewable_papers"] == 1
    assert top_res["empty_gold_papers"] == 1
    assert top_res["micro"]["tp"] == 1
    assert top_res["micro"]["fp"] == 1
    assert top_res["micro"]["fn"] == 1


def test_score_synthetic_cli(tmp_path: Path) -> None:
    demo = Path("reports/data-quality-phase5-v1/synthetic-fixture-demo.json")
    out = tmp_path / "out.json"
    rc = phase5_cli_main(["score-synthetic", "--legacy-compat", "--fixture", str(demo), "--output", str(out)])
    assert rc == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["is_synthetic"] is True
    assert data["decided_precision"] == pytest.approx(2 / 3)


def test_real_phase5_preparation_artifacts_if_present() -> None:
    report_dir = Path("reports/data-quality-phase5-v1")
    local_dir = Path("data/processed/data-quality-phase5-v1")
    if not (report_dir / "scorecard.json").is_file():
        pytest.skip("Phase 5.1 preparation artifacts not yet generated")

    scorecard = json.loads((report_dir / "scorecard.json").read_text(encoding="utf-8"))
    assert scorecard["evaluation_status"] == "NOT_STARTED"
    assert scorecard["real_review_labels"] == 0
    assert scorecard["real_semantic_metrics"] == "not_measured"
    assert scorecard["targeted_risk_sample"] == "none"
    assert scorecard["pilot_status"] == "NOT_RUN"
    assert scorecard["reconciliation_passed"] is True

    sample_manifest = json.loads((report_dir / "sample-manifest.json").read_text(encoding="utf-8"))
    assert sample_manifest["main_claim_total"] == 527
    assert sample_manifest["main_paper_total"] == 100
    assert sample_manifest["pilot"]["pilot_total"] == 30
    assert sample_manifest["overlap_and_exposure"]["all_pilot_main_units_disjoint"] is True

    if not local_dir.is_dir():
        return  # tracked aggregate checks run on clean clone; private outputs are local-only
    assert (local_dir.stat().st_mode & 0o777) == 0o700
    blind_path = local_dir / "packets" / "paper_reference" / "blind_reference_packets.jsonl"
    assert (blind_path.stat().st_mode & 0o777) == 0o600
    blind_rows = [json.loads(line) for line in blind_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(blind_rows) == 100
    for row in blind_rows:
        _assert_no_forbidden_keys(row)
        if row["is_quarantined"]:
            assert row["text_scope"] == "official_title_only"
            assert row["abstract"] is None


# ---------------------------------------------------------------------------
# Phase 5.2 tests (evidence contracts, occurrence & weighted metrics, validators)
# ---------------------------------------------------------------------------

def _syn_v3_meta(
    reviewer_id: str = "rev-a",
    model_family: str = "fam-a",
    run_id: str = "run-a",
    session_id: str = "sess-a",
) -> dict[str, str]:
    return {
        "reviewer_id": reviewer_id,
        "model_family": model_family,
        "model_id": f"{model_family}-model",
        "model_version": "1.0",
        "provider": "local",
        "run_id": run_id,
        "session_id": session_id,
        "prompt_sha256": "a" * 64,
        "config_sha256": "b" * 64,
        "sample_manifest_sha256": "c" * 64,
        "evidence_manifest_sha256": "d" * 64,
        "timestamp": "2026-12-10T00:00:00+00:00",
    }


def test_locator_only_evidence_rejected_for_decided_verdict() -> None:
    pkts = [
        {
            "unit_id": "u1",
            "stratum": "all",
            "design_weight": 1.0,
            "evidence": [{"evidence_id": "ev_loc", "has_accessible_content": False}],
        },
        {
            "unit_id": "u2",
            "stratum": "all",
            "design_weight": 1.0,
            "evidence": [{"evidence_id": "ev_ok", "has_accessible_content": True}],
        },
    ]
    verdicts = [
        {
            "unit_id": "u1",
            "verdict": "CORRECT",
            "evidence_refs": ["ev_loc"],
            "reason_code": "ok",
            "justification": "locator only",
            "reviewer_metadata": _syn_v3_meta(),
        },
        {
            "unit_id": "u2",
            "verdict": "CORRECT",
            "evidence_refs": ["ev_ok"],
            "reason_code": "ok",
            "justification": "accessible",
            "reviewer_metadata": _syn_v3_meta(),
        },
    ]
    val = validate_verdict_records(pkts, verdicts, require_complete=True)
    assert val["is_complete"] is False
    assert val["invalid_ids"] == ["u1"]
    assert any(e["error"] == "locator_only_or_unavailable_evidence_refs" for e in val["errors"])


def test_claim_scorer_singleton_noncensus_and_one_stratum_fpc() -> None:
    # Singleton noncensus stratum -> CI withheld, never invented
    pkts_sing = [
        {"unit_id": "u0", "stratum": "s1", "stratum_population_n": 10, "stratum_sample_n": 1, "design_weight": 10.0, "evidence": [{"evidence_id": "e0", "has_accessible_content": True}]},
        {"unit_id": "u1", "stratum": "s2", "stratum_population_n": 10, "stratum_sample_n": 2, "design_weight": 5.0, "evidence": [{"evidence_id": "e1", "has_accessible_content": True}]},
        {"unit_id": "u2", "stratum": "s2", "stratum_population_n": 10, "stratum_sample_n": 2, "design_weight": 5.0, "evidence": [{"evidence_id": "e2", "has_accessible_content": True}]},
    ]
    verdicts = [
        {"unit_id": "u0", "verdict": "CORRECT", "evidence_refs": ["e0"], "reason_code": "ok", "justification": "ok", "reviewer_metadata": _syn_meta()},
        {"unit_id": "u1", "verdict": "INCORRECT", "evidence_refs": ["e1"], "reason_code": "no", "justification": "no", "reviewer_metadata": _syn_meta()},
        {"unit_id": "u2", "verdict": "CORRECT", "evidence_refs": ["e2"], "reason_code": "ok", "justification": "ok", "reviewer_metadata": _syn_meta()},
    ]
    res_sing = score_claim_task("cites", pkts_sing, verdicts, strict=False)
    assert res_sing["decided_precision_ci_95"] is None
    assert res_sing["ci_withheld_reason"] == "singleton_noncensus_stratum"
    assert res_sing["singleton_noncensus_strata"] == ["s1"]

    # 1-stratum SRSWOR with design metadata -> uses stratified_srswor_ratio_linearization_95 (FPC)
    pkts_1s = [
        {"unit_id": f"u{i}", "stratum": "all", "stratum_population_n": 6, "stratum_sample_n": 3, "design_weight": 2.0, "evidence": [{"evidence_id": f"e{i}", "has_accessible_content": True}]}
        for i in range(3)
    ]
    res_1s = score_claim_task("part_of", pkts_1s, verdicts)
    assert res_1s["ci_method"] == "stratified_srswor_ratio_linearization_95"
    assert res_1s["decided_precision_ci_95"] is not None

    # Unknown sector abstention
    pkts_sec = [
        {"unit_id": "o1", "task": "organization_sector", "stratum": "known_sector", "stratum_population_n": 10, "stratum_sample_n": 2, "design_weight": 5.0, "claim": {"stated_sector": "academia"}, "evidence": [{"evidence_id": "e1", "has_accessible_content": True, "eligible_for_factual_correctness": True}]},
        {"unit_id": "o2", "task": "organization_sector", "stratum": "known_sector", "stratum_population_n": 10, "stratum_sample_n": 2, "design_weight": 5.0, "claim": {"stated_sector": "industry"}, "evidence": [{"evidence_id": "e2", "has_accessible_content": True, "eligible_for_factual_correctness": True}]},
        {"unit_id": "o3", "task": "organization_sector", "stratum": "unknown_sector", "stratum_population_n": 5, "stratum_sample_n": 1, "design_weight": 5.0, "claim": {"stated_sector": "unknown"}, "evidence": []},
    ]
    v_sec = [
        {"unit_id": "o1", "verdict": "CORRECT", "evidence_refs": ["e1"], "reason_code": "ok", "justification": "ok", "reviewer_metadata": _syn_meta()},
        {"unit_id": "o2", "verdict": "INCORRECT", "evidence_refs": ["e2"], "reason_code": "no", "justification": "no", "reviewer_metadata": _syn_meta()},
        {"unit_id": "o3", "verdict": "UNVERIFIABLE", "evidence_refs": [], "reason_code": "unk", "justification": "abstention", "reviewer_metadata": _syn_meta()},
    ]
    res_sec = score_claim_task("organization_sector", pkts_sec, v_sec)
    assert res_sec["counts"]["unknown_sector_abstentions"] == 1
    assert res_sec["decided_precision"] == pytest.approx(0.5)
    assert res_sec["metric_scope"] == "known_sector_only"


def test_occurrence_entity_scoring_and_validation() -> None:
    from scientific_network.evaluation.phase5_metrics import score_occurrence_entity_mentions

    texts = {"p1": "We use BERT and BERT for NER."}
    # Repeated 'BERT' at [7:11] and [16:20] are distinct occurrences
    gold = {
        "p1": [
            {"type": "Method", "start": 7, "end": 11, "text": "BERT"},
            {"type": "Method", "start": 16, "end": 20, "text": "BERT"},
            {"type": "Task", "start": 25, "end": 28, "text": "NER"},
        ]
    }
    pred = {
        "p1": [
            {"type": "Method", "start": 7, "end": 11, "text": "BERT"},
            {"type": "Task", "start": 25, "end": 28, "text": "NER"},
        ]
    }
    res = score_occurrence_entity_mentions(gold, pred, texts)
    assert res["exact_occurrence"]["per_type"]["Method"] == {"tp": 1, "fp": 0, "fn": 1, "precision": 1.0, "recall": 0.5, "f1": pytest.approx(2 / 3)}
    assert res["exact_occurrence"]["micro"]["tp"] == 2
    assert res["exact_occurrence"]["micro"]["fn"] == 1

    # Duplicate occurrence rejected
    with pytest.raises(ValueError, match="duplicate occurrence"):
        score_occurrence_entity_mentions({"p1": [gold["p1"][0], gold["p1"][0]]}, pred, texts)

    # Substring mismatch rejected
    with pytest.raises(ValueError, match="substring mismatch"):
        score_occurrence_entity_mentions({"p1": [{"type": "Method", "start": 7, "end": 11, "text": "GPT4"}]}, pred, texts)


def test_weighted_paper_entities_and_topics_with_singleton_ci() -> None:
    import hashlib
    from scientific_network.evaluation.phase5_metrics import score_weighted_paper_entities, score_weighted_paper_topics

    texts = {
        "p1": "BERT for NER",
        "p2": "ResNet on ImageNet",
        "p3": "GNN",
    }
    hashes = {k: hashlib.sha256(v.encode("utf-8")).hexdigest() for k, v in texts.items()}
    design = [
        {"paper_id": "p1", "stratum": "s1", "stratum_population_n": 10, "stratum_sample_n": 2, "design_weight": 5.0},
        {"paper_id": "p2", "stratum": "s1", "stratum_population_n": 10, "stratum_sample_n": 2, "design_weight": 5.0},
        {"paper_id": "p3", "stratum": "s2", "stratum_population_n": 2, "stratum_sample_n": 1, "design_weight": 2.0},
    ]
    gold_ent = {
        "p1": {"annotation_status": "complete", "annotation_text_sha256": hashes["p1"], "text_scope": "title_and_approved_abstract", "entities": [{"type": "Method", "start": 0, "end": 4, "text": "BERT"}]},
        "p2": {"annotation_status": "complete", "annotation_text_sha256": hashes["p2"], "text_scope": "title_and_approved_abstract", "entities": [{"type": "Method", "start": 0, "end": 6, "text": "ResNet"}]},
        "p3": {"annotation_status": "complete", "annotation_text_sha256": hashes["p3"], "text_scope": "official_title_only", "entities": []},
    }
    pred_ent = {
        "p1": {"status": "compatible_exact_offsets", "annotation_text_sha256": hashes["p1"], "mentions": [{"type": "Method", "start": 0, "end": 4, "text": "BERT"}]},
        "p2": {"status": "compatible_exact_offsets", "annotation_text_sha256": hashes["p2"], "mentions": []},
        "p3": {"status": "compatible_exact_offsets", "annotation_text_sha256": hashes["p3"], "mentions": [{"type": "Method", "start": 0, "end": 3, "text": "GNN"}]},
    }
    # Weighted: p1(w=5, tp=1), p2(w=5, fn=1), p3(w=2, fp=1) => P = 5/7, R = 5/10 = 0.5, F1 = 10/17
    ent_res = score_weighted_paper_entities(design, gold_ent, pred_ent, texts)
    assert ent_res["publishable"] is True
    assert ent_res["micro"]["weighted"]["precision"] == pytest.approx(5 / 7)
    assert ent_res["micro"]["weighted"]["recall"] == pytest.approx(0.5)
    assert ent_res["micro"]["weighted"]["f1"] == pytest.approx(10 / 17)
    # Singleton noncensus stratum s2 -> CI withheld
    assert ent_res["micro"]["weighted"]["f1_ci_95"] is None
    assert ent_res["micro"]["weighted"]["f1_ci_withheld_reason"] == "singleton_noncensus_stratum"

    # Incomplete reference withholds publishable estimates
    gold_inc = dict(gold_ent)
    gold_inc["p3"] = {"annotation_status": "unverifiable", "annotation_text_sha256": hashes["p3"], "entities": None}
    inc_res = score_weighted_paper_entities(design, gold_inc, pred_ent, texts)
    assert inc_res["publishable"] is False
    assert inc_res["status"] == "incomplete"

    # Weighted topics with 2-per-stratum design -> valid CI
    design_ok = [
        {"paper_id": "p1", "stratum": "s1", "stratum_population_n": 10, "stratum_sample_n": 2, "design_weight": 5.0},
        {"paper_id": "p2", "stratum": "s1", "stratum_population_n": 10, "stratum_sample_n": 2, "design_weight": 5.0},
    ]
    gold_top = {
        "p1": {"annotation_status": "complete", "annotation_text_sha256": hashes["p1"], "topics": ["topic:a"]},
        "p2": {"annotation_status": "complete", "annotation_text_sha256": hashes["p2"], "topics": []},
    }
    pred_top = {
        "p1": {"status": "compatible_exact_snapshot", "annotation_text_sha256": hashes["p1"], "topics": ["topic:a"]},
        "p2": {"status": "compatible_exact_snapshot", "annotation_text_sha256": hashes["p2"], "topics": ["topic:b"]},
    }
    top_res = score_weighted_paper_topics(design_ok, gold_top, pred_top, ["topic:a", "topic:b"], texts_by_paper={"p1": texts["p1"], "p2": texts["p2"]})
    assert top_res["publishable"] is True
    assert top_res["micro"]["weighted"]["precision"] == pytest.approx(0.5)
    assert top_res["micro"]["weighted"]["recall"] == pytest.approx(1.0)
    assert top_res["micro"]["weighted"]["f1_ci_95"] is not None


def test_contracts_independence_adjudication_and_paper_reference() -> None:
    import hashlib
    from scientific_network.evaluation.phase5_contracts import (
        validate_adjudication_records,
        validate_human_subset,
        validate_paper_reference_annotations,
        validate_reviewer_independence,
    )

    pkts = [
        {"unit_id": "u1", "stratum": "all", "design_weight": 1.0, "evidence": [{"evidence_id": "e1", "has_accessible_content": True}]},
        {"unit_id": "u2", "stratum": "all", "design_weight": 1.0, "evidence": [{"evidence_id": "e2", "has_accessible_content": True}]},
    ]
    va = [
        {"unit_id": "u1", "verdict": "CORRECT", "evidence_refs": ["e1"], "reason_code": "ok", "justification": "ok", "reviewer_metadata": _syn_v3_meta("rev-a", "fam-a", "run-a", "sess-a")},
        {"unit_id": "u2", "verdict": "UNVERIFIABLE", "evidence_refs": [], "reason_code": "unk", "justification": "unk", "reviewer_metadata": _syn_v3_meta("rev-a", "fam-a", "run-a", "sess-a")},
    ]
    vb = [
        {"unit_id": "u1", "verdict": "CORRECT", "evidence_refs": ["e1"], "reason_code": "ok", "justification": "ok", "reviewer_metadata": _syn_v3_meta("rev-b", "fam-b", "run-b", "sess-b")},
        {"unit_id": "u2", "verdict": "INCORRECT", "evidence_refs": ["e2"], "reason_code": "no", "justification": "no", "reviewer_metadata": _syn_v3_meta("rev-b", "fam-b", "run-b", "sess-b")},
    ]
    indep = validate_reviewer_independence(va, vb)
    assert indep["valid"] is True
    assert indep["independence_classification"] == "distinct_model_families_independent_sessions"

    # Reject shared session_id
    vb_same_sess = [dict(r, reviewer_metadata=_syn_v3_meta("rev-b", "fam-b", "run-b", "sess-a")) for r in vb]
    assert validate_reviewer_independence(va, vb_same_sess)["valid"] is False

    # Adjudication only for disagreements (u2)
    adj_ok = [{
        "unit_id": "u2",
        "reviewer_a_verdict": "UNVERIFIABLE",
        "reviewer_b_verdict": "INCORRECT",
        "verdict": "INCORRECT",
        "evidence_refs": ["e2"],
        "justification": "resolved",
        "adjudicator_metadata": {"adjudicator_id": "adj-1", "role": "distinct", "model_family": "fam-c", "run_id": "adj-run", "session_id": "adj-sess", "timestamp": "2026-12-10T00:00:00+00:00"},
    }]
    assert validate_adjudication_records(pkts, va, vb, adj_ok)["valid"] is True

    # Reject adjudication on agreed unit u1
    adj_bad = adj_ok + [{
        "unit_id": "u1",
        "reviewer_a_verdict": "CORRECT",
        "reviewer_b_verdict": "CORRECT",
        "verdict": "CORRECT",
        "evidence_refs": ["e1"],
        "justification": "unneeded",
        "adjudicator_metadata": {"adjudicator_id": "adj-1", "role": "distinct", "model_family": "fam-c", "run_id": "adj-run", "session_id": "adj-sess", "timestamp": "2026-12-10T00:00:00+00:00"},
    }]
    assert validate_adjudication_records(pkts, va, vb, adj_bad)["valid"] is False

    # Paper reference annotation validator rejects parent topic ID
    txt = "BERT for NER"
    sha = hashlib.sha256(txt.encode("utf-8")).hexdigest()
    blind = [{"paper_id": "p1", "annotation_text": txt, "annotation_text_sha256": sha}]
    bad_ann = [{
        "paper_id": "p1",
        "annotation_text_sha256": sha,
        "annotation_status": "complete",
        "entities": [{"type": "Method", "start": 0, "end": 4, "text": "BERT"}],
        "topics": ["parent:ml"],
        "topic_support_spans": {"parent:ml": [{"start": 0, "end": 4}]},
        "annotator_provenance": {"annotator_id": "ann-1", "run_id": "r1", "timestamp": "2026-12-10T00:00:00+00:00"},
    }]
    p_val = validate_paper_reference_annotations(blind, bad_ann, ["leaf:nlp"], ["parent:ml"])
    assert p_val["valid"] is False
    assert any("non_assignable_parent_topic" in e["error"] for e in p_val["errors"])

    # Human subset validator
    h_ok = [{"unit_id": "u1", "verdict": "CORRECT", "evidence_refs": ["e1"], "annotator_metadata": {"annotator_role": "human", "annotator_id": "h1"}}]
    assert validate_human_subset(pkts, h_ok)["valid"] is True


def test_score_paper_synthetic_cli_v3(tmp_path: Path) -> None:
    demo = Path("reports/data-quality-phase5-v3/synthetic-paper-fixture-demo.json")
    out = tmp_path / "paper_out.json"
    rc = phase5_cli_main(["score-paper-synthetic", "--legacy-compat", "--fixture", str(demo), "--output", str(out)])
    assert rc == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["is_synthetic"] is True
    assert data["entities"]["publishable"] is True
    assert data["topics"]["publishable"] is True

    claim_demo = Path("reports/data-quality-phase5-v3/synthetic-fixture-demo.json")
    claim_out = tmp_path / "claim_out.json"
    rc2 = phase5_cli_main(["score-synthetic", "--legacy-compat", "--fixture", str(claim_demo), "--output", str(claim_out)])
    assert rc2 == 0
    c_data = json.loads(claim_out.read_text(encoding="utf-8"))
    assert c_data["ci_method"] == "stratified_srswor_ratio_linearization_95"


# ---------------------------------------------------------------------------
# Phase 5.3 adversarial regression tests (fail-closed scoring, contracts, binding)
# ---------------------------------------------------------------------------

def test_phase5_3_fail_closed_scoring_counterexamples() -> None:
    import hashlib
    from scientific_network.evaluation.phase5_metrics import (
        score_occurrence_entity_mentions,
        score_weighted_paper_entities,
        score_weighted_paper_topics,
    )

    texts = {"p1": "BERT for NER", "p2": "ResNet on ImageNet"}
    hashes = {k: hashlib.sha256(v.encode("utf-8")).hexdigest() for k, v in texts.items()}
    design = [
        {"paper_id": "p1", "stratum": "s1", "stratum_population_n": 10, "stratum_sample_n": 2, "design_weight": 5.0},
        {"paper_id": "p2", "stratum": "s1", "stratum_population_n": 10, "stratum_sample_n": 2, "design_weight": 5.0},
    ]
    gold_ent = {
        "p1": {"annotation_status": "complete", "annotation_text_sha256": hashes["p1"], "entities": [{"type": "Method", "start": 0, "end": 4, "text": "BERT"}]},
        "p2": {"annotation_status": "complete", "annotation_text_sha256": hashes["p2"], "entities": []},
    }

    # 1. candidate_id_mismatch + wrong annotation_text_sha256 + mentions=[] -> NOT publishable
    bad_pred_ent = {
        "p1": {"status": "compatible_exact_offsets", "annotation_text_sha256": hashes["p1"], "mentions": [{"type": "Method", "start": 0, "end": 4, "text": "BERT"}]},
        "p2": {"status": "candidate_id_mismatch", "annotation_text_sha256": "0" * 64, "mentions": []},
    }
    res_ent = score_weighted_paper_entities(design, gold_ent, bad_pred_ent, texts)
    assert res_ent["publishable"] is False
    assert res_ent["status"] == "incomplete"
    assert res_ent["diagnostics"]["incompatible_predictions"] == 1

    # 2. missing_artifact with topics=[] -> NOT publishable
    gold_top = {
        "p1": {"annotation_status": "complete", "annotation_text_sha256": hashes["p1"], "topics": ["t1"]},
        "p2": {"annotation_status": "complete", "annotation_text_sha256": hashes["p2"], "topics": []},
    }
    bad_pred_top = {
        "p1": {"status": "compatible_exact_snapshot", "annotation_text_sha256": hashes["p1"], "topics": ["t1"]},
        "p2": {"status": "missing_artifact", "annotation_text_sha256": hashes["p2"], "topics": []},
    }
    res_top = score_weighted_paper_topics(design, gold_top, bad_pred_top, ["t1"], texts_by_paper=texts)
    assert res_top["publishable"] is False
    assert res_top["status"] == "incomplete"
    assert res_top["diagnostics"]["incompatible_predictions"] == 1

    # 3. score_occurrence_entity_mentions fails closed on missing prediction paper
    with pytest.raises(ValueError, match="Missing prediction papers"):
        score_occurrence_entity_mentions(
            {"p1": gold_ent["p1"]["entities"], "p2": []},
            {"p1": bad_pred_ent["p1"]["mentions"]},
            texts,
        )

    # 4. Complete empty mentions: [] with valid status & sha256 IS valid and publishable
    good_pred_ent = {
        "p1": {"status": "compatible_exact_offsets", "annotation_text_sha256": hashes["p1"], "mentions": [{"type": "Method", "start": 0, "end": 4, "text": "BERT"}]},
        "p2": {"status": "compatible_exact_offsets", "annotation_text_sha256": hashes["p2"], "mentions": []},
    }
    ok_ent = score_weighted_paper_entities(design, gold_ent, good_pred_ent, texts)
    assert ok_ent["publishable"] is True
    assert ok_ent["diagnostics"]["empty_pred_papers"] == 1


def test_phase5_3_adversarial_contracts_and_isolation() -> None:
    import hashlib
    from scientific_network.evaluation.phase5_contracts import (
        validate_adjudication_records,
        validate_human_subset,
        validate_paper_reference_annotations,
        validate_reviewer_independence,
        validate_verdict_provenance,
    )

    # 1. Missing has_accessible_content is NOT treated as True
    pkts_missing_flag = [
        {"unit_id": "u1", "task": "part_of", "evidence": [{"evidence_id": "e1"}]},
    ]
    v_missing_flag = [{
        "unit_id": "u1",
        "verdict": "CORRECT",
        "evidence_refs": ["e1"],
        "reason_code": "ok",
        "justification": "missing accessible flag",
        "reviewer_metadata": _syn_v3_meta(),
    }]
    val = validate_verdict_records(pkts_missing_flag, v_missing_flag, require_complete=True, strict=True)
    assert val["is_complete"] is False
    assert any(e["error"] == "locator_only_or_unavailable_evidence_refs" for e in val["errors"])
    assert validate_human_subset(
        pkts_missing_flag,
        [{"unit_id": "u1", "verdict": "CORRECT", "evidence_refs": ["e1"], "annotator_metadata": {"annotator_role": "human", "annotator_id": "h1"}}],
    )["valid"] is False

    # 2. Decided factual-correctness verdict with only construction-source or same_source_refresh evidence is rejected
    pkts_factual = [
        {
            "unit_id": "u_sec",
            "task": "organization_sector",
            "claim": {"stated_sector": "academia"},
            "evidence": [
                {"evidence_id": "const:1", "evidence_level": "construction_source_fidelity", "has_accessible_content": True, "eligible_for_factual_correctness": False},
                {"evidence_id": "refresh:1", "evidence_level": "same_source_refresh", "has_accessible_content": True, "eligible_for_factual_correctness": False},
            ],
        }
    ]
    v_const_only = [{
        "unit_id": "u_sec",
        "verdict": "CORRECT",
        "evidence_refs": ["refresh:1"],
        "reason_code": "ok",
        "justification": "same-source refresh only",
        "reviewer_metadata": _syn_v3_meta(),
    }]
    val_fact = validate_verdict_records(pkts_factual, v_const_only, strict=True)
    assert val_fact["is_complete"] is False
    assert any(e["error"] == "insufficient_independent_evidence_for_factual_verdict" for e in val_fact["errors"])

    # 3. Arbitrary non-hex string like "synthetic" rejected as SHA-256 provenance
    bad_meta = _syn_v3_meta()
    bad_meta["prompt_sha256"] = "synthetic"
    prov_bad = validate_verdict_provenance([{"unit_id": "u1", "reviewer_metadata": bad_meta}])
    assert prov_bad["valid"] is False
    assert any(e["error"] == "invalid_sha256_format:prompt_sha256" for e in prov_bad["errors"])

    # 4. Same reviewer_id + same model_family + different session rejected under strict protocol
    pkts_ok = [
        {"unit_id": "u1", "task": "part_of", "evidence": [{"evidence_id": "e1", "has_accessible_content": True}]},
    ]
    va = [{"unit_id": "u1", "verdict": "CORRECT", "evidence_refs": ["e1"], "reason_code": "ok", "justification": "ok", "reviewer_metadata": _syn_v3_meta("rev-a", "fam-a", "run-a", "sess-a")}]
    vb_same_fam = [{"unit_id": "u1", "verdict": "INCORRECT", "evidence_refs": ["e1"], "reason_code": "no", "justification": "no", "reviewer_metadata": _syn_v3_meta("rev-a", "fam-a", "run-b", "sess-b")}]
    indep_bad = validate_reviewer_independence(va, vb_same_fam)
    assert indep_bad["valid"] is False
    assert any("shared_reviewer_id" in e["error"] for e in indep_bad["errors"])
    assert any("same_model_family_not_independent_protocol" in e["error"] for e in indep_bad["errors"])

    # 5. Adjudicator sharing A's reviewer_id/run_id/session_id rejected
    vb_ok = [{"unit_id": "u1", "verdict": "INCORRECT", "evidence_refs": ["e1"], "reason_code": "no", "justification": "no", "reviewer_metadata": _syn_v3_meta("rev-b", "fam-b", "run-b", "sess-b")}]
    adj_shared = [{
        "unit_id": "u1",
        "reviewer_a_verdict": "CORRECT",
        "reviewer_b_verdict": "INCORRECT",
        "verdict": "CORRECT",
        "evidence_refs": ["e1"],
        "justification": "adj shares A run",
        "adjudicator_metadata": {"adjudicator_id": "rev-a", "role": "distinct", "model_family": "fam-c", "run_id": "run-a", "session_id": "sess-c", "timestamp": "2026-12-10T00:00:00+00:00"},
    }]
    adj_res = validate_adjudication_records(pkts_ok, va, vb_ok, adj_shared)
    assert adj_res["valid"] is False
    assert any(e["error"] == "adjudicator_shares_reviewer_id" for e in adj_res["errors"])
    assert any(e["error"] == "adjudicator_shares_run_id" for e in adj_res["errors"])

    # 6. Duplicate blind packets and matching false annotation_text_sha256 rejected
    txt = "BERT for NER"
    false_sha = "f" * 64
    dup_blind = [
        {"paper_id": "p1", "annotation_text": txt, "annotation_text_sha256": false_sha},
        {"paper_id": "p1", "annotation_text": txt, "annotation_text_sha256": false_sha},
    ]
    ann_false = [{
        "paper_id": "p1",
        "annotation_text_sha256": false_sha,
        "annotation_status": "complete",
        "entities": [],
        "topics": [],
        "topic_support_spans": {},
        "annotator_provenance": {"annotator_id": "ann-1", "run_id": "r1", "timestamp": "2026-12-10T00:00:00+00:00"},
    }]
    pref_res = validate_paper_reference_annotations(dup_blind, ann_false, ["leaf:1"], ["parent:1"])
    assert pref_res["valid"] is False
    assert any(e["error"] == "duplicate_blind_packet_paper_id" for e in pref_res["errors"])
    assert any(e["error"] == "blind_packet_annotation_text_sha256_mismatch" for e in pref_res["errors"])
    assert any(e["error"] == "annotation_text_sha256_mismatch" for e in pref_res["errors"])


def test_phase5_3_strict_validate_rejects_tampered_code_and_extra_files(tmp_path: Path) -> None:
    from scientific_network.quality.provenance import sha256_file

    # Create isolated synthetic repo fixture
    src_mod = tmp_path / "src" / "scientific_network" / "mod.py"
    src_mod.parent.mkdir(parents=True)
    src_mod.write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "uv.lock").write_text("lock\n", encoding="utf-8")

    dummy = tmp_path / "dummy.json"
    dummy.write_text("{}", encoding="utf-8")
    dummy_sha = sha256_file(dummy)

    cand = {
        k: "dummy.json"
        for k in (
            "base_graph_path", "enriched_graph_path", "source_manifest_path",
            "ledger_sqlite_path", "quarantine_path", "literal_surface_manifest_path",
            "bundle_manifest_path", "position_ledger_path",
            "corrective_change_manifest_path", "taxonomy_config_path",
        )
    }
    for k in (
        "base_graph_sha256", "enriched_graph_sha256", "source_manifest_sha256",
        "ledger_sqlite_sha256", "quarantine_sha256", "literal_surface_manifest_sha256",
        "bundle_manifest_sha256", "position_ledger_sha256",
        "corrective_change_manifest_sha256", "taxonomy_config_sha256",
    ):
        cand[k] = dummy_sha

    src_dir = tmp_path / "pkg"
    src_dir.mkdir()
    cand["source_package_dir"] = "pkg"
    cand["source_manifest_path"] = "pkg/manifest.json"
    pkg_files = {
        "texts.jsonl", "accepted-works.jsonl", "text-provenance.jsonl",
        "source-quarantine.jsonl", "extraction-title-variants.jsonl",
        "supplementary-provenance.jsonl", "ledger.sqlite",
    }
    out_sha = {}
    for fn in sorted(pkg_files):
        fp = src_dir / fn
        fp.write_text("{}", encoding="utf-8")
        out_sha[fn] = sha256_file(fp)
    pkg_manifest = {
        "graph_version": "g1", "graph_sha256": dummy_sha,
        "base_graph_version": "b1", "base_graph_sha256": dummy_sha,
        "output_sha256": out_sha,
    }
    (src_dir / "manifest.json").write_text(json.dumps(pkg_manifest), encoding="utf-8")
    cand["source_manifest_sha256"] = sha256_file(src_dir / "manifest.json")

    lit_dir = tmp_path / "lit"
    lit_dir.mkdir()
    cand["literal_surface_dir"] = "lit"
    cand["literal_surface_manifest_path"] = "lit/manifest.json"
    (lit_dir / "literal-surface-ledger.jsonl").write_text("{}", encoding="utf-8")
    lit_manifest = {
        "graph_version": "g1", "graph_sha256": dummy_sha,
        "base_graph_version": "b1", "base_graph_sha256": dummy_sha,
        "output_sha256": {"literal-surface-ledger.jsonl": sha256_file(lit_dir / "literal-surface-ledger.jsonl")},
    }
    (lit_dir / "manifest.json").write_text(json.dumps(lit_manifest), encoding="utf-8")
    cand["literal_surface_manifest_sha256"] = sha256_file(lit_dir / "manifest.json")
    cand["enriched_graph_version"] = "g1"
    cand["base_graph_version"] = "b1"

    cfg_path = tmp_path / "cfg.yaml"
    cfg_obj = {
        "protocol_version": "phase5-eval-v1",
        "evaluation_status": "NOT_STARTED",
        "execution_authorized": False,
        "targeted_risk_sampling": False,
        "targeted_risk_sample": "none",
        "candidate": cand,
        "frozen_reference": {
            "base_graph_path": "dummy.json", "base_graph_sha256": dummy_sha,
            "enriched_graph_path": "dummy.json", "enriched_graph_sha256": dummy_sha,
        },
    }
    cfg_path.write_text(yaml.safe_dump(cfg_obj), encoding="utf-8")

    local_out = tmp_path / "local_out"
    local_out.mkdir()
    os.chmod(local_out, 0o700)
    f_local = local_out / "frozen-sample-ids.json"
    f_local.write_text("{}", encoding="utf-8")
    os.chmod(f_local, 0o600)

    rep_out = tmp_path / "rep_out"
    rep_out.mkdir()
    status_payload = {
        "evaluation_status": "NOT_STARTED",
        "real_review_labels": 0,
        "real_semantic_metrics": "not_measured",
        "targeted_risk_sample": "none",
        "pilot_status": "NOT_RUN",
    }
    (rep_out / "scorecard.json").write_text(json.dumps(status_payload), encoding="utf-8")
    (rep_out / "sample-manifest.json").write_text(json.dumps(status_payload), encoding="utf-8")

    manifest = {
        **status_payload,
        "protocol_version": "phase5-eval-v1",
        "config_sha256": sha256_file(cfg_path),
        "report_outputs_sha256": {
            "scorecard.json": sha256_file(rep_out / "scorecard.json"),
            "sample-manifest.json": sha256_file(rep_out / "sample-manifest.json"),
        },
        "local_restricted_outputs_sha256": {
            "frozen-sample-ids.json": sha256_file(f_local),
        },
        "provenance": {
            "source_modules_sha256": {"src/scientific_network/mod.py": sha256_file(src_mod)},
            "configs_sha256": {"cfg.yaml": sha256_file(cfg_path)},
            "dependency_lock_sha256": sha256_file(tmp_path / "uv.lock"),
        },
    }
    (rep_out / "artifact-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    # Passes when untampered
    assert phase5_cli_main([
        "--repo-root", str(tmp_path), "validate",
        "--config", "cfg.yaml", "--local-output", "local_out", "--report-output", "rep_out",
    ]) == 0

    # Tamper source module -> strict validate fails
    src_mod.write_text("x = 2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Source module hash mismatch"):
        phase5_cli_main([
            "--repo-root", str(tmp_path), "validate",
            "--config", "cfg.yaml", "--local-output", "local_out", "--report-output", "rep_out",
        ])
    # Restore module, add unmanifested real verdict file -> strict validate fails
    src_mod.write_text("x = 1\n", encoding="utf-8")
    extra = local_out / "verdicts.jsonl"
    extra.write_text("{}", encoding="utf-8")
    os.chmod(extra, 0o600)
    with pytest.raises(ValueError, match="Unmanifested or missing local artifact files"):
        phase5_cli_main([
            "--repo-root", str(tmp_path), "validate",
            "--config", "cfg.yaml", "--local-output", "local_out", "--report-output", "rep_out",
        ])
