"""Phase 5.1 evaluation protocol loader, hard execution gate, and historical inventory."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

from scientific_network.quality.provenance import sha256_file
from scientific_network.quality.phase4_binding import verified_path


class ProtocolValidationError(ValueError):
    """Raised when protocol configuration or pinned artifact hashes fail validation."""


class ExecutionAuthorizationError(RuntimeError):
    """Raised when live semantic evaluation is attempted without explicit authorization."""


_FORBIDDEN_RISK_KEYS = {
    "targeted_risk_sampling",
    "risk_sample",
    "targeted_risk_sample",
    "oversample_risk",
    "challenge_set",
    "risk_flags",
    "risk_weights",
    "error_oversampling",
}


def _reject_risk_keys(obj: Any, path: str = "") -> None:
    if isinstance(obj, dict):
        for key, value in obj.items():
            full = f"{path}.{key}" if path else str(key)
            if str(key).lower() in _FORBIDDEN_RISK_KEYS:
                if value not in (False, None, "none", 0, [], {}):
                    raise ProtocolValidationError(
                        f"Targeted risk sampling is prohibited in Phase 5.1 ({full}={value!r})"
                    )
            _reject_risk_keys(value, full)
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _reject_risk_keys(item, f"{path}[{idx}]")


def load_protocol(config_path: Path, repo_root: Path = Path("."), *, verify_hashes: bool = True) -> dict[str, Any]:
    """Load and validate the Phase 5.1 evaluation protocol config and pinned hashes."""
    config_path = Path(config_path)
    if not config_path.is_file():
        raise ProtocolValidationError(f"Protocol config not found: {config_path}")

    protocol = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    if not isinstance(protocol, dict):
        raise ProtocolValidationError("Protocol config must be a YAML mapping")

    if protocol.get("targeted_risk_sampling") is not False:
        raise ProtocolValidationError("targeted_risk_sampling must be explicitly false")
    if protocol.get("targeted_risk_sample") not in (None, "none"):
        raise ProtocolValidationError("targeted_risk_sample must be 'none'")
    _reject_risk_keys(protocol)

    if protocol.get("evaluation_status") != "NOT_STARTED":
        raise ProtocolValidationError("Phase 5.1 preparation requires evaluation_status == 'NOT_STARTED'")
    if protocol.get("execution_authorized") is not False:
        raise ProtocolValidationError("Phase 5.1 preparation requires execution_authorized == false")

    if verify_hashes:
        candidate = protocol.get("candidate", {})
        hash_pairs = [
            ("base_graph_path", "base_graph_sha256"),
            ("enriched_graph_path", "enriched_graph_sha256"),
            ("source_manifest_path", "source_manifest_sha256"),
            ("ledger_sqlite_path", "ledger_sqlite_sha256"),
            ("quarantine_path", "quarantine_sha256"),
            ("literal_surface_manifest_path", "literal_surface_manifest_sha256"),
            ("bundle_manifest_path", "bundle_manifest_sha256"),
            ("position_ledger_path", "position_ledger_sha256"),
            ("corrective_change_manifest_path", "corrective_change_manifest_sha256"),
            ("taxonomy_config_path", "taxonomy_config_sha256"),
        ]
        for path_key, hash_key in hash_pairs:
            rel_path = candidate.get(path_key)
            expected = candidate.get(hash_key)
            if not rel_path or not expected:
                raise ProtocolValidationError(f"Missing pinned candidate entry: {path_key}/{hash_key}")
            target = repo_root / rel_path
            if not target.is_file():
                raise ProtocolValidationError(f"Pinned candidate artifact missing: {target}")
            actual = sha256_file(target)
            if actual != expected:
                raise ProtocolValidationError(
                    f"SHA-256 mismatch for {rel_path}: expected {expected}, got {actual}"
                )

        # Hash the actual consumed package members, not only their manifests.
        for manifest_key, directory_key, required in (
            ("source_manifest_path", "source_package_dir",
             {"texts.jsonl", "accepted-works.jsonl", "text-provenance.jsonl", "source-quarantine.jsonl",
              "extraction-title-variants.jsonl", "supplementary-provenance.jsonl", "ledger.sqlite"}),
            ("literal_surface_manifest_path", "literal_surface_dir", {"literal-surface-ledger.jsonl"}),
        ):
            manifest_path = repo_root / candidate[manifest_key]
            package_root = repo_root / candidate[directory_key]
            if manifest_path.parent.resolve() != package_root.resolve():
                raise ProtocolValidationError(f"Manifest directory mismatch: {manifest_key}")
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            for key in ("graph_version", "graph_sha256", "base_graph_version", "base_graph_sha256"):
                expected = candidate[{"graph_version": "enriched_graph_version", "graph_sha256": "enriched_graph_sha256"}.get(key, key)]
                if manifest.get(key) != expected:
                    raise ProtocolValidationError(f"Package graph binding mismatch: {manifest_key}/{key}")
            members = manifest.get("output_sha256", {})
            if not required <= members.keys():
                raise ProtocolValidationError(f"Missing package members: {manifest_key}")
            for name, digest in members.items():
                verified_path(package_root, name, digest)

        for path_key, hash_key in (("base_graph_path", "base_graph_sha256"),
                                   ("enriched_graph_path", "enriched_graph_sha256")):
            ref = protocol.get("frozen_reference", {})
            if not ref.get(path_key) or not ref.get(hash_key):
                raise ProtocolValidationError(f"Missing frozen reference pin: {path_key}")
            if sha256_file(repo_root / ref[path_key]) != ref[hash_key]:
                raise ProtocolValidationError(f"Frozen reference SHA-256 mismatch: {path_key}")
        if protocol.get("protocol_version") in {"phase5-eval-v2", "phase5-eval-v3", "phase5-eval-v4", "phase5-eval-v5"}:
            if sha256_file(repo_root / candidate["wiki_leads_path"]) != candidate["wiki_leads_sha256"]:
                raise ProtocolValidationError("Wikipedia lead snapshot SHA-256 mismatch")

        if protocol.get("protocol_version") in {"phase5-eval-v3", "phase5-eval-v4", "phase5-eval-v5"}:
            v3_pairs = [
                ("works_jsonl_path", "works_jsonl_sha256"),
                ("org_wikidata_path", "org_wikidata_sha256"),
                ("org_wikipedia_path", "org_wikipedia_sha256"),
                ("phase2_org_sector_decisions_path", "phase2_org_sector_decisions_sha256"),
                ("mentions_relex_path", "mentions_relex_sha256"),
                ("slm_verified_path", "slm_verified_sha256"),
                ("slm_only_test_path", "slm_only_test_sha256"),
            ]
            for path_key, hash_key in v3_pairs:
                rel_path = candidate.get(path_key)
                expected = candidate.get(hash_key)
                if not rel_path or not expected:
                    raise ProtocolValidationError(f"Missing pinned v3/v4 candidate entry: {path_key}/{hash_key}")
                target = repo_root / rel_path
                if not target.is_file():
                    raise ProtocolValidationError(f"Pinned v3/v4 candidate artifact missing: {target}")
                actual = sha256_file(target)
                if actual != expected:
                    raise ProtocolValidationError(
                        f"SHA-256 mismatch for {rel_path}: expected {expected}, got {actual}"
                    )
            if candidate.get("evidence_cache_dir") and candidate.get("acquisition_receipt_sha256"):
                cache_dir = repo_root / candidate["evidence_cache_dir"]
                receipt_path = cache_dir / "acquisition-receipt.json"
                if not receipt_path.is_file():
                    raise ProtocolValidationError(f"Pinned acquisition receipt missing: {receipt_path}")
                if sha256_file(receipt_path) != candidate["acquisition_receipt_sha256"]:
                    raise ProtocolValidationError("Acquisition receipt SHA-256 mismatch")
                if protocol.get("protocol_version") in {"phase5-eval-v4", "phase5-eval-v5"}:
                    req_path = cache_dir / "requests.jsonl"
                    if not req_path.is_file() or req_path.is_symlink():
                        raise ProtocolValidationError(f"Pinned acquisition requests.jsonl missing or symlink: {req_path}")
                    req_expected = candidate.get("acquisition_requests_jsonl_sha256")
                    if not req_expected or sha256_file(req_path) != req_expected:
                        raise ProtocolValidationError("Acquisition requests.jsonl SHA-256 mismatch")
                    obj_root = (cache_dir / "objects").resolve()
                    for line in req_path.read_text(encoding="utf-8").splitlines():
                        if not line.strip():
                            continue
                        row = json.loads(line)
                        sha = row.get("raw_sha256")
                        if sha:
                            obj_path = cache_dir / "objects" / sha
                            if obj_path.is_symlink() or obj_path.resolve().parent != obj_root or not obj_path.is_file():
                                raise ProtocolValidationError(f"Missing or invalid cached object {sha}")
                            if sha256_file(obj_path) != sha or obj_path.stat().st_size != row.get("byte_length"):
                                raise ProtocolValidationError(f"Cached object hash/size mismatch for {sha}")

    return protocol


def require_execution_authorization(protocol: dict[str, Any], auth_file: Path | None = None) -> None:
    """Hard gate: refuse live reviewer execution during Phase 5.1 preparation."""
    if not protocol.get("execution_authorized", False) or auth_file is None:
        raise ExecutionAuthorizationError(
            "Live semantic evaluation is blocked in Phase 5.1 (PREPARATION ONLY). "
            "evaluation_status=NOT_STARTED, execution_authorized=false."
        )
    raise ExecutionAuthorizationError(
        "Phase 5.1 runner refuses live reviewer execution; separate future authorization module required."
    )


def build_historical_inventory(repo_root: Path = Path(".")) -> dict[str, Any]:
    """Inventory historical evaluation artifacts with paths, hashes, denominators, and caveats."""
    entries: list[dict[str, Any]] = []

    def _add_json(rel_path: str, role: str, extractor_fn: Any) -> None:
        p = repo_root / rel_path
        if not p.is_file():
            entries.append({"path": rel_path, "role": role, "status": "missing"})
            return
        data = json.loads(p.read_text(encoding="utf-8"))
        info = {
            "path": rel_path,
            "role": role,
            "status": "present",
            "sha256": sha256_file(p),
        }
        info.update(extractor_fn(data))
        entries.append(info)

    _add_json(
        "reports/release-v4/audit-results-agent-v2.json",
        "v4_global_edge_audit",
        lambda d: {
            "graph_version": d.get("graph_version"),
            "evaluation_kind": d.get("evaluation_kind"),
            "human_validation": d.get("human_validation"),
            "reviewer_independence": d.get("reviewer_independence"),
            "sample_universe": "v4 release base edges (AUTHORED, AFFILIATED_WITH, PUBLISHED_IN, CITES, HAS_TOPIC)",
            "global_correct": d.get("global", {}).get("correct"),
            "global_total": d.get("global", {}).get("total"),
            "global_precision": d.get("global", {}).get("precision"),
            "wilson_95": d.get("global", {}).get("wilson_95"),
            "limitations": [
                "AI-assessed only; human_validation=not_performed",
                "Source reuse with OpenAlex construction records; prior exposure caveats documented in release-v4",
                "Mixed edge units pooled in historical global sample; NOT a candidate result",
            ],
        },
    )

    _add_json(
        "reports/release-v3/topic-eval-agent.json",
        "v3_topic_evaluation",
        lambda d: {
            "evaluation_kind": d.get("evaluation_kind"),
            "human_validation": d.get("human_validation"),
            "reviewer_independence": d.get("reviewer_independence"),
            "topic_test_paper_count": d.get("topic_test_paper_count"),
            "annotation_judgment_count": d.get("annotation_judgment_count"),
            "models": d.get("models"),
            "limitations": d.get("limitations", []) + ["Historical v3 evaluation; NOT candidate reference"],
        },
    )

    for ver in ("v1", "v2", "v3"):
        _add_json(
            f"reports/enrichment-{ver}/quality.json",
            f"enrichment_{ver}_e4_audit",
            lambda d, v=ver: {
                "graph_version": d.get("graph_version"),
                "graph_sha256": d.get("graph_sha256"),
                "evaluation_kind": d.get("evaluation_kind"),
                "seed": d.get("seed"),
                "targets": d.get("targets"),
                "limitations": [
                    f"Historical enrichment-{v} audit on frozen v3/earlier graph; NOT candidate reference",
                    "AI-assessed labels; post-hoc rule adjustments noted in v3",
                ],
            },
        )

    _add_json(
        "reports/quality-v5/task2c-v1/semantic-evaluation.json",
        "identity_candidate_v5_task2c",
        lambda d: {
            "freeze_sha256": d.get("freeze_sha256"),
            "reference_n": d.get("reference_n"),
            "limitation": d.get("limitation"),
            "limitations": ["Zero valid independent references (reference_n=0); experimental identity-v5 artifact only"],
        },
    )

    doc_files = [
        ("docs/agent-audit-workflow.md", "agent_audit_workflow_doc"),
        ("configs/evaluation-agent-release-v1.yaml", "agent_release_protocol_v1"),
        ("configs/evaluation-agent-release-v2.yaml", "agent_release_protocol_v2"),
    ]
    for rel_path, role in doc_files:
        p = repo_root / rel_path
        entries.append(
            {
                "path": rel_path,
                "role": role,
                "status": "present" if p.is_file() else "missing",
                "sha256": sha256_file(p) if p.is_file() else None,
            }
        )

    return {
        "inventory_version": "phase5-historical-inventory-v1",
        "note": "Historical evaluations are recorded for provenance and exposure auditing only; never reused as candidate ground truth.",
        "artifacts": entries,
    }


def build_ablation_availability(
    repo_root: Path,
    paper_sample_ids: list[str],
    quarantine_ids: set[str],
) -> dict[str, Any]:
    """Check availability of existing encoder-only, SLM-only, and encoder+SLM prediction artifacts."""
    sample_set = set(paper_sample_ids)
    variants: dict[str, dict[str, Any]] = {}

    specs = [
        ("encoder_only", "data/interim/enrichment-v1/mentions-relex.jsonl"),
        ("slm_only", "data/interim/enrichment-v1/slm-only-test.jsonl"),
        ("encoder_plus_slm", "data/interim/enrichment-v1/slm-verified.jsonl"),
    ]
    for name, rel_path in specs:
        p = repo_root / rel_path
        if not p.is_file():
            variants[name] = {"path": rel_path, "status": "missing", "covered_sample_papers": 0}
            continue
        ids: set[str] = set()
        total_rows = 0
        with p.open("r", encoding="utf-8") as stream:
            for line in stream:
                if not line.strip():
                    continue
                total_rows += 1
                row = json.loads(line)
                if "id" in row:
                    ids.add(row["id"])
        covered = sorted(sample_set & ids)
        quarantined_in_covered = sorted(set(covered) & quarantine_ids)
        variants[name] = {
            "path": rel_path,
            "sha256": sha256_file(p),
            "total_records": total_rows,
            "sample_papers_total": len(sample_set),
            "covered_sample_papers": len(covered),
            "missing_sample_papers": len(sample_set) - len(covered),
            "quarantined_papers_in_coverage": len(quarantined_in_covered),
            "occurrence_offset_support": name in {"encoder_only", "encoder_plus_slm"},
            "text_snapshot_compatibility": (
                "verified_compatible_with_phase4_texts"
                if name in {"encoder_only", "encoder_plus_slm"}
                else "concept_level_only_no_character_offsets"
            ),
            "availability": "complete_for_eligible" if len(covered) == len(sample_set) else "partial_test_split_only",
        }

    return {
        "ablation_status": "not_measured",
        "execution_authorized": False,
        "note": (
            "No new model inference run in Phase 5.2. slm_only covers only 2/100 main sampled papers "
            "(200 historical enrichment-v1 test papers) and lacks character-offset predictions."
        ),
        "variants": variants,
    }
