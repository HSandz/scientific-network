"""CLI entrypoint for Phase 5.6 fault-tolerant 15-slot parallel evaluation runner."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from scientific_network.evaluation.phase5_parallel import (
    ParallelRunDB,
    ParallelScheduler,
    REVIEWER_FAMILIES,
    SchedulerOptions,
    check_provider_isolation_capability,
    export_majority,
    get_run_status,
    load_parallel_config,
    prepare_main_run,
    probe_provider_quota,
    rebind_untouched_prepared_run,
    reconcile_run,
    scan_cli_sessions,
    validate_run,
    verify_run_integrity,
)
from scientific_network.quality.provenance import sha256_file


def _resolve_run_dir(repo_root: Path, config_path: Path, run_dir_arg: str | None) -> Path:
    if run_dir_arg:
        p = Path(run_dir_arg)
        return p if p.is_absolute() else (repo_root / p).resolve()
    cfg = load_parallel_config(config_path if config_path.is_absolute() else (repo_root / config_path))
    return (repo_root / cfg["default_run_dir"]).resolve()


def cmd_prepare_main(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo_root).resolve()
    config_path = Path(args.config)
    run_dir = _resolve_run_dir(repo_root, config_path, args.run_dir)
    res = prepare_main_run(repo_root=repo_root, config_path=config_path, run_dir=run_dir)
    print(json.dumps(res, indent=2, sort_keys=True))
    return 0


def cmd_check_sessions(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo_root).resolve()
    ignored = set(args.ignore_external_pid or [])
    owned: dict[tuple[int, int], dict[str, Any]] = {}
    if args.run_dir:
        run_dir = (repo_root / args.run_dir).resolve()
        db_path = run_dir / "state.sqlite"
        if db_path.is_file():
            manifest = json.loads((run_dir / "run-manifest.json").read_text(encoding="utf-8"))
            db = ParallelRunDB(db_path, read_only=True)
            try:
                owned = db.list_active_worker_slots(manifest["run_id"])
            finally:
                db.close()

    inv = scan_cli_sessions(
        owned_workers=owned,
        ignore_external_pids=ignored,
        target_slots_per_provider=args.target_slots,
    )
    print(json.dumps(inv, indent=2, sort_keys=True))
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo_root).resolve()
    run_dir = _resolve_run_dir(repo_root, Path(args.config), args.run_dir)
    ignored = set(args.ignore_external_pid or [])
    st = get_run_status(run_dir=run_dir, ignore_external_pids=ignored)
    print(json.dumps(st, indent=2, sort_keys=True))
    return 0


def _verify_run_manifest_hashes(repo_root: Path, run_dir: Path) -> dict[str, Any]:
    integrity = verify_run_integrity(
        run_dir=run_dir,
        repo_root=repo_root,
        check_packets=True,
        check_results=True,
        check_v5_files=True,
        check_source_hashes=True,
    )
    if not integrity["valid"]:
        raise ValueError(f"Run integrity verification failed: {integrity['errors']}")
    return json.loads((run_dir / "run-manifest.json").read_text(encoding="utf-8"))


def _build_scheduler_options(
    args: argparse.Namespace,
    repo_root: Path,
    run_dir: Path,
    manifest: dict[str, Any],
    *,
    resume: bool = False,
) -> SchedulerOptions:
    cfg = load_parallel_config(repo_root / manifest["config_path"])
    sched_cfg = cfg["scheduling"]
    retry_cfg = cfg["retry_and_failure"]
    ramp_schedule = list(sched_cfg["optional_ramp_schedule"]) if args.ramp else None
    return SchedulerOptions(
        run_dir=run_dir,
        repo_root=repo_root,
        execute_main_benchmark=bool(args.execute_main_benchmark),
        confirm_run_id=args.confirm_run_id or "",
        target_slots_per_provider=args.target_slots,
        ramp_schedule=ramp_schedule,
        ignore_external_pids=set(args.ignore_external_pid or []),
        invocation_timeout_seconds=float(sched_cfg["invocation_timeout_seconds"]),
        lease_timeout_seconds=float(sched_cfg["lease_timeout_seconds"]),
        heartbeat_interval_seconds=float(sched_cfg.get("heartbeat_interval_seconds", 5.0)),
        shutdown_grace_seconds=float(sched_cfg["shutdown_grace_seconds"]),
        inventory_poll_interval_seconds=float(sched_cfg["inventory_poll_interval_seconds"]),
        max_network_retries=int(retry_cfg["max_network_retries"]),
        max_schema_repair_retries=int(retry_cfg["max_schema_repair_retries"]),
        max_rate_limit_retries=int(retry_cfg.get("max_rate_limit_retries", 5)),
        rate_limit_circuit_breaker_threshold=int(retry_cfg.get("rate_limit_circuit_breaker_threshold", 5)),
        rate_limit_circuit_breaker_cooldown_seconds=float(retry_cfg.get("rate_limit_circuit_breaker_cooldown_seconds", 300.0)),
        backoff_base_seconds=float(retry_cfg["backoff_base_seconds"]),
        backoff_max_seconds=float(retry_cfg["backoff_max_seconds"]),
        resume=resume,
        accept_unisolated_gemini_risk=bool(getattr(args, "accept_unisolated_gemini_risk", False)),
    )


def cmd_start(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo_root).resolve()
    config_path = Path(args.config)
    run_dir = _resolve_run_dir(repo_root, config_path, args.run_dir)
    manifest = _verify_run_manifest_hashes(repo_root, run_dir)
    opts = _build_scheduler_options(args, repo_root, run_dir, manifest, resume=False)
    sched = ParallelScheduler(opts)
    res = sched.run()
    print(json.dumps(res, indent=2, sort_keys=True))
    return 0


def cmd_pause(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo_root).resolve()
    run_dir = _resolve_run_dir(repo_root, Path(args.config), args.run_dir)
    manifest = _verify_run_manifest_hashes(repo_root, run_dir)
    db = ParallelRunDB(run_dir / "state.sqlite")
    try:
        db.set_run_flags(
            manifest["run_id"],
            pause_requested=1,
            global_state="PAUSED",
            pause_reason="operator_pause_command",
            event_type="OPERATOR_PAUSE",
        )
    finally:
        db.close()
    print(json.dumps({"run_id": manifest["run_id"], "status": "PAUSED"}, sort_keys=True))
    return 0


def cmd_stop(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo_root).resolve()
    run_dir = _resolve_run_dir(repo_root, Path(args.config), args.run_dir)
    manifest = _verify_run_manifest_hashes(repo_root, run_dir)
    db = ParallelRunDB(run_dir / "state.sqlite")
    try:
        db.set_run_flags(
            manifest["run_id"],
            stop_requested=1,
            pause_requested=1,
            global_state="PAUSED",
            pause_reason="operator_stop_command",
            event_type="OPERATOR_STOP",
        )
    finally:
        db.close()
    print(json.dumps({"run_id": manifest["run_id"], "status": "STOP_REQUESTED"}, sort_keys=True))
    return 0


def cmd_resume(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo_root).resolve()
    config_path = Path(args.config)
    run_dir = _resolve_run_dir(repo_root, config_path, args.run_dir)
    manifest = _verify_run_manifest_hashes(repo_root, run_dir)
    run_id = manifest["run_id"]

    if not args.execute_main_benchmark or args.confirm_run_id != run_id:
        raise PermissionError(f"Resume requires --execute-main-benchmark AND --confirm-run-id {run_id!r}")

    opts = _build_scheduler_options(args, repo_root, run_dir, manifest, resume=True)
    sched = ParallelScheduler(opts)
    res = sched.run()
    print(json.dumps(res, indent=2, sort_keys=True))
    return 0


def cmd_reconcile(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo_root).resolve()
    run_dir = _resolve_run_dir(repo_root, Path(args.config), args.run_dir)
    res = reconcile_run(
        run_dir=run_dir,
        repo_root=repo_root,
        authorize_retry_unknown=bool(args.authorize_retry_unknown),
        confirm_run_id=args.confirm_run_id,
        item_ids=args.item_id or None,
    )
    print(json.dumps(res, indent=2, sort_keys=True))
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo_root).resolve()
    run_dir = _resolve_run_dir(repo_root, Path(args.config), args.run_dir)
    accept_risk = bool(getattr(args, "accept_unisolated_gemini_risk", False))
    res = validate_run(
        run_dir=run_dir,
        repo_root=repo_root,
        accept_unisolated_gemini_risk=accept_risk,
    )
    print(json.dumps(res, indent=2, sort_keys=True))
    return 0 if res["valid"] else 2


def cmd_dry_run(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo_root).resolve()
    run_dir = _resolve_run_dir(repo_root, Path(args.config), args.run_dir)
    accept_risk = bool(getattr(args, "accept_unisolated_gemini_risk", False))
    val = validate_run(
        run_dir=run_dir,
        repo_root=repo_root,
        accept_unisolated_gemini_risk=accept_risk,
    )
    st = get_run_status(run_dir=run_dir, ignore_external_pids=set(args.ignore_external_pid or []))
    quotas = {fam: probe_provider_quota(fam) for fam in REVIEWER_FAMILIES}
    isolation = {
        fam: check_provider_isolation_capability(fam, accept_unisolated_gemini_risk=accept_risk)
        for fam in REVIEWER_FAMILIES
    }
    out = {
        "dry_run": True,
        "mutated_state": False,
        "model_calls_issued": 0,
        "run_id": val["run_id"],
        "valid": val["valid"],
        "gemini_unisolated_risk_accepted_flag": accept_risk,
        "execution_ready": val["execution_ready"],
        "execution_blockers": val["execution_blockers"],
        "validation_errors": val["errors"],
        "global_state": st["global_state"],
        "provider_isolation": isolation,
        "quota_probes": quotas,
        "providers": st["providers"],
        "vote_coverage": st["vote_coverage"],
    }
    print(json.dumps(out, indent=2, sort_keys=True))
    return 0 if val["valid"] else 2


def cmd_migrate_prepared_run(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo_root).resolve()
    run_dir = _resolve_run_dir(repo_root, Path(args.config), args.run_dir)
    res = rebind_untouched_prepared_run(
        run_dir=run_dir,
        repo_root=repo_root,
        confirm_run_id=args.confirm_run_id or "",
    )
    print(json.dumps(res, indent=2, sort_keys=True))
    return 0


def cmd_export_majority(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo_root).resolve()
    run_dir = _resolve_run_dir(repo_root, Path(args.config), args.run_dir)
    out_dir = Path(args.output_dir).resolve() if args.output_dir else None
    res = export_majority(run_dir=run_dir, output_dir=out_dir, repo_root=repo_root)
    print(json.dumps(res, indent=2, sort_keys=True))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Phase 5.6 fault-tolerant 15-slot parallel evaluation runner")
    p.add_argument("--repo-root", default=".")
    p.add_argument("--config", default="configs/evaluation-phase5-parallel-v1.yaml")
    sub = p.add_subparsers(dest="command", required=True)

    pp = sub.add_parser("prepare-main", help="Validate canonical v5 and prepare 627x3 PENDING queue (no model calls)")
    pp.add_argument("--run-dir", default=None)
    pp.set_defaults(func=cmd_prepare_main)

    pc = sub.add_parser("check-sessions", help="Read-only live CLI process inventory")
    pc.add_argument("--run-dir", default=None)
    pc.add_argument("--target-slots", type=int, default=5)
    pc.add_argument("--ignore-external-pid", type=int, action="append", default=[])
    pc.set_defaults(func=cmd_check_sessions)

    ps = sub.add_parser("status", help="Show run/provider/slot/vote status (no model calls)")
    ps.add_argument("--run-dir", default=None)
    ps.add_argument("--ignore-external-pid", type=int, action="append", default=[])
    ps.set_defaults(func=cmd_status)

    for name in ("start", "run"):
        pr = sub.add_parser(name, help="Execute main benchmark (requires explicit authorization flags)")
        pr.add_argument("--run-dir", default=None)
        pr.add_argument("--execute-main-benchmark", action="store_true")
        pr.add_argument("--confirm-run-id", default="")
        pr.add_argument("--target-slots", type=int, default=5)
        pr.add_argument("--ramp", action="store_true")
        pr.add_argument("--ignore-external-pid", type=int, action="append", default=[])
        pr.add_argument(
            "--accept-unisolated-gemini-risk",
            action="store_true",
            default=False,
            help="Explicitly accept unisolated Gemini/AGY tool access (records audit event; does not affect Codex/Claude).",
        )
        pr.set_defaults(func=cmd_start)

    ppause = sub.add_parser("pause", help="Gracefully pause dispatch")
    ppause.add_argument("--run-dir", default=None)
    ppause.set_defaults(func=cmd_pause)

    pstop = sub.add_parser("stop", help="Gracefully stop scheduler")
    pstop.add_argument("--run-dir", default=None)
    pstop.set_defaults(func=cmd_stop)

    pres = sub.add_parser("resume", help="Resume paused run (same run_id/DB)")
    pres.add_argument("--run-dir", default=None)
    pres.add_argument("--execute-main-benchmark", action="store_true")
    pres.add_argument("--confirm-run-id", default="")
    pres.add_argument("--target-slots", type=int, default=5)
    pres.add_argument("--ramp", action="store_true")
    pres.add_argument("--ignore-external-pid", type=int, action="append", default=[])
    pres.add_argument(
        "--accept-unisolated-gemini-risk",
        action="store_true",
        default=False,
        help="Explicitly accept unisolated Gemini/AGY tool access when resuming.",
    )
    pres.set_defaults(func=cmd_resume)

    prec = sub.add_parser("reconcile", help="Reconcile crashed/unknown-outcome attempts")
    prec.add_argument("--run-dir", default=None)
    prec.add_argument("--authorize-retry-unknown", action="store_true")
    prec.add_argument("--confirm-run-id", default=None)
    prec.add_argument("--item-id", action="append", default=[])
    prec.set_defaults(func=cmd_reconcile)

    pval = sub.add_parser("validate", help="Validate queue integrity, hashes, permissions, and results")
    pval.add_argument("--run-dir", default=None)
    pval.add_argument(
        "--accept-unisolated-gemini-risk",
        action="store_true",
        default=False,
        help="Evaluate readiness under explicit unisolated Gemini/AGY tool access risk acceptance.",
    )
    pval.set_defaults(func=cmd_validate)

    for dr_name in ("dry-run", "preflight"):
        pdr = sub.add_parser(dr_name, help="Read-only preflight check (no model calls, no DB mutation)")
        pdr.add_argument("--run-dir", default=None)
        pdr.add_argument("--ignore-external-pid", type=int, action="append", default=[])
        pdr.add_argument(
            "--accept-unisolated-gemini-risk",
            action="store_true",
            default=False,
            help="Evaluate readiness under explicit unisolated Gemini/AGY tool access risk acceptance.",
        )
        pdr.set_defaults(func=cmd_dry_run)

    pmig = sub.add_parser("migrate-prepared-run", help="Controlled one-time migration/rebind for untouched NOT_STARTED run")
    pmig.add_argument("--run-dir", default=None)
    pmig.add_argument("--confirm-run-id", required=True)
    pmig.set_defaults(func=cmd_migrate_prepared_run)

    pex = sub.add_parser("export-majority", help="Export 2/3 majority votes after 3/3 completion")
    pex.add_argument("--run-dir", default=None)
    pex.add_argument("--output-dir", default=None)
    pex.set_defaults(func=cmd_export_majority)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (PermissionError, FileExistsError, RuntimeError, ValueError, KeyError) as exc:
        print(json.dumps({"error": type(exc).__name__, "detail": str(exc)}, sort_keys=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
