#!/usr/bin/env python3
"""Automatically resume only the unfinished Phase 5 Claude queue after quota resets."""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile

REPO = Path("/home/san/Code/scientific-network")
RUN = REPO / "reports/runs/phase5-main-parallel-v1"
RUN_ID = "phase5-main-parallel-v1"
DB = RUN / "state.sqlite"
LOG_DIR = RUN / "operator-logs"
RECEIPT = LOG_DIR / "claude-recurring-resume-attempt.json"
LOCK = RUN / "claude-quota-auto-resume.lock"
TIMER = "phase5-claude-quota-resume.timer"
DELAY = dt.timedelta(minutes=5)
EXPECTED = 627


def utc_now():
    return dt.datetime.now(dt.timezone.utc)


def parse_utc(value):
    value = dt.datetime.fromisoformat(value)
    if value.tzinfo is None:
        raise ValueError("Timestamp lacks timezone")
    return value.astimezone(dt.timezone.utc)


def snapshot():
    with sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=5) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("BEGIN")
        run = dict(conn.execute(
            "SELECT global_state,pause_reason,pause_requested,stop_requested "
            "FROM runs WHERE run_id=?", (RUN_ID,)
        ).fetchone())
        provider = dict(conn.execute(
            "SELECT status,quota_status,quota_detail,backoff_until_utc,pause_reason "
            "FROM provider_state WHERE run_id=? AND reviewer_family='claude'", (RUN_ID,)
        ).fetchone())
        counts = {f: {} for f in ("gpt", "claude", "gemini")}
        for family, state, n in conn.execute(
            "SELECT reviewer_family,state,count(*) FROM provider_items WHERE run_id=? "
            "GROUP BY reviewer_family,state", (RUN_ID,)
        ):
            counts[family][state] = n
        slots = conn.execute("SELECT count(*) FROM worker_slots WHERE run_id=?", (RUN_ID,)).fetchone()[0]
        return {"run": run, "provider": provider, "counts": counts, "slots": slots}


def decide(state, now, last_reset=None):
    run, p, counts = state["run"], state["provider"], state["counts"]
    for family in ("gpt", "claude", "gemini"):
        if sum(counts[family].values()) != EXPECTED:
            return {"action": "blocked", "reason": "unexpected_queue_size"}
    c = counts["claude"]
    if c.get("COMPLETED", 0) == EXPECTED:
        return {"action": "complete", "completed": EXPECTED}
    if run["pause_requested"] or run["stop_requested"]:
        return {"action": "blocked", "reason": "operator_pause_or_stop"}
    if run["global_state"] != "PAUSED_PROVIDERS" or state["slots"]:
        return {"action": "wait", "reason": "scheduler_not_idle_or_operator_paused"}
    if any(counts[f].get("COMPLETED", 0) != EXPECTED for f in ("gpt", "gemini")):
        return {"action": "blocked", "reason": "other_provider_incomplete"}
    if any(c.get(k, 0) for k in ("UNKNOWN_OUTCOME", "PERMANENT_FAILURE", "AUTH_BLOCKED")):
        return {"action": "blocked", "reason": "unresolved_claude_failure"}
    if p["status"] != "PAUSED_QUOTA" or p["quota_status"] != "exhausted":
        return {"action": "blocked", "reason": "not_a_confirmed_quota_pause"}
    match = re.search(r"(?:^|;)reset_at_utc=([^;]+)", p.get("quota_detail") or "")
    if not match:
        return {"action": "blocked", "reason": "no_reported_reset_timestamp"}
    try:
        reset = parse_utc(match.group(1))
        due = reset + DELAY
        if p.get("backoff_until_utc"):
            due = max(due, parse_utc(p["backoff_until_utc"]))
    except ValueError:
        return {"action": "blocked", "reason": "invalid_reset_timestamp"}
    result = {
        "actual_reset_at_utc": reset.isoformat(),
        "resume_not_before_utc": due.isoformat(),
        "resume_not_before_local": due.astimezone().isoformat(),
        "completed": c.get("COMPLETED", 0),
        "remaining": EXPECTED - c.get("COMPLETED", 0),
    }
    if now < due:
        return {"action": "wait", **result}
    if last_reset == reset.isoformat():
        return {"action": "blocked", "reason": "already_attempted_this_reset", **result}
    return {"action": "resume", **result}


def emit(event, **details):
    print(json.dumps({"at_utc": utc_now().isoformat(), "event": event, **details}, sort_keys=True), flush=True)


def last_reset():
    if not RECEIPT.exists():
        return None
    return json.loads(RECEIPT.read_text())["actual_reset_at_utc"]


def record_attempt(decision):
    LOG_DIR.mkdir(mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".claude-resume-", dir=LOG_DIR)
    try:
        with os.fdopen(fd, "w") as out:
            json.dump({"run_id": RUN_ID, "recorded_at_utc": utc_now().isoformat(), **decision}, out)
            out.write("\n")
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, RECEIPT)
        dirfd = os.open(LOG_DIR, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(dirfd)
        finally:
            os.close(dirfd)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def scheduler_is_idle():
    fd = os.open(RUN / "scheduler.lock", os.O_RDONLY)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        else:
            fcntl.flock(fd, fcntl.LOCK_UN)
            return True
    finally:
        os.close(fd)


def self_test():
    import copy
    now = parse_utc("2026-12-10T18:54:59+00:00")
    s = {
        "run": {"global_state": "PAUSED_PROVIDERS", "pause_requested": 0, "stop_requested": 0},
        "provider": {"status": "PAUSED_QUOTA", "quota_status": "exhausted",
                     "quota_detail": "hard_quota_or_usage_limit_detected;reset_at_utc=2026-12-10T18:50:00+00:00;auto_resume_at_utc=2026-12-10T18:55:00+00:00",
                     "backoff_until_utc": "2026-12-10T18:55:00+00:00"},
        "counts": {"gpt": {"COMPLETED": 627}, "gemini": {"COMPLETED": 627},
                   "claude": {"COMPLETED": 285, "PENDING": 338, "QUOTA_PAUSED": 4}},
        "slots": 0,
    }
    assert decide(s, now)["action"] == "wait"
    due = now + dt.timedelta(seconds=1)
    d = decide(s, due)
    assert d["action"] == "resume" and d["resume_not_before_utc"] == "2026-12-10T18:55:00+00:00"
    assert decide(s, due, d["actual_reset_at_utc"])["reason"] == "already_attempted_this_reset"
    next_s = copy.deepcopy(s)
    next_s["provider"].update(quota_detail="hard_quota_or_usage_limit_detected;reset_at_utc=2026-12-10T23:55:00+00:00",
                              backoff_until_utc="2026-12-10T23:55:00+00:00")
    assert decide(next_s, parse_utc("2026-12-10T23:59:59+00:00"), d["actual_reset_at_utc"])["action"] == "wait"
    assert decide(next_s, parse_utc("2026-12-11T00:00:00+00:00"), d["actual_reset_at_utc"])["action"] == "resume"
    for change in ("pause", "stop", "auth", "unknown", "permanent", "missing_reset", "other", "active"):
        x = copy.deepcopy(s)
        if change == "pause": x["run"]["pause_requested"] = 1
        elif change == "stop": x["run"]["stop_requested"] = 1
        elif change == "auth": x["provider"]["status"] = "PAUSED_AUTH"
        elif change in ("unknown", "permanent"):
            x["counts"]["claude"]["PENDING"] -= 1
            x["counts"]["claude"]["UNKNOWN_OUTCOME" if change == "unknown" else "PERMANENT_FAILURE"] = 1
        elif change == "missing_reset": x["provider"]["quota_detail"] = "unknown reset"
        elif change == "other": x["counts"]["gemini"] = {"COMPLETED": 626, "PENDING": 1}
        elif change == "active": x["slots"] = 1
        assert decide(x, due)["action"] != "resume", change
    done = copy.deepcopy(s)
    done["counts"]["claude"] = {"COMPLETED": 627}
    assert decide(done, due)["action"] == "complete"
    print("14 focused scheduling assertions passed; no database writes or model calls")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    decision = decide(snapshot(), utc_now(), last_reset())
    if args.dry_run:
        emit("DRY_RUN", decision=decision, model_calls_issued=0, db_mutated=False)
        return 0
    if decision["action"] == "complete":
        emit("CLAUDE_COMPLETED_TIMER_DISABLING", completed=EXPECTED)
        return subprocess.run(["systemctl", "--user", "disable", "--now", TIMER], check=False).returncode
    if decision["action"] != "resume":
        emit("NO_MODEL_CALL", decision=decision)
        return 0

    fd = os.open(LOCK, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            emit("NO_MODEL_CALL", reason="another_auto_resume_active")
            return 0
        if not scheduler_is_idle():
            emit("NO_MODEL_CALL", reason="scheduler_lock_held")
            return 0
        from scientific_network.evaluation.phase5_parallel import verify_run_integrity
        integrity = verify_run_integrity(run_dir=RUN, repo_root=REPO)
        if not integrity.get("valid"):
            emit("INTEGRITY_BLOCKED", errors=integrity.get("errors"))
            return 2
        # Re-evaluate every guard after integrity checking; never clear an unrelated hold.
        decision = decide(snapshot(), utc_now(), last_reset())
        if decision["action"] != "resume" or not scheduler_is_idle():
            emit("NO_MODEL_CALL", decision=decision)
            return 0
        record_attempt(decision)
        emit("CLAUDE_QUOTA_RESET_RESUME", decision=decision,
             quota_probe="no_documented_read_only_claude_probe",
             runner="existing_checkpoint_resume", max_slots_per_provider=5)
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1",
                   PATH="/home/san/.local/bin:/usr/local/bin:/usr/bin:/bin")
        command = [str(REPO / ".venv/bin/python"), "-u", "-m",
                   "scientific_network.evaluation.phase5_parallel_cli", "resume",
                   "--run-dir", str(RUN), "--execute-main-benchmark",
                   "--confirm-run-id", RUN_ID, "--target-slots", "5",
                   "--accept-unisolated-gemini-risk"]
        fd_log = os.open(LOG_DIR / "claude-recurring-resume-runner.log",
                         os.O_CREAT | os.O_WRONLY | os.O_APPEND, 0o600)
        with os.fdopen(fd_log, "a") as out:
            out.write(json.dumps({"event": "RESUME_START", "at_utc": utc_now().isoformat(), **decision}) + "\n")
            out.flush()
            proc = subprocess.run(command, cwd=REPO, env=env, stdout=out, stderr=out, check=False)
        final = decide(snapshot(), utc_now(), last_reset())
        emit("CLAUDE_RESUME_EXIT", returncode=proc.returncode, decision=final)
        if final["action"] == "complete":
            emit("CLAUDE_COMPLETED_TIMER_DISABLING", completed=EXPECTED)
            return subprocess.run(["systemctl", "--user", "disable", "--now", TIMER], check=False).returncode
        return proc.returncode
    finally:
        os.close(fd)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        emit("AUTO_RESUME_FAILED", error_type=type(exc).__name__, error=str(exc))
        raise SystemExit(2)
