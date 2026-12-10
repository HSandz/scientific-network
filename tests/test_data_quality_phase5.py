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
        {"unit_id": "u1", "stratum": "all", "design_weight": 1.0, "evidence": [{"evidence_id": "ev1"}]},
        {"unit_id": "u2", "stratum": "all", "design_weight": 1.0, "evidence": [{"evidence_id": "ev2"}]},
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
    pkts = [{"unit_id": f"u{i}", "stratum": "all", "design_weight": 10.0, "evidence": [{"evidence_id": f"e{i}"}]} for i in range(4)]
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
        {"unit_id": "u0", "stratum": "s1", "design_weight": 1.0, "paper_context": {"paper_id": "p1"}, "evidence": [{"evidence_id": "e0"}]},
        {"unit_id": "u1", "stratum": "s1", "design_weight": 1.0, "paper_context": {"paper_id": "p1"}, "evidence": [{"evidence_id": "e1"}]},
        {"unit_id": "u2", "stratum": "s2", "design_weight": 5.0, "paper_context": {"paper_id": "p2"}, "evidence": [{"evidence_id": "e2"}]},
        {"unit_id": "u3", "stratum": "s2", "design_weight": 5.0, "paper_context": {"paper_id": "p3"}, "evidence": [{"evidence_id": "e3"}]},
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
    rc = phase5_cli_main(["score-synthetic", "--fixture", str(demo), "--output", str(out)])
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
