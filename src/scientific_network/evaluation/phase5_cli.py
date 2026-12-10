"""Preparation-only CLI for Phase 5.1 systematic data quality evaluation."""

from __future__ import annotations

import argparse
import ast
import importlib.util
import json
import os
import sys
from pathlib import Path
from typing import Any

from scientific_network.evaluation.phase5_contracts import (
    ResolvedRunBinding,
    resolve_run_binding,
    validate_adjudication_records,
    validate_paper_reference_annotations,
    validate_reviewer_independence,
    validate_verdict_provenance,
)
from scientific_network.evaluation.phase5_evidence import acquire_independent_evidence
from scientific_network.evaluation.phase5_metrics import (
    _is_valid_sha256,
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


_PHASE5_ENTRY_MODULES = (
    "scientific_network.evaluation.phase5_cli",
    "scientific_network.evaluation.phase5_protocol",
    "scientific_network.evaluation.phase5_scorecard",
    "scientific_network.evaluation.phase5_sampling",
    "scientific_network.evaluation.phase5_packets",
    "scientific_network.evaluation.phase5_evidence",
    "scientific_network.evaluation.phase5_metrics",
    "scientific_network.evaluation.phase5_contracts",
)
_REQUIRED_REPORT_OUTPUTS = frozenset({
    "scorecard.json",
    "sample-manifest.json",
    "historical-inventory.json",
    "ablation-availability.json",
    "source-availability.json",
})


def _expected_e4_extension_config(protocol: dict[str, Any]) -> Path:
    cand = protocol.get("candidate", {})
    pver = protocol.get("protocol_version")
    if pver in {"phase5-eval-v4", "phase5-eval-v5"}:
        default = "configs/evaluation-phase5-e4-extension-v4.yaml" if pver == "phase5-eval-v5" else "configs/evaluation-phase5-e4-extension-v3.yaml"
        return Path(cand.get("e4_extension_config_path", default))
    if pver == "phase5-eval-v3":
        return Path("configs/evaluation-phase5-e4-extension-v2.yaml")
    return Path("configs/evaluation-phase5-e4-extension-v1.yaml")


def _expected_provenance_config_paths(config_arg: str, protocol: dict[str, Any]) -> list[str]:
    cand = protocol.get("candidate", {})
    paths = [
        Path(config_arg).as_posix(),
        _expected_e4_extension_config(protocol).as_posix(),
        Path(cand["taxonomy_config_path"]).as_posix(),
    ]
    return sorted(set(paths))


def _expected_candidate_inputs_sha256(protocol: dict[str, Any]) -> dict[str, str]:
    cand = protocol["candidate"]
    out = {
        "base_graph": cand["base_graph_sha256"],
        "enriched_graph": cand["enriched_graph_sha256"],
        "source_manifest": cand["source_manifest_sha256"],
        "literal_surface_manifest": cand["literal_surface_manifest_sha256"],
        "bundle_manifest": cand["bundle_manifest_sha256"],
        "position_ledger": cand["position_ledger_sha256"],
        "quarantine": cand["quarantine_sha256"],
        "taxonomy_config": cand["taxonomy_config_sha256"],
    }
    for key in (
        "wiki_leads",
        "works_jsonl",
        "org_wikidata",
        "org_wikipedia",
        "phase2_org_sector_decisions",
        "mentions_relex",
        "slm_verified",
        "slm_only_test",
        "acquisition_receipt",
        "acquisition_requests_jsonl",
    ):
        sha_key = f"{key}_sha256"
        if cand.get(sha_key):
            out[key] = cand[sha_key]
    return out


def _expected_source_modules(repo_root: Path) -> set[str]:
    """Compute exact expected source module set by walking AST imports from Phase 5 entry modules."""
    source_root = (repo_root / "src").resolve()
    namespace = "scientific_network"
    pending = list(_PHASE5_ENTRY_MODULES)
    seen: set[str] = set()
    modules: set[str] = set()
    for mod in _PHASE5_ENTRY_MODULES:
        mod_file = source_root.joinpath(*mod.split(".")).with_suffix(".py")
        if mod_file.is_symlink() or not mod_file.is_file():
            raise ValueError(f"Missing or symlinked required Phase 5 entry module: {mod_file}")
    while pending:
        module = pending.pop()
        if module in seen or not (module == namespace or module.startswith(namespace + ".")):
            continue
        seen.add(module)
        location = source_root.joinpath(*module.split("."))
        module_file = location.with_suffix(".py")
        path = module_file if module_file.is_file() else location / "__init__.py"
        if not path.is_file():
            continue
        modules.add(Path("src", path.relative_to(source_root)).as_posix())
        parent = module.rpartition(".")[0]
        if parent:
            pending.append(parent)
        package = module if path.name == "__init__.py" else parent
        for statement in ast.walk(ast.parse(path.read_bytes())):
            if isinstance(statement, ast.Import):
                pending.extend(name.name for name in statement.names)
            if isinstance(statement, ast.ImportFrom):
                target = ("." * statement.level) + (statement.module or "")
                if statement.level:
                    target = importlib.util.resolve_name(target, package)
                pending.append(target)
                pending.extend(f"{target}.{name.name}" for name in statement.names)
    return modules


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
    e4_cfg = _expected_e4_extension_config(protocol)
    prov = execution_receipt(
        *_PHASE5_ENTRY_MODULES,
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

    candidate_inputs_sha256 = _expected_candidate_inputs_sha256(protocol)

    is_v2_manifest = protocol.get("protocol_version") in {"phase5-eval-v4", "phase5-eval-v5"}
    artifact_manifest = {
        "manifest_version": "phase5-artifact-manifest-v2" if is_v2_manifest else "phase5-artifact-manifest-v1",
        "protocol_version": protocol.get("protocol_version"),
        "config_path": args.config,
        "config_sha256": sha256_file(config_path),
        "evaluation_status": "NOT_STARTED",
        "real_review_labels": 0,
        "real_semantic_metrics": "not_measured",
        "targeted_risk_sample": "none",
        "pilot_status": "NOT_RUN",
        "sample_freeze_sha256": local_hashes.get("frozen-sample-ids.json"),
        "candidate_inputs_sha256": candidate_inputs_sha256,
        "report_outputs_sha256": report_hashes,
        "local_restricted_outputs_sha256": local_hashes,
        "provenance": prov,
    }
    _write_json(report_out / "artifact-manifest.json", artifact_manifest)
    return 0


def _require_nonempty_hash_map(obj: Any, name: str) -> dict[str, str]:
    if not isinstance(obj, dict) or not obj:
        raise ValueError(f"Missing or empty required hash map in artifact-manifest.json: {name}")
    for k, v in obj.items():
        if not isinstance(k, str) or not k.strip() or not _is_valid_sha256(v):
            raise ValueError(f"Invalid digest entry in {name}: {k!r}")
    return obj


def cmd_validate(args: argparse.Namespace) -> int:
    """Validate artifact-manifest.json consistency against protocol, inputs, outputs, and code.

    Manifest integrity is consistency checking, not a cryptographic signature.
    """
    repo_root = Path(args.repo_root).resolve()
    config_path = repo_root / args.config
    protocol = load_protocol(config_path, repo_root=repo_root, verify_hashes=True)
    local_out = repo_root / args.local_output
    report_out = repo_root / args.report_output
    mode = getattr(args, "mode", "strict")

    manifest_path = report_out / "artifact-manifest.json"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise ValueError(f"Missing or symlinked artifact-manifest.json: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("artifact-manifest.json must be a JSON object")

    report_outputs_map = _require_nonempty_hash_map(manifest.get("report_outputs_sha256"), "report_outputs_sha256")
    local_outputs_map = _require_nonempty_hash_map(
        manifest.get("local_restricted_outputs_sha256"), "local_restricted_outputs_sha256"
    )

    if mode == "strict":
        man_ver = manifest.get("manifest_version")
        if not isinstance(man_ver, str) or not man_ver.strip():
            raise ValueError("Missing or invalid manifest_version in artifact-manifest.json")
        if protocol.get("protocol_version") in {"phase5-eval-v4", "phase5-eval-v5"} and man_ver != "phase5-artifact-manifest-v2":
            raise ValueError(f"Unexpected manifest_version for strict validation: {man_ver!r}")

        pver = manifest.get("protocol_version")
        if not isinstance(pver, str) or not pver.strip() or pver != protocol.get("protocol_version"):
            raise ValueError(
                f"Protocol version mismatch or missing: manifest={pver!r} != config={protocol.get('protocol_version')!r}"
            )

        cfg_rel_str = manifest.get("config_path")
        if not isinstance(cfg_rel_str, str) or not cfg_rel_str.strip():
            raise ValueError("Missing or invalid config_path in artifact-manifest.json")
        if (repo_root / cfg_rel_str).resolve() != config_path.resolve():
            raise ValueError(f"Config path mismatch: manifest={cfg_rel_str!r} != {args.config!r}")

        cfg_sha = manifest.get("config_sha256")
        if not _is_valid_sha256(cfg_sha) or cfg_sha != sha256_file(config_path):
            raise ValueError("Missing or mismatched config_sha256 in artifact-manifest.json")

        cand_inputs = _require_nonempty_hash_map(manifest.get("candidate_inputs_sha256"), "candidate_inputs_sha256")
        expected_cand_inputs = _expected_candidate_inputs_sha256(protocol)
        if cand_inputs != expected_cand_inputs:
            raise ValueError(
                "candidate_inputs_sha256 mismatch against protocol config: "
                f"missing={sorted(set(expected_cand_inputs) - set(cand_inputs))}, "
                f"extra={sorted(set(cand_inputs) - set(expected_cand_inputs))}"
            )

        freeze_sha = manifest.get("sample_freeze_sha256")
        freeze_path = local_out / "frozen-sample-ids.json"
        if freeze_path.is_symlink() or not freeze_path.is_file():
            raise ValueError(f"Missing or symlinked frozen-sample-ids.json: {freeze_path}")
        actual_freeze_sha = sha256_file(freeze_path)
        if not _is_valid_sha256(freeze_sha) or freeze_sha != actual_freeze_sha:
            raise ValueError("Missing or mismatched sample_freeze_sha256 against frozen-sample-ids.json")
        if local_outputs_map.get("frozen-sample-ids.json") != freeze_sha:
            raise ValueError("sample_freeze_sha256 does not match local_restricted_outputs_sha256['frozen-sample-ids.json']")

        prov = manifest.get("provenance")
        if not isinstance(prov, dict) or not prov:
            raise ValueError("Missing or invalid provenance in artifact-manifest.json")

        src_mods = _require_nonempty_hash_map(prov.get("source_modules_sha256"), "provenance.source_modules_sha256")
        expected_mods = _expected_source_modules(repo_root)
        if set(src_mods) != expected_mods:
            raise ValueError(
                "Source module key coverage mismatch in artifact-manifest.json: "
                f"missing={sorted(expected_mods - set(src_mods))}, extra={sorted(set(src_mods) - expected_mods)}"
            )
        for mod_rel, expected_sha in src_mods.items():
            mod_path = (repo_root / mod_rel).resolve()
            if repo_root not in mod_path.parents or mod_path.is_symlink() or not mod_path.is_file():
                raise ValueError(f"Invalid or missing source module in manifest: {mod_rel}")
            actual_sha = sha256_file(mod_path)
            if actual_sha != expected_sha:
                raise ValueError(f"Source module hash mismatch for {mod_rel}: {actual_sha} != {expected_sha}")

        cfgs_map = _require_nonempty_hash_map(prov.get("configs_sha256"), "provenance.configs_sha256")
        expected_cfgs = set(_expected_provenance_config_paths(args.config, protocol))
        actual_cfgs = {Path(k).as_posix(): v for k, v in cfgs_map.items()}
        if set(actual_cfgs) != expected_cfgs:
            raise ValueError(
                "Config provenance key coverage mismatch in artifact-manifest.json: "
                f"missing={sorted(expected_cfgs - set(actual_cfgs))}, extra={sorted(set(actual_cfgs) - expected_cfgs)}"
            )
        for cfg_rel, expected_sha in actual_cfgs.items():
            cfg_p = (repo_root / cfg_rel).resolve()
            if repo_root not in cfg_p.parents or cfg_p.is_symlink() or not cfg_p.is_file():
                raise ValueError(f"Invalid or missing config in manifest: {cfg_rel}")
            actual_sha = sha256_file(cfg_p)
            if actual_sha != expected_sha:
                raise ValueError(f"Config hash mismatch for {cfg_rel}: {actual_sha} != {expected_sha}")

        lock_expected = prov.get("dependency_lock_sha256")
        lock_p = repo_root / "uv.lock"
        if not _is_valid_sha256(lock_expected) or lock_p.is_symlink() or not lock_p.is_file() or sha256_file(lock_p) != lock_expected:
            raise ValueError("Missing or mismatched uv.lock SHA-256 against artifact-manifest.json")

        if not _REQUIRED_REPORT_OUTPUTS <= set(report_outputs_map):
            raise ValueError(f"Missing required report outputs in manifest: {sorted(_REQUIRED_REPORT_OUTPUTS - set(report_outputs_map))}")

    expected_reports = set(report_outputs_map)
    actual_reports = {
        p.name for p in report_out.iterdir()
        if p.is_file() and p.suffix == ".json" and p.name != "artifact-manifest.json"
        and not p.name.startswith("synthetic-")
    }
    if mode == "strict" and actual_reports != expected_reports:
        raise ValueError(f"Report JSON file set mismatch: expected={sorted(expected_reports)}, actual={sorted(actual_reports)}")

    for name, expected in report_outputs_map.items():
        rp = report_out / name
        if rp.is_symlink() or not rp.is_file():
            raise ValueError(f"Missing or symlinked report output: {rp}")
        actual = sha256_file(rp)
        if actual != expected:
            raise ValueError(f"Report output mismatch for {name}: {actual} != {expected}")

    local_resolved = local_out.resolve()
    for rel, expected in local_outputs_map.items():
        lp = local_out / rel
        if lp.is_symlink() or local_resolved not in lp.resolve().parents or not lp.is_file():
            raise ValueError(f"Invalid, missing, or symlinked local restricted output: {rel}")
        actual = sha256_file(lp)
        if actual != expected:
            raise ValueError(f"Local restricted output mismatch for {rel}: {actual} != {expected}")

    # Verify permissions on local restricted output (0700 on all dirs, 0600 on all files)
    if local_out.is_symlink() or (local_out.stat().st_mode & 0o777) != 0o700:
        raise ValueError(f"Expected non-symlink mode 0700 on {local_out}")
    for p in local_out.rglob("*"):
        if p.is_symlink():
            raise ValueError(f"Symlink not permitted in local output: {p}")
        if p.is_dir() and (p.stat().st_mode & 0o777) != 0o700:
            raise ValueError(f"Expected mode 0700 on directory {p}")
        if p.is_file() and (p.stat().st_mode & 0o777) != 0o600:
            raise ValueError(f"Expected mode 0600 on file {p}")
    if protocol["evaluation_status"] != "NOT_STARTED":
        raise ValueError("Unexpected evaluation_status")
    expected_statuses = {
        "evaluation_status": "NOT_STARTED",
        "real_review_labels": 0,
        "real_semantic_metrics": "not_measured",
        "targeted_risk_sample": "none",
        "pilot_status": "NOT_RUN",
    }
    for key, expected in expected_statuses.items():
        if manifest.get(key) != expected:
            raise ValueError(f"Unexpected artifact status: {key}")
    for rname in ("scorecard.json", "sample-manifest.json"):
        rdata = json.loads((report_out / rname).read_text(encoding="utf-8"))
        for key, expected in expected_statuses.items():
            if rdata.get(key) != expected:
                raise ValueError(f"Unexpected status {key} in {rname}: {rdata.get(key)!r}")
    actual_local = {str(p.relative_to(local_out)) for p in local_out.rglob("*") if p.is_file()}
    if actual_local != set(local_outputs_map):
        raise ValueError("Unmanifested or missing local artifact files")
    if mode == "historical":
        print(
            json.dumps(
                {
                    "validation_mode": "historical_inspection_only",
                    "strict_executable_verification": False,
                    "report_output": str(report_out),
                },
                sort_keys=True,
            )
        )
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
        strict=not bool(getattr(args, "legacy_compat", False)),
    )
    result["is_synthetic"] = True
    _write_json(Path(args.output), result)
    return 0


def _resolve_cli_run_binding(args: argparse.Namespace) -> tuple[ResolvedRunBinding | None, str | None]:
    cfg = getattr(args, "config", None)
    samp = getattr(args, "sample_manifest", None)
    ev = getattr(args, "evidence_manifest", None)
    pa = getattr(args, "prompt_a", None) or getattr(args, "prompt", None)
    pb = getattr(args, "prompt_b", None)
    padj = getattr(args, "adjudicator_prompt", None)
    art = getattr(args, "artifact_manifest", None)
    if not (cfg and samp and ev and pa):
        return None, "missing_trusted_run_binding"
    try:
        rb = resolve_run_binding(
            config_path=Path(cfg),
            sample_manifest_path=Path(samp),
            evidence_manifest_path=Path(ev),
            prompt_a_path=Path(pa),
            prompt_b_path=Path(pb) if pb else None,
            adjudicator_prompt_path=Path(padj) if padj else None,
            artifact_manifest_path=Path(art) if art else None,
        )
        return rb, None
    except Exception as exc:
        return None, f"invalid_run_binding:{exc}"


def cmd_import_validated_labels(args: argparse.Namespace) -> int:
    packets = [json.loads(line) for line in Path(args.packets).read_text(encoding="utf-8").splitlines() if line.strip()]
    verdicts = [json.loads(line) for line in Path(args.verdicts).read_text(encoding="utf-8").splitlines() if line.strip()]
    strict = not bool(getattr(args, "diagnostic_metadata_only", False))
    run_binding, rb_err = _resolve_cli_run_binding(args)
    if strict and run_binding is None:
        _write_json(
            Path(args.output),
            {
                "status": "rejected_missing_or_invalid_run_binding",
                "validation_mode": "strict_run_bound",
                "error": rb_err,
            },
        )
        return 2
    val = validate_verdict_records(packets, verdicts, require_complete=True, strict=strict, run_binding=run_binding)
    prov = validate_verdict_provenance(
        verdicts,
        run_binding=run_binding,
        strict=strict,
        expected_prompt_sha256=getattr(args, "expected_prompt_sha256", None),
        expected_config_sha256=getattr(args, "expected_config_sha256", None),
        expected_sample_manifest_sha256=getattr(args, "expected_sample_manifest_sha256", None),
        expected_evidence_manifest_sha256=getattr(args, "expected_evidence_manifest_sha256", None),
    )
    ok = val["is_complete"] and prov["valid"]
    if not ok:
        _write_json(
            Path(args.output),
            {"status": "rejected_incomplete_or_invalid", "validation": val, "provenance": prov},
        )
        return 2
    _write_json(
        Path(args.output),
        {
            "status": "validated" if strict else "diagnostic_metadata_only_not_protocol_bound",
            "planned_n": val["planned_n"],
            "received_n": val["received_n"],
            "provenance": prov,
        },
    )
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
    strict = not bool(getattr(args, "legacy_compat", False))
    ent_res = score_weighted_paper_entities(
        fixture["design_rows"],
        fixture["gold_entities"],
        fixture["pred_entities"],
        fixture["texts_by_paper"],
        mode=fixture.get("mode", "occurrence_exact"),
        strict=strict,
    )
    top_res = score_weighted_paper_topics(
        fixture["design_rows"],
        fixture["gold_topics"],
        fixture["pred_topics"],
        fixture["taxonomy_leaf_ids"],
        strict=strict,
        texts_by_paper=fixture.get("texts_by_paper"),
    )
    out = {"is_synthetic": True, "entities": ent_res, "topics": top_res}
    _write_json(Path(args.output), out)
    return 0


def cmd_validate_verdicts(args: argparse.Namespace) -> int:
    packets = [json.loads(l) for l in Path(args.packets).read_text(encoding="utf-8").splitlines() if l.strip()]
    verdicts_a = [json.loads(l) for l in Path(args.verdicts_a).read_text(encoding="utf-8").splitlines() if l.strip()]
    strict = not bool(getattr(args, "diagnostic_metadata_only", False))
    run_binding, rb_err = _resolve_cli_run_binding(args)
    if strict and run_binding is None:
        _write_json(
            Path(args.output),
            {
                "valid": False,
                "validation_mode": "strict_run_bound",
                "error": rb_err,
            },
        )
        return 2
    val_a = validate_verdict_records(
        packets, verdicts_a, require_complete=True, strict=strict, run_binding=run_binding, reviewer_role="a"
    )
    prov_a = validate_verdict_provenance(
        verdicts_a,
        run_binding=run_binding,
        reviewer_role="a",
        strict=strict,
        expected_prompt_sha256=getattr(args, "expected_prompt_sha256", None),
        expected_config_sha256=getattr(args, "expected_config_sha256", None),
        expected_sample_manifest_sha256=getattr(args, "expected_sample_manifest_sha256", None),
        expected_evidence_manifest_sha256=getattr(args, "expected_evidence_manifest_sha256", None),
    )
    res: dict[str, Any] = {
        "validation_mode": "strict_run_bound" if strict else "diagnostic_metadata_only",
        "reviewer_a": {"is_complete": val_a["is_complete"], "errors": val_a["errors"], "provenance": prov_a},
    }
    ok = val_a["is_complete"] and prov_a["valid"]
    if args.verdicts_b:
        verdicts_b = [json.loads(l) for l in Path(args.verdicts_b).read_text(encoding="utf-8").splitlines() if l.strip()]
        val_b = validate_verdict_records(
            packets, verdicts_b, require_complete=True, strict=strict, run_binding=run_binding, reviewer_role="b"
        )
        indep = validate_reviewer_independence(
            verdicts_a,
            verdicts_b,
            require_distinct_model_families=True,
            run_binding=run_binding,
            strict=strict,
            expected_prompt_sha256=getattr(args, "expected_prompt_sha256", None),
            expected_config_sha256=getattr(args, "expected_config_sha256", None),
            expected_sample_manifest_sha256=getattr(args, "expected_sample_manifest_sha256", None),
            expected_evidence_manifest_sha256=getattr(args, "expected_evidence_manifest_sha256", None),
        )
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
    strict = not bool(getattr(args, "diagnostic_metadata_only", False))
    run_binding, rb_err = _resolve_cli_run_binding(args)
    if strict and run_binding is None:
        _write_json(
            Path(args.output),
            {
                "valid": False,
                "is_complete": False,
                "validation_mode": "strict_run_bound",
                "error": rb_err,
            },
        )
        return 2
    res = validate_adjudication_records(
        packets,
        verdicts_a,
        verdicts_b,
        adjs,
        require_distinct_model_families=True,
        run_binding=run_binding,
        strict=strict,
        expected_prompt_sha256=getattr(args, "expected_prompt_sha256", None),
        expected_config_sha256=getattr(args, "expected_config_sha256", None),
        expected_sample_manifest_sha256=getattr(args, "expected_sample_manifest_sha256", None),
        expected_evidence_manifest_sha256=getattr(args, "expected_evidence_manifest_sha256", None),
    )
    _write_json(Path(args.output), res)
    return 0 if res["valid"] else 2


def cmd_validate_paper_references(args: argparse.Namespace) -> int:
    blind = [json.loads(l) for l in Path(args.packets).read_text(encoding="utf-8").splitlines() if l.strip()]
    anns = [json.loads(l) for l in Path(args.annotations).read_text(encoding="utf-8").splitlines() if l.strip()]
    leaf_ids = [t["id"] for t in blind[0]["taxonomy_leaves"]] if blind else []
    parent_ids = [t["id"] for t in blind[0]["taxonomy_parents"]] if blind else []
    res = validate_paper_reference_annotations(
        blind,
        anns,
        leaf_ids,
        parent_ids,
        expected_sample_manifest_sha256=getattr(args, "expected_sample_manifest_sha256", None),
    )
    _write_json(Path(args.output), res)
    return 0 if (res["valid"] and res["is_complete"]) else 2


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

    p_val = sub.add_parser("validate", help="Validate generated Phase 5 artifacts and hashes")
    p_val.add_argument("--config", required=True)
    p_val.add_argument("--local-output", required=True)
    p_val.add_argument("--report-output", required=True)
    p_val.add_argument("--mode", choices=("strict", "historical"), default="strict")
    p_val.set_defaults(func=cmd_validate)

    p_syn = sub.add_parser("score-synthetic", help="Score a purely synthetic fixture")
    p_syn.add_argument("--fixture", required=True)
    p_syn.add_argument("--output", required=True)
    p_syn.add_argument("--legacy-compat", action="store_true", help="Allow legacy v1/v3 synthetic fixtures")
    p_syn.set_defaults(func=cmd_score_synthetic)

    p_imp = sub.add_parser("import-validated-labels", help="Validate future reviewer verdict JSONL against packets")
    p_imp.add_argument("--packets", required=True)
    p_imp.add_argument("--verdicts", required=True)
    p_imp.add_argument("--output", required=True)
    p_imp.add_argument("--config", default=None)
    p_imp.add_argument("--sample-manifest", default=None)
    p_imp.add_argument("--evidence-manifest", default=None)
    p_imp.add_argument("--prompt", "--prompt-a", dest="prompt_a", default=None)
    p_imp.add_argument("--artifact-manifest", default=None)
    p_imp.add_argument("--diagnostic-metadata-only", action="store_true")
    p_imp.add_argument("--expected-prompt-sha256", default=None)
    p_imp.add_argument("--expected-config-sha256", default=None)
    p_imp.add_argument("--expected-sample-manifest-sha256", default=None)
    p_imp.add_argument("--expected-evidence-manifest-sha256", default=None)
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
    p_psyn.add_argument("--legacy-compat", action="store_true", help="Allow legacy v3 paper synthetic fixtures")
    p_psyn.set_defaults(func=cmd_score_paper_synthetic)

    p_vv = sub.add_parser("validate-verdicts", help="Validate A/B reviewer verdict contracts and independence")
    p_vv.add_argument("--packets", required=True)
    p_vv.add_argument("--verdicts-a", required=True)
    p_vv.add_argument("--verdicts-b", default=None)
    p_vv.add_argument("--output", required=True)
    p_vv.add_argument("--config", default=None)
    p_vv.add_argument("--sample-manifest", default=None)
    p_vv.add_argument("--evidence-manifest", default=None)
    p_vv.add_argument("--prompt-a", default=None)
    p_vv.add_argument("--prompt-b", default=None)
    p_vv.add_argument("--artifact-manifest", default=None)
    p_vv.add_argument("--diagnostic-metadata-only", action="store_true")
    p_vv.add_argument("--expected-prompt-sha256", default=None)
    p_vv.add_argument("--expected-config-sha256", default=None)
    p_vv.add_argument("--expected-sample-manifest-sha256", default=None)
    p_vv.add_argument("--expected-evidence-manifest-sha256", default=None)
    p_vv.set_defaults(func=cmd_validate_verdicts)

    p_va = sub.add_parser("validate-adjudications", help="Validate adjudication records against A/B disagreements")
    p_va.add_argument("--packets", required=True)
    p_va.add_argument("--verdicts-a", required=True)
    p_va.add_argument("--verdicts-b", required=True)
    p_va.add_argument("--adjudications", required=True)
    p_va.add_argument("--output", required=True)
    p_va.add_argument("--config", default=None)
    p_va.add_argument("--sample-manifest", default=None)
    p_va.add_argument("--evidence-manifest", default=None)
    p_va.add_argument("--prompt-a", default=None)
    p_va.add_argument("--prompt-b", default=None)
    p_va.add_argument("--adjudicator-prompt", default=None)
    p_va.add_argument("--artifact-manifest", default=None)
    p_va.add_argument("--diagnostic-metadata-only", action="store_true")
    p_va.add_argument("--expected-prompt-sha256", default=None)
    p_va.add_argument("--expected-config-sha256", default=None)
    p_va.add_argument("--expected-sample-manifest-sha256", default=None)
    p_va.add_argument("--expected-evidence-manifest-sha256", default=None)
    p_va.set_defaults(func=cmd_validate_adjudications)

    p_vp = sub.add_parser("validate-paper-references", help="Validate paper reference annotations against blind packets")
    p_vp.add_argument("--packets", required=True)
    p_vp.add_argument("--annotations", required=True)
    p_vp.add_argument("--output", required=True)
    p_vp.add_argument("--expected-sample-manifest-sha256", default=None)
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
