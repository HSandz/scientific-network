#!/usr/bin/env python3
"""Release the Gemini Phase 5 quota hold at its recorded reset and wake the runner."""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
import traceback

REPO = Path("/home/san/Code/scientific-network")
RUN = REPO / "reports/runs/phase5-main-parallel-v1"
DB = RUN / "state.sqlite"
RUN_ID = "phase5-main-parallel-v1"
PROVIDER = "gemini"
LOCK = RUN / "gemini-quota-auto-resume.lock"
LOG = RUN / "operator-logs/gemini-quota-auto-resume.jsonl"
VENV_PYTHON = REPO / ".venv/bin/python"


def now_utc() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def parse_time(value: str) -> dt.datetime:
    parsed = dt.datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("Quota reset timestamp must include a timezone")
    return parsed.astimezone(dt.timezone.utc)


def log(event: str, **details: object) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(LOG.parent, 0o700)
    payload = {
        "at_utc": now_utc().isoformat(),
        "event": event,
        "run_id": RUN_ID,
        "provider": PROVIDER,
        **details,
    }
    fd = os.open(LOG, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        os.write(fd, (json.dumps(payload, sort_keys=True) + "\n").encode())
        os.fsync(fd)
    finally:
        os.close(fd)
    os.chmod(LOG, 0o600)


def read_state() -> dict[str, object]:
    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        run = conn.execute(
            "SELECT global_state, pause_reason FROM runs WHERE run_id=?", (RUN_ID,)
        ).fetchone()
        provider = conn.execute(
            "SELECT status, quota_status, quota_detail, backoff_until_utc, pause_reason "
            "FROM provider_state WHERE run_id=? AND reviewer_family=?",
            (RUN_ID, PROVIDER),
        ).fetchone()
        if run is None or provider is None:
            raise RuntimeError("Run or Gemini provider state is missing")
        blockers = conn.execute(
            "SELECT state, COUNT(*) n FROM provider_items "
            "WHERE run_id=? AND reviewer_family=? "
            "AND state IN ('UNKNOWN_OUTCOME','PERMANENT_FAILURE') GROUP BY state",
            (RUN_ID, PROVIDER),
        ).fetchall()
        active = conn.execute(
            "SELECT COUNT(*) FROM worker_slots WHERE run_id=? AND reviewer_family=?",
            (RUN_ID, PROVIDER),
        ).fetchone()[0]
        return {
            "global_state": run["global_state"],
            "run_pause_reason": run["pause_reason"],
            "provider_status": provider["status"],
            "quota_status": provider["quota_status"],
            "quota_detail": provider["quota_detail"],
            "reset_at_utc": provider["backoff_until_utc"],
            "provider_pause_reason": provider["pause_reason"],
            "blockers": {r["state"]: r["n"] for r in blockers},
            "active_gemini_slots": active,
        }
    finally:
        conn.close()


def gemini_quota_headroom(probe: dict[str, object]) -> tuple[bool, float | None, float | None]:
    """Require meaningful 5-hour headroom, not merely a non-zero fraction."""
    summary = probe.get("redacted_summary")
    if not isinstance(summary, dict):
        return False, None, None
    command = summary.get("command")
    data = command.get("data") if isinstance(command, dict) else None
    groups = data.get("groups") if isinstance(data, dict) else None
    if not isinstance(groups, list):
        return False, None, None
    gemini = next((g for g in groups if isinstance(g, dict)
                   and str(g.get("name", "")).strip().casefold() == "gemini models"), None)
    if gemini is None or not isinstance(gemini.get("buckets"), list):
        return False, None, None
    buckets = {str(b.get("id")): b for b in gemini["buckets"] if isinstance(b, dict)}
    five = buckets.get("gemini-5h")
    weekly = buckets.get("gemini-weekly")
    five_fraction = five.get("remaining_fraction") if isinstance(five, dict) else None
    weekly_fraction = weekly.get("remaining_fraction") if isinstance(weekly, dict) else None
    if not isinstance(five_fraction, (int, float)) or isinstance(five_fraction, bool):
        return False, None, None
    if not isinstance(weekly_fraction, (int, float)) or isinstance(weekly_fraction, bool):
        return False, float(five_fraction), None
    return float(five_fraction) >= 0.10 and float(weekly_fraction) >= 0.05, float(five_fraction), float(weekly_fraction)


def scheduler_lock_held() -> bool:
    fd = os.open(RUN / "scheduler.lock", os.O_CREAT | os.O_RDWR, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        else:
            fcntl.flock(fd, fcntl.LOCK_UN)
            return False
    finally:
        os.close(fd)


def release_gemini_hold(
    reset_at: dt.datetime, *, account_changed_now: bool = False,
    quota_probe: dict[str, object] | None = None,
) -> dict[str, object]:
    conn = sqlite3.connect(DB, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout=30000")
        conn.execute("PRAGMA synchronous=FULL")
        conn.execute("BEGIN IMMEDIATE")
        run = conn.execute(
            "SELECT global_state FROM runs WHERE run_id=?", (RUN_ID,)
        ).fetchone()
        provider = conn.execute(
            "SELECT status, backoff_until_utc FROM provider_state "
            "WHERE run_id=? AND reviewer_family=?",
            (RUN_ID, PROVIDER),
        ).fetchone()
        if run is None or provider is None:
            raise RuntimeError("Run or Gemini provider state disappeared")
        if provider["status"] != "PAUSED_QUOTA":
            conn.execute("COMMIT")
            return {"released": False, "reason": "provider_no_longer_quota_paused"}
        recorded_reset = provider["backoff_until_utc"]
        if not recorded_reset or parse_time(recorded_reset) != reset_at:
            raise RuntimeError("Gemini quota reset timestamp changed; refusing stale timer")
        if now_utc() < reset_at and not account_changed_now:
            conn.execute("ROLLBACK")
            return {"released": False, "reason": "quota_reset_not_reached"}
        if account_changed_now:
            if not isinstance(quota_probe, dict) or quota_probe.get("status") != "ok":
                raise RuntimeError("Account-change override requires a successful read-only Gemini quota probe")
            enough, five_hour, weekly = gemini_quota_headroom(quota_probe)
            if not enough:
                raise RuntimeError(
                    f"New Gemini account has insufficient quota headroom: five_hour={five_hour}, weekly={weekly}"
                )
        blockers = conn.execute(
            "SELECT COUNT(*) FROM provider_items WHERE run_id=? AND reviewer_family=? "
            "AND state IN ('UNKNOWN_OUTCOME','PERMANENT_FAILURE')",
            (RUN_ID, PROVIDER),
        ).fetchone()[0]
        if blockers:
            conn.execute("ROLLBACK")
            raise RuntimeError(f"Gemini has {blockers} unresolved/terminal items; refusing automatic release")
        quota_items = conn.execute(
            "SELECT COUNT(*) FROM provider_items WHERE run_id=? AND reviewer_family=? AND state='QUOTA_PAUSED'",
            (RUN_ID, PROVIDER),
        ).fetchone()[0]
        now = now_utc().isoformat()
        detail = (
            "operator_confirmed_account_changed; read_only_usage_probe_passed; "
            f"five_hour_remaining={quota_probe.get('five_hour_remaining_fraction')}; "
            f"weekly_remaining={quota_probe.get('weekly_remaining_fraction')}"
            if account_changed_now and quota_probe else
            "recorded_5h_quota_reset_elapsed; read_only_usage_probe_passed"
        )
        conn.execute(
            "UPDATE provider_items SET state='PENDING', next_eligible_at_utc=NULL, "
            "last_error_category=NULL, last_error_detail=NULL, updated_at_utc=? "
            "WHERE run_id=? AND reviewer_family=? AND state='QUOTA_PAUSED'",
            (now, RUN_ID, PROVIDER),
        )
        conn.execute(
            "UPDATE provider_state SET status='READY', quota_status='unknown', quota_detail=?, "
            "backoff_until_utc=NULL, circuit_open_until_utc=NULL, pause_reason=NULL, "
            "consecutive_rate_limits=0, updated_at_utc=? "
            "WHERE run_id=? AND reviewer_family=?",
            (detail, now, RUN_ID, PROVIDER),
        )
        conn.execute(
            "UPDATE runs SET global_state='RUNNING', pause_reason=NULL, pause_requested=0, "
            "stop_requested=0, updated_at_utc=? WHERE run_id=?",
            (now, RUN_ID),
        )
        event_detail = {
            "policy": "gemini_account_changed_manual_release_v1" if account_changed_now else "gemini_quota_reset_auto_release_v1",
            "recorded_reset_at_utc": reset_at.isoformat(),
            "account_changed_operator_override": account_changed_now,
            "quota_probe": quota_probe if account_changed_now else "read_only_probe_passed",
            "quota_paused_items_requeued": quota_items,
            "historical_completed_reviews_untouched": True,
            "unresolved_unknown_or_permanent_items": 0,
        }
        conn.execute(
            "INSERT INTO events(run_id,event_type,reviewer_family,detail_json,created_at_utc) "
            "VALUES(?,?,?,?,?)",
            (RUN_ID, "PROVIDER_QUOTA_RESET_AUTO_RELEASED", PROVIDER,
             json.dumps(event_detail, sort_keys=True), now),
        )
        conn.execute("COMMIT")
        return {"released": True, "quota_paused_items_requeued": quota_items, **event_detail}
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--account-changed-now", action="store_true",
        help="Release early only after a successful read-only Gemini quota probe on the new account.",
    )
    args = parser.parse_args()

    if not DB.is_file() or not RUN.is_dir():
        raise RuntimeError("Phase 5 main run directory/database is missing")
    if not VENV_PYTHON.is_file():
        raise RuntimeError("Repository virtualenv Python is missing")

    import sys as _sys
    _sys.path.insert(0, str(REPO / "src"))
    from scientific_network.evaluation.phase5_parallel import verify_run_integrity, probe_provider_quota

    integrity = verify_run_integrity(run_dir=RUN, repo_root=REPO)
    if not integrity.get("valid"):
        raise RuntimeError(f"Run integrity check failed: {integrity.get('errors')}")

    state = read_state()
    if state["provider_status"] != "PAUSED_QUOTA":
        log("NOOP_PROVIDER_NOT_QUOTA_PAUSED", state=state)
        print(json.dumps({"action": "noop", "reason": "Gemini is not quota-paused", "state": state}))
        return 0
    if not state["reset_at_utc"]:
        raise RuntimeError("Gemini quota pause has no recorded reset timestamp")
    reset_at = parse_time(str(state["reset_at_utc"]))
    if args.dry_run:
        dry = {
            "action": "release_now_if_new_account_quota_probe_passes" if args.account_changed_now else "wait_for_recorded_reset",
            "reset_at_utc": reset_at.isoformat(),
            "reset_at_local": reset_at.astimezone().isoformat(),
            "state": state,
            "model_calls_issued": 0,
            "db_mutated": False,
        }
        if args.account_changed_now:
            probe = probe_provider_quota("gemini")
            enough, five_hour, weekly = gemini_quota_headroom(probe)
            dry["quota_probe_status"] = probe.get("status")
            dry["five_hour_remaining_fraction"] = five_hour
            dry["weekly_remaining_fraction"] = weekly
            dry["sufficient_headroom"] = enough
        print(json.dumps(dry, indent=2))
        return 0

    lock_fd = os.open(LOCK, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        os.chmod(LOCK, 0o600)
        log(
            "ACCOUNT_CHANGED_EARLY_RESUME_REQUESTED" if args.account_changed_now else "AUTO_RESUME_WAITER_STARTED",
            reset_at_utc=reset_at.isoformat(), state=state,
        )
        if not args.account_changed_now:
            while now_utc() < reset_at:
                time.sleep(min(30.0, max(1.0, (reset_at - now_utc()).total_seconds())))

        # Re-check all guards immediately before release.
        integrity = verify_run_integrity(run_dir=RUN, repo_root=REPO)
        if not integrity.get("valid"):
            raise RuntimeError(f"Run integrity changed before quota reset: {integrity.get('errors')}")
        state = read_state()
        if state["provider_status"] != "PAUSED_QUOTA":
            log("AUTO_RESUME_NOOP_HOLD_CHANGED", state=state)
            return 0
        blockers = state["blockers"]
        if blockers:
            raise RuntimeError(f"Gemini has unresolved blockers: {blockers}")

        # AGY exposes a read-only usage probe. For an account-change override,
        # check once and fail closed; for scheduled reset, poll in bounded intervals.
        quota_probe = None
        probe_limit = 1 if args.account_changed_now else 7
        for probe_index in range(probe_limit):
            quota_probe = probe_provider_quota("gemini")
            enough_headroom, five_hour_remaining, weekly_remaining = gemini_quota_headroom(quota_probe)
            probe_audit = {
                "status": quota_probe.get("status"), "reason": quota_probe.get("reason"),
                "five_hour_remaining_fraction": five_hour_remaining,
                "weekly_remaining_fraction": weekly_remaining,
                "minimum_five_hour_fraction": 0.10, "minimum_weekly_fraction": 0.05,
                "sufficient_headroom": enough_headroom,
            }
            log("GEMINI_READ_ONLY_QUOTA_PROBE", probe_index=probe_index + 1, **probe_audit)
            if quota_probe.get("status") == "ok" and enough_headroom:
                quota_probe = {**quota_probe, **probe_audit}
                break
            if probe_index < probe_limit - 1:
                time.sleep(300)
        if not quota_probe or quota_probe.get("status") != "ok" or not enough_headroom:
            raise RuntimeError("Gemini quota did not meet minimum safe headroom; queue remains paused")

        result = release_gemini_hold(reset_at, account_changed_now=args.account_changed_now, quota_probe=quota_probe)
        log("GEMINI_QUOTA_HOLD_RELEASED", release=result, state_before=state)

        # If the existing scheduler is alive, it will see the SQLite transaction
        # and refill Gemini slots. Otherwise, start a fresh scheduler with the
        # exact same run ID/checkpoints. Re-check to close the exit/update race.
        for _ in range(12):
            if scheduler_lock_held():
                state = read_state()
                if state["active_gemini_slots"] > 0:
                    log("EXISTING_SCHEDULER_PICKED_UP_GEMINI", state=state)
                    print(json.dumps({"action": "released_for_existing_scheduler", "state": state}))
                    return 0
                time.sleep(5)
                continue
            break
        if scheduler_lock_held():
            log("EXISTING_SCHEDULER_STILL_ACTIVE", state=read_state())
            print(json.dumps({"action": "released_existing_scheduler_will_refill", "state": read_state()}))
            return 0

        command = [
            str(VENV_PYTHON), "-m", "scientific_network.evaluation.phase5_parallel_cli",
            "resume", "--run-dir", str(RUN), "--execute-main-benchmark",
            "--confirm-run-id", RUN_ID, "--target-slots", "5",
            "--accept-unisolated-gemini-risk",
        ]
        env = os.environ.copy()
        env["PATH"] = "/home/san/.local/bin:/usr/local/bin:/usr/bin:/bin"
        log("STARTING_RESUME_AFTER_QUOTA_RESET", command=command)
        with open(LOG, "a", encoding="utf-8") as out:
            proc = subprocess.run(command, cwd=REPO, env=env, stdout=out, stderr=out, check=False)
        log("RESUME_PROCESS_FINISHED", returncode=proc.returncode, final_state=read_state())
        return proc.returncode
    finally:
        fcntl.flock(lock_fd, fcntl.LOCK_UN)
        os.close(lock_fd)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        try:
            log("AUTO_RESUME_FAILED", error_type=type(exc).__name__, error=str(exc))
        except Exception:
            pass
        print(f"auto-resume failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(2)
