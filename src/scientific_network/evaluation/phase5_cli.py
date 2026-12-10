"""Preparation-only CLI for Phase 5.1 systematic data quality evaluation."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from scientific_network.evaluation.phase5_contracts import (
    validate_adjudication_records,
    validate_paper_reference_annotations,
    validate_reviewer_independence,
)
from scientific_network.evaluation.phase5_evidence import acquire_independent_evidence
from scientific_network.evaluation.phase5_metrics import (
    score_claim_task,
    score_weighted_paper_entities,
    score_weighted_paper_topics,
    validate_verdict_records,
)
from scientific_network.evaluation.phase5_packets import CandidateSourceReader, build_all_packets
from scientific_network.evaluation.phase5_protocol import (
    ExecutionAuthorizationError,
    build_ablation_availability,
    build_historical_inventory,
    load_protocol,
    require_execution_authorization,
)
from scientific_network.evaluation.phase5_sampling import (
    compute_overlap_and_exposure,
    draw_canonical_samples,
    extract_sampling_frames,
)
from scientific_network.evaluation.phase5_scorecard import (
    build_deterministic_scorecard,
    build_paired_id_alignment,
)
from scientific_network.quality.provenance import execution_receipt, sha256_file


def _write_json(path: Path, payload: dict[str, Any], *, private: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if private:
        os.chmod(path.parent, 0o700)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if private:
        os.chmod(path, 0o600)


def _public_sample_manifest(samples: dict[str, Any], overlap: dict[str, Any]) -> dict[str, Any]:
    """Build aggregate tracked sample manifest with zero raw text and zero labels."""
    claim_summary = {}
    for task, data in samples["claim_tasks"].items():
        claim_summary[task] = {
            "task": task,
            "unit": data["unit"],
            "estimand": data["estimand"],
            "stratification": data["stratification"],
            "population_n": data["population_n"],
            "target_n": data["target_n"],
            "actual_n": data["actual_n"],
            "shortfall": data["shortfall"],
            "is_census": data["is_census"],
            "frame_sha256": data["frame_sha256"],
            "sample_sha256": data["sample_sha256"],
            "seed": data["seed"],
            "rng_algorithm": data["rng_algorithm"],
            "strata": data["strata"],
        }

    p_ref = samples["paper_reference"]
    paper_summary = {
        "task": p_ref["task"],
        "unit": p_ref["unit"],
        "estimand": p_ref["estimand"],
        "stratification": p_ref["stratification"],
        "population_n": p_ref["population_n"],
        "target_n": p_ref["target_n"],
        "actual_n": p_ref["actual_n"],
        "shortfall": p_ref["shortfall"],
        "is_census": p_ref["is_census"],
        "frame_sha256": p_ref["frame_sha256"],
        "sample_sha256": p_ref["sample_sha256"],
        "seed": p_ref["seed"],
        "rng_algorithm": p_ref["rng_algorithm"],
        "strata": p_ref["strata"],
    }

    pilot_summary = {
        "pilot_status": "NOT_RUN",
        "pilot_total": samples["pilot_total"],
        "claim_tasks": {
            t: {
                "residual_population_n": d["residual_population_n"],
                "target_n": d["target_n"],
                "actual_n": d["actual_n"],
                "seed": d["seed"],
                "sample_sha256": d["sample_sha256"],
            }
            for t, d in samples["pilot"]["claim_tasks"].items()
        },
        "paper_reference": {
            "residual_population_n": samples["pilot"]["paper_reference"]["residual_population_n"],
            "target_n": samples["pilot"]["paper_reference"]["target_n"],
            "actual_n": samples["pilot"]["paper_reference"]["actual_n"],
            "seed": samples["pilot"]["paper_reference"]["seed"],
            "sample_sha256": samples["pilot"]["paper_reference"]["sample_sha256"],
        },
    }

    return {
        "sampling_version": samples["sampling_version"],
        "evaluation_status": "NOT_STARTED",
        "real_review_labels": 0,
        "real_semantic_metrics": "not_measured",
        "targeted_risk_sample": "none",
        "pilot_status": "NOT_RUN",
        "main_claim_total": samples["main_claim_total"],
        "main_paper_total": samples["main_paper_total"],
        "claim_tasks": claim_summary,
        "paper_reference": paper_summary,
        "pilot": pilot_summary,
        "overlap_and_exposure": overlap,
    }


def cmd_prepare(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo_root).resolve()
    config_path = repo_root / args.config
    local_out = repo_root / args.local_output
    report_out = repo_root / args.report_output

    for target in (local_out, report_out):
        if target.exists():
            raise FileExistsError(f"Preparation refuses to overwrite an existing output: {target}")
    if local_out.resolve() == report_out.resolve() or local_out.resolve() in report_out.resolve().parents or report_out.resolve() in local_out.resolve().parents:
        raise ValueError("Preparation output directories must be distinct and non-nested")
    protocol = load_protocol(config_path, repo_root=repo_root, verify_hashes=True)
    cand = protocol["candidate"]

    base_graph = json.loads((repo_root / cand["base_graph_path"]).read_text(encoding="utf-8"))
    enriched_graph = json.loads((repo_root / cand["enriched_graph_path"]).read_text(encoding="utf-8"))

    # 1. Deterministic scorecard + paired ID alignment
    scorecard = build_deterministic_scorecard(
        protocol,
        enriched_graph,
        base_graph,
        repo_root / cand["position_ledger_path"],
        repo_root / cand["quarantine_path"],
    )
    frozen_enr_path = repo_root / protocol["frozen_reference"]["enriched_graph_path"]
    scorecard["paired_id_alignment"] = build_paired_id_alignment(frozen_enr_path, enriched_graph)
    _write_json(report_out / "scorecard.json", scorecard)

    # 2. Historical inventory
    inventory = build_historical_inventory(repo_root)
    _write_json(report_out / "historical-inventory.json", inventory)

    # 3. Probability sampling + overlap/exposure
    reader = CandidateSourceReader(protocol, repo_root=repo_root)
    frames = extract_sampling_frames(enriched_graph, set(reader.quarantine))
    samples = draw_canonical_samples(protocol, frames)
    overlap = compute_overlap_and_exposure(samples, repo_root=repo_root)

    # Save full sample freeze (with exact unit IDs) in local restricted directory
    _write_json(local_out / "frozen-sample-ids.json", samples, private=True)
    # Save aggregate manifest (no raw text, no labels) in tracked report directory
    _write_json(report_out / "sample-manifest.json", _public_sample_manifest(samples, overlap))

    # 4. Ablation availability
    paper_ids = [r["unit_id"] for r in samples["paper_reference"]["items"]]
    ablation = build_ablation_availability(repo_root, paper_ids, set(reader.quarantine))
    _write_json(report_out / "ablation-availability.json", ablation)

    # 5. Unlabeled reviewer packets + blind paper reference packets
    source_avail = build_all_packets(
        protocol,
        enriched_graph,
        samples,
        reader,
        local_out,
        repo_root=repo_root,
    )
    _write_json(report_out / "source-availability.json", source_avail)

    # 6. Artifact manifest with input/output/code/config/lockfile hashes
    e4_cfg = (
        Path("configs/evaluation-phase5-e4-extension-v2.yaml")
        if protocol.get("protocol_version") == "phase5-eval-v3"
        else Path("configs/evaluation-phase5-e4-extension-v1.yaml")
    )
    prov = execution_receipt(
        "scientific_network.evaluation.phase5_cli",
        "scientific_network.evaluation.phase5_protocol",
        "scientific_network.evaluation.phase5_scorecard",
        "scientific_network.evaluation.phase5_sampling",
        "scientific_network.evaluation.phase5_packets",
        "scientific_network.evaluation.phase5_evidence",
        "scientific_network.evaluation.phase5_metrics",
        "scientific_network.evaluation.phase5_contracts",
        configs=[
            Path(args.config),
            e4_cfg,
            Path(cand["taxonomy_config_path"]),
        ],
    )
    report_hashes = {}
    for name in (
        "scorecard.json",
        "sample-manifest.json",
        "historical-inventory.json",
        "ablation-availability.json",
        "source-availability.json",
    ):
        report_hashes[name] = sha256_file(report_out / name)

    local_hashes = {}
    for p in sorted(local_out.rglob("*")):
        if p.is_file():
            local_hashes[str(p.relative_to(local_out))] = sha256_file(p)

    artifact_manifest = {
        "manifest_version": "phase5-artifact-manifest-v1",
        "evaluation_status": "NOT_STARTED",
        "real_review_labels": 0,
        "real_semantic_metrics": "not_measured",
        "targeted_risk_sample": "none",
        "pilot_status": "NOT_RUN",
        "candidate_inputs_sha256": {
            "base_graph": cand["base_graph_sha256"],
            "enriched_graph": cand["enriched_graph_sha256"],
            "source_manifest": cand["source_manifest_sha256"],
            "literal_surface_manifest": cand["literal_surface_manifest_sha256"],
            "bundle_manifest": cand["bundle_manifest_sha256"],
            "position_ledger": cand["position_ledger_sha256"],
            "quarantine": cand["quarantine_sha256"],
        },
        "report_outputs_sha256": report_hashes,
        "local_restricted_outputs_sha256": local_hashes,
        "provenance": prov,
    }
    _write_json(report_out / "artifact-manifest.json", artifact_manifest)
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo_root).resolve()
    protocol = load_protocol(repo_root / args.config, repo_root=repo_root, verify_hashes=True)
    local_out = repo_root / args.local_output
    report_out = repo_root / args.report_output

    manifest = json.loads((report_out / "artifact-manifest.json").read_text(encoding="utf-8"))
    for name, expected in manifest["report_outputs_sha256"].items():
        actual = sha256_file(report_out / name)
        if actual != expected:
            raise ValueError(f"Report output mismatch for {name}: {actual} != {expected}")
    for rel, expected in manifest["local_restricted_outputs_sha256"].items():
        actual = sha256_file(local_out / rel)
        if actual != expected:
            raise ValueError(f"Local restricted output mismatch for {rel}: {actual} != {expected}")

    # Verify permissions on local restricted output (0700 on all dirs, 0600 on all files)
    if (local_out.stat().st_mode & 0o777) != 0o700:
        raise ValueError(f"Expected mode 0700 on {local_out}")
    for p in local_out.rglob("*"):
        if p.is_symlink():
            raise ValueError(f"Symlink not permitted in local output: {p}")
        if p.is_dir() and (p.stat().st_mode & 0o777) != 0o700:
            raise ValueError(f"Expected mode 0700 on directory {p}")
        if p.is_file() and (p.stat().st_mode & 0o777) != 0o600:
            raise ValueError(f"Expected mode 0600 on file {p}")
    if protocol["evaluation_status"] != "NOT_STARTED":
        raise ValueError("Unexpected evaluation_status")
    for key, expected in {"evaluation_status": "NOT_STARTED", "real_review_labels": 0,
                          "real_semantic_metrics": "not_measured", "targeted_risk_sample": "none",
                          "pilot_status": "NOT_RUN"}.items():
        if manifest.get(key) != expected:
            raise ValueError(f"Unexpected artifact status: {key}")
    actual_local = {str(p.relative_to(local_out)) for p in local_out.rglob("*") if p.is_file()}
    if actual_local != set(manifest["local_restricted_outputs_sha256"]):
        raise ValueError("Unmanifested or missing local artifact files")
    return 0


def cmd_score_synthetic(args: argparse.Namespace) -> int:
    fixture = json.loads(Path(args.fixture).read_text(encoding="utf-8"))
    if fixture.get("is_synthetic") is not True:
        raise ValueError("score-synthetic refuses fixtures without is_synthetic=true")
    result = score_claim_task(
        fixture["task"],
        fixture["packets"],
        fixture["verdicts"],
        is_census=bool(fixture.get("is_census", False)),
        population_n=fixture.get("population_n"),
    )
    result["is_synthetic"] = True
    _write_json(Path(args.output), result)
    return 0


def cmd_import_validated_labels(args: argparse.Namespace) -> int:
    packets = [json.loads(line) for line in Path(args.packets).read_text(encoding="utf-8").splitlines() if line.strip()]
    verdicts = [json.loads(line) for line in Path(args.verdicts).read_text(encoding="utf-8").splitlines() if line.strip()]
    val = validate_verdict_records(packets, verdicts, require_complete=True)
    if not val["is_complete"]:
        _write_json(Path(args.output), {"status": "rejected_incomplete_or_invalid", "validation": val})
        return 2
    _write_json(Path(args.output), {"status": "validated", "planned_n": val["planned_n"], "received_n": val["received_n"]})
    return 0


def cmd_acquire_evidence(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo_root).resolve()
    protocol = load_protocol(repo_root / args.config, repo_root=repo_root, verify_hashes=True)
    samples = json.loads((repo_root / args.sample_ids).read_text(encoding="utf-8"))
    cache_dir = repo_root / args.evidence_cache
    receipt = acquire_independent_evidence(
        protocol,
        samples,
        cache_dir,
        repo_root=repo_root,
        max_requests=int(args.max_requests),
    )
    print(json.dumps({"status": "acquired", "new_http_requests": receipt["new_http_requests"], "status_counts": receipt["status_counts"]}, sort_keys=True))
    return 0


def cmd_score_paper_synthetic(args: argparse.Namespace) -> int:
    fixture = json.loads(Path(args.fixture).read_text(encoding="utf-8"))
    if fixture.get("is_synthetic") is not True:
        raise ValueError("score-paper-synthetic refuses fixtures without is_synthetic=true")
    ent_res = score_weighted_paper_entities(
        fixture["design_rows"],
        fixture["gold_entities"],
        fixture["pred_entities"],
        fixture["texts_by_paper"],
        mode=fixture.get("mode", "occurrence_exact"),
    )
    top_res = score_weighted_paper_topics(
        fixture["design_rows"],
        fixture["gold_topics"],
        fixture["pred_topics"],
        fixture["taxonomy_leaf_ids"],
    )
    out = {"is_synthetic": True, "entities": ent_res, "topics": top_res}
    _write_json(Path(args.output), out)
    return 0


def cmd_validate_verdicts(args: argparse.Namespace) -> int:
    packets = [json.loads(l) for l in Path(args.packets).read_text(encoding="utf-8").splitlines() if l.strip()]
    verdicts_a = [json.loads(l) for l in Path(args.verdicts_a).read_text(encoding="utf-8").splitlines() if l.strip()]
    val_a = validate_verdict_records(packets, verdicts_a, require_complete=True)
    res: dict[str, Any] = {"reviewer_a": {"is_complete": val_a["is_complete"], "errors": val_a["errors"]}}
    ok = val_a["is_complete"]
    if args.verdicts_b:
        verdicts_b = [json.loads(l) for l in Path(args.verdicts_b).read_text(encoding="utf-8").splitlines() if l.strip()]
        val_b = validate_verdict_records(packets, verdicts_b, require_complete=True)
        indep = validate_reviewer_independence(verdicts_a, verdicts_b)
        res["reviewer_b"] = {"is_complete": val_b["is_complete"], "errors": val_b["errors"]}
        res["independence"] = indep
        ok = ok and val_b["is_complete"] and indep["valid"]
    _write_json(Path(args.output), res)
    return 0 if ok else 2


def cmd_validate_adjudications(args: argparse.Namespace) -> int:
    packets = [json.loads(l) for l in Path(args.packets).read_text(encoding="utf-8").splitlines() if l.strip()]
    verdicts_a = [json.loads(l) for l in Path(args.verdicts_a).read_text(encoding="utf-8").splitlines() if l.strip()]
    verdicts_b = [json.loads(l) for l in Path(args.verdicts_b).read_text(encoding="utf-8").splitlines() if l.strip()]
    adjs = [json.loads(l) for l in Path(args.adjudications).read_text(encoding="utf-8").splitlines() if l.strip()]
    res = validate_adjudication_records(packets, verdicts_a, verdicts_b, adjs)
    _write_json(Path(args.output), res)
    return 0 if res["valid"] else 2


def cmd_validate_paper_references(args: argparse.Namespace) -> int:
    blind = [json.loads(l) for l in Path(args.packets).read_text(encoding="utf-8").splitlines() if l.strip()]
    anns = [json.loads(l) for l in Path(args.annotations).read_text(encoding="utf-8").splitlines() if l.strip()]
    leaf_ids = [t["id"] for t in blind[0]["taxonomy_leaves"]] if blind else []
    parent_ids = [t["id"] for t in blind[0]["taxonomy_parents"]] if blind else []
    res = validate_paper_reference_annotations(blind, anns, leaf_ids, parent_ids)
    _write_json(Path(args.output), res)
    return 0 if res["valid"] else 2


def cmd_run_review(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo_root).resolve()
    protocol = load_protocol(repo_root / args.config, repo_root=repo_root, verify_hashes=False)
    require_execution_authorization(protocol, Path(args.auth_file) if args.auth_file else None)
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Phase 5.1 data quality evaluation framework (PREPARATION ONLY)")
    parser.add_argument("--repo-root", default=".", help="Repository root path")
    sub = parser.add_subparsers(dest="command", required=True)

    p_prep = sub.add_parser("prepare", help="Run deterministic Phase 5.1 preparation")
    p_prep.add_argument("--config", required=True)
    p_prep.add_argument("--local-output", required=True)
    p_prep.add_argument("--report-output", required=True)
    p_prep.set_defaults(func=cmd_prepare)

    p_val = sub.add_parser("validate", help="Validate generated Phase 5.1 artifacts and hashes")
    p_val.add_argument("--config", required=True)
    p_val.add_argument("--local-output", required=True)
    p_val.add_argument("--report-output", required=True)
    p_val.set_defaults(func=cmd_validate)

    p_syn = sub.add_parser("score-synthetic", help="Score a purely synthetic fixture")
    p_syn.add_argument("--fixture", required=True)
    p_syn.add_argument("--output", required=True)
    p_syn.set_defaults(func=cmd_score_synthetic)

    p_imp = sub.add_parser("import-validated-labels", help="Validate future reviewer verdict JSONL against packets")
    p_imp.add_argument("--packets", required=True)
    p_imp.add_argument("--verdicts", required=True)
    p_imp.add_argument("--output", required=True)
    p_imp.set_defaults(func=cmd_import_validated_labels)

    p_acq = sub.add_parser("acquire-evidence", help="Bounded read-only HTTP acquisition for frozen sample units")
    p_acq.add_argument("--config", required=True)
    p_acq.add_argument("--sample-ids", required=True)
    p_acq.add_argument("--evidence-cache", required=True)
    p_acq.add_argument("--max-requests", type=int, default=350)
    p_acq.set_defaults(func=cmd_acquire_evidence)

    p_psyn = sub.add_parser("score-paper-synthetic", help="Score a purely synthetic paper-level entity/topic fixture")
    p_psyn.add_argument("--fixture", required=True)
    p_psyn.add_argument("--output", required=True)
    p_psyn.set_defaults(func=cmd_score_paper_synthetic)

    p_vv = sub.add_parser("validate-verdicts", help="Validate A/B reviewer verdict contracts and independence")
    p_vv.add_argument("--packets", required=True)
    p_vv.add_argument("--verdicts-a", required=True)
    p_vv.add_argument("--verdicts-b", default=None)
    p_vv.add_argument("--output", required=True)
    p_vv.set_defaults(func=cmd_validate_verdicts)

    p_va = sub.add_parser("validate-adjudications", help="Validate adjudication records against A/B disagreements")
    p_va.add_argument("--packets", required=True)
    p_va.add_argument("--verdicts-a", required=True)
    p_va.add_argument("--verdicts-b", required=True)
    p_va.add_argument("--adjudications", required=True)
    p_va.add_argument("--output", required=True)
    p_va.set_defaults(func=cmd_validate_adjudications)

    p_vp = sub.add_parser("validate-paper-references", help="Validate paper reference annotations against blind packets")
    p_vp.add_argument("--packets", required=True)
    p_vp.add_argument("--annotations", required=True)
    p_vp.add_argument("--output", required=True)
    p_vp.set_defaults(func=cmd_validate_paper_references)

    p_run = sub.add_parser("run-review", help="Hard-gated live reviewer runner (blocked in Phase 5.1)")
    p_run.add_argument("--config", required=True)
    p_run.add_argument("--auth-file", default=None)
    p_run.set_defaults(func=cmd_run_review)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except ExecutionAuthorizationError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
