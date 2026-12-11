"""Isolated Phase 5 topic verification. Run with python -m ...phase5_topic_verification."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import closing, contextmanager
import fcntl
import json
import os
from pathlib import Path
import shutil
import signal
import sqlite3
import threading
import time
from uuid import uuid4

from . import phase5_metrics, phase5_parallel as parallel, phase5_pilot
from . import phase5_topic_protocol as protocol, phase5_topic_scoring as scoring

RUN_ID = protocol.RUN_ID
PROVIDERS = tuple(protocol.MODELS)
MAX_SLOTS = 5
GLOBAL_SLOTS = MAX_SLOTS * len(PROVIDERS)
RUN_PATH = Path("reports/runs") / RUN_ID
REPORT_PATH = Path("reports/data-quality-phase5-topic-verification-v1")
PROMPT_PATH = Path("prompts/reviewer-v1.txt")
SCHEMA_PATH = Path("prompts/result-schema-v1.json")
ASSIGNMENTS_PATH = Path("assignment-manifest.json")
RUN_MANIFEST = "run-manifest.json"
MUTEX = "launcher.lock"
ACTIVE = {"LEASED", "REQUEST_STARTED"}
PAUSE_ERRORS = {"AUTH_OR_BILLING_BLOCKED", "HARD_QUOTA_EXHAUSTED", "FATAL_PROVIDER_ERROR"}
write_json = parallel.atomic_write_private_json
read_json = protocol.read_json
sha256_file = parallel.sha256_file
utc = parallel._utc_iso

DDL = """
CREATE TABLE IF NOT EXISTS providers (
    provider TEXT PRIMARY KEY, state TEXT NOT NULL DEFAULT 'READY',
    quota TEXT NOT NULL DEFAULT 'unprobed', reason TEXT, updated_at TEXT,
    backoff_until REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS jobs (
    provider TEXT NOT NULL REFERENCES providers, assignment_id TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'PENDING', attempt_id TEXT, attempts INTEGER NOT NULL DEFAULT 0,
    repairs INTEGER NOT NULL DEFAULT 0, transients INTEGER NOT NULL DEFAULT 0,
    ready_at REAL NOT NULL DEFAULT 0, reason TEXT, result_sha256 TEXT, session_id TEXT,
    PRIMARY KEY(provider, assignment_id), UNIQUE(provider, session_id)
);
CREATE TABLE IF NOT EXISTS attempts (
    attempt_id TEXT PRIMARY KEY, provider TEXT NOT NULL, assignment_id TEXT NOT NULL,
    number INTEGER NOT NULL, state TEXT NOT NULL, started_at TEXT NOT NULL,
    finished_at TEXT, pid INTEGER, start_ticks INTEGER, reason TEXT, receipt_sha256 TEXT,
    FOREIGN KEY(provider, assignment_id) REFERENCES jobs, UNIQUE(provider, assignment_id, number)
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY, at TEXT NOT NULL, event TEXT NOT NULL,
    provider TEXT, assignment_id TEXT, attempt_id TEXT, detail TEXT
);
"""


@contextmanager
def exclusive(path: Path):
    parallel.ensure_private_dir(path.parent)
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    with os.fdopen(fd, "w") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError(f"another process holds {path.name}") from exc
        yield


def _source_hashes(root: Path) -> dict:
    modules = (protocol, scoring, parallel, phase5_metrics, phase5_pilot)
    files = [Path(__file__), *(Path(m.__file__) for m in modules), root / "uv.lock"]
    return {str(path.resolve().relative_to(root)): sha256_file(path) for path in files}


class Checkpoint:
    def __init__(self, directory: Path):
        self.directory = directory
        self.path = directory / "state.sqlite"

    @contextmanager
    def connect(self, *, readonly: bool = False):
        target = f"{self.path.as_uri()}?mode=ro" if readonly else self.path
        with closing(sqlite3.connect(target, uri=readonly, timeout=15)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                yield db

    def initialize(self, assignment_ids):
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
        os.close(fd)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(DDL)
            db.execute("BEGIN IMMEDIATE")
            for provider in PROVIDERS:
                db.execute("INSERT OR IGNORE INTO providers(provider) VALUES (?)", (provider,))
                db.executemany("INSERT OR IGNORE INTO jobs(provider, assignment_id) VALUES (?,?)",
                               ((provider, aid) for aid in assignment_ids))
        self.verify_queues(assignment_ids)

    def verify_queues(self, assignment_ids):
        expected = {(p, aid) for p in PROVIDERS for aid in assignment_ids}
        with self.connect(readonly=True) as db:
            found = {tuple(row) for row in db.execute("SELECT provider, assignment_id FROM jobs")}
            providers = {row[0] for row in db.execute("SELECT provider FROM providers")}
        if found != expected or providers != set(PROVIDERS):
            raise ValueError("checkpoint queues differ from frozen plan")

    @staticmethod
    def _event(db, event, provider=None, aid=None, attempt=None, detail=None):
        db.execute("INSERT INTO events(at,event,provider,assignment_id,attempt_id,detail) VALUES (?,?,?,?,?,?)",
                   (utc(), event, provider, aid, attempt, detail))

    def provider_state(self, provider, state, reason, quota=None):
        with self.connect() as db:
            self._provider_state(db, provider, state, reason, quota)

    def _provider_state(self, db, provider, state, reason, quota=None):
        db.execute("UPDATE providers SET state=?,reason=?,updated_at=?,quota=COALESCE(?,quota) WHERE provider=?",
                   (state, reason, utc(), quota, provider))
        self._event(db, state, provider, detail=reason)

    def observe_quota(self, provider: str, quota: dict, *, resume: bool = False):
        detail = quota.get("reason") or quota["status"]
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            state = db.execute("SELECT state FROM providers WHERE provider=?", (provider,)).fetchone()[0]
            if quota["status"] == "exhausted":
                self._provider_state(db, provider, "HARD_QUOTA_EXHAUSTED", detail, quota["status"])
            elif state == "READY" or resume:
                self._provider_state(db, provider, "READY", detail, quota["status"])
            else:
                self._event(db, "QUOTA_PROBE", provider, detail=detail)

    def claim(self, provider, *, now=None):
        now = time.time() if now is None else now
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""
                SELECT j.* FROM jobs j JOIN providers p USING (provider)
                WHERE j.provider=? AND p.state='READY' AND j.state='PENDING'
                    AND j.ready_at<=? AND p.backoff_until<=?
                ORDER BY j.ready_at,j.assignment_id LIMIT 1
            """, (provider, now, now)).fetchone()
            if row is None:
                return None
            job = dict(row)
            aid = job["assignment_id"]
            number = job["attempts"] + 1
            # UUID identifies this exact request even if an earlier process crashed during spawn.
            attempt = uuid4().hex
            db.execute("UPDATE jobs SET state='LEASED',attempt_id=?,attempts=? WHERE provider=? AND assignment_id=?",
                       (attempt, number, provider, aid))
            db.execute("INSERT INTO attempts(attempt_id,provider,assignment_id,number,state,started_at) "
                       "VALUES (?,?,?,?,'LEASED',?)", (attempt, provider, aid, number, utc()))
            self._event(db, "LEASED", provider, aid, attempt)
            return {**job, "attempt_id": attempt, "attempts": number, "state": "LEASED"}

    def request_started(self, job) -> bool:
        p, aid, attempt = (job[k] for k in ("provider", "assignment_id", "attempt_id"))
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            state, backoff = db.execute("SELECT state,backoff_until FROM providers WHERE provider=?",
                                        (p,)).fetchone()
            if state != "READY" or backoff > time.time():
                self._finish(db, job, "PENDING", "PRE_REQUEST_PROVIDER_PAUSED")
                return False
            updated = db.execute("UPDATE jobs SET state='REQUEST_STARTED' WHERE attempt_id=? AND state='LEASED'",
                                 (attempt,))
            if updated.rowcount != 1:
                raise RuntimeError("request does not own its lease")
            db.execute("UPDATE attempts SET state='REQUEST_STARTED' WHERE attempt_id=?", (attempt,))
            self._event(db, "REQUEST_STARTED", p, aid, attempt)
            return True

    def process_started(self, attempt, pid, ticks):
        with self.connect() as db:
            db.execute("UPDATE attempts SET pid=?,start_ticks=? WHERE attempt_id=? AND state='REQUEST_STARTED'",
                       (pid, ticks, attempt))

    def _finish(self, db, job, state, category, *, detail=None, ready_at=0,
                repairs=0, transients=0, receipt_hash=None, result_hash=None, session=None):
        p, aid, attempt = (job[k] for k in ("provider", "assignment_id", "attempt_id"))
        updated = db.execute("""
            UPDATE jobs SET state=?,reason=?,ready_at=?,repairs=repairs+?,transients=transients+?,
                            result_sha256=?,session_id=?
            WHERE provider=? AND assignment_id=? AND attempt_id=? AND state IN ('LEASED','REQUEST_STARTED')
        """, (state, category, ready_at, repairs, transients, result_hash, session, p, aid, attempt))
        if updated.rowcount != 1:
            raise RuntimeError("attempt no longer owns its job")
        db.execute("UPDATE attempts SET state=?,reason=?,finished_at=?,receipt_sha256=? WHERE attempt_id=?",
                   (category, detail, utc(), receipt_hash, attempt))
        self._event(db, category, p, aid, attempt, detail)

    def completed(self, job, receipt_hash, result_hash, session, *, recovered=False):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self._finish(db, job, "COMPLETED", "COMPLETED", receipt_hash=receipt_hash,
                         result_hash=result_hash, session=session, detail="recovered_file" if recovered else None)

    def failed(self, job, category, detail, *, receipt_hash=None, retry_after=None, now=None):
        now = time.time() if now is None else now
        state, delay, repairs, transients = category, 0, 0, 0
        if category in PAUSE_ERRORS:
            state = "PENDING"
        elif category == "INVALID_SCHEMA" and job["repairs"] < 1:
            state, repairs = "PENDING", 1
        elif category in {"TRANSIENT_RATE_LIMIT", "NETWORK_TRANSIENT"}:
            if job["transients"] < 2 and (retry_after is None or retry_after <= 300):
                state, transients = "PENDING", 1
                delay = max(retry_after or 0, 5 * 2 ** job["transients"])
            else:
                state, category = "PENDING", "FATAL_PROVIDER_ERROR"
                detail = f"transient_retry_budget_or_delay_exceeded:{detail}"
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if category in PAUSE_ERRORS:
                self._provider_state(db, job["provider"], category, detail,
                                     "exhausted" if category == "HARD_QUOTA_EXHAUSTED" else None)
            elif category == "TRANSIENT_RATE_LIMIT":
                db.execute("UPDATE providers SET backoff_until=max(backoff_until,?) WHERE provider=?",
                           (now + delay, job["provider"]))
            self._finish(db, job, state, category, detail=detail, ready_at=now + delay if delay else 0,
                         repairs=repairs, transients=transients, receipt_hash=receipt_hash)

    def stale_jobs(self):
        with self.connect(readonly=True) as db:
            return [dict(row) for row in db.execute("SELECT * FROM jobs WHERE state IN ('LEASED','REQUEST_STARTED')")]

    def accepted_snapshot(self):
        with self.connect(readonly=True) as db:
            return [dict(row) for row in db.execute("""
                SELECT j.*,a.receipt_sha256 FROM jobs j JOIN attempts a USING (attempt_id)
                WHERE j.state='COMPLETED' ORDER BY j.provider,j.assignment_id
            """)]

    def status(self):
        with self.connect(readonly=True) as db:
            db.execute("BEGIN")
            providers = {row["provider"]: dict(row) for row in db.execute("SELECT * FROM providers")}
            counts = defaultdict(dict)
            for p, state, n in db.execute("SELECT provider,state,count(*) FROM jobs GROUP BY 1,2"):
                counts[p][state] = n
            active = Counter()
            running = db.execute("""
                SELECT j.provider,j.assignment_id,a.attempt_id,a.pid,a.start_ticks
                FROM jobs j JOIN attempts a USING (attempt_id)
                WHERE j.state='REQUEST_STARTED' AND a.pid IS NOT NULL
            """).fetchall()
        for p, aid, attempt, pid, ticks in running:
            if parallel.is_owned_process_alive(pid, ticks, run_id=RUN_ID, worker_id=attempt,
                                               item_id=aid, provider=p):
                active[p] += 1
        return {
            p: {**info, "completed": counts[p].get("COMPLETED", 0),
                "pending": counts[p].get("PENDING", 0),
                "in_progress": sum(counts[p].get(s, 0) for s in ACTIVE),
                "active_sessions": active[p], "states": counts[p]}
            for p, info in providers.items()
        }

    def next_ready_at(self):
        with self.connect(readonly=True) as db:
            return db.execute("SELECT min(max(j.ready_at,p.backoff_until)) FROM jobs j JOIN providers p USING(provider) "
                              "WHERE j.state='PENDING' AND p.state='READY'").fetchone()[0]


def prepare(root: Path, directory: Path) -> dict:
    manifest, packets = protocol.frozen_inputs(root)
    if (directory / RUN_MANIFEST).exists():
        assignment_manifest, bound = load_run(root, directory)
        if assignment_manifest != json.loads(json.dumps(manifest)):
            raise ValueError("frozen assignments changed")
        return bound
    paths = {aid: Path("packets") / f"{aid}.json" for aid in packets}
    for aid, path in paths.items():
        write_json(directory / path, packets[aid])
    for provider in PROVIDERS:
        write_json(directory / "queues" / f"{provider}.json", {"provider": provider, "assignment_ids": sorted(packets)})
    parallel.atomic_write_private_text(directory / PROMPT_PATH, protocol.PROMPT)
    write_json(directory / SCHEMA_PATH, protocol.SCHEMA)
    write_json(directory / ASSIGNMENTS_PATH, manifest)
    Checkpoint(directory).initialize(packets)
    artifacts = [ASSIGNMENTS_PATH, PROMPT_PATH, SCHEMA_PATH, *paths.values(),
                 *(Path("queues") / f"{p}.json" for p in PROVIDERS)]
    run = {
        "run_id": RUN_ID, "schema_version": protocol.VERSION, "prepared_at_utc": utc(),
        "graph_version": protocol.GRAPH_VERSION, "effort": protocol.EFFORT, "model_pins": protocol.MODELS,
        "counts": manifest["counts"], "planned_reviews": len(PROVIDERS) * len(packets),
        "max_sessions_per_provider": MAX_SLOTS, "max_sessions_total": GLOBAL_SLOTS,
        "gemini_isolation": parallel.check_provider_isolation_capability("gemini", accept_unisolated_gemini_risk=True),
        "reject_detected_tool_use": True, "input_sha256": manifest["input_sha256"],
        "frozen_artifacts_sha256": {str(path): sha256_file(directory / path) for path in artifacts},
        "source_sha256": _source_hashes(root),
    }
    write_json(directory / RUN_MANIFEST, run)
    return run


def load_run(root: Path, directory: Path, *, verify_inputs=False) -> tuple[dict, dict]:
    run = read_json(directory / RUN_MANIFEST)
    if (run["run_id"] != RUN_ID or run["model_pins"] != protocol.MODELS or
            run["effort"] != protocol.EFFORT or run["source_sha256"] != _source_hashes(root)):
        raise ValueError("run identity, model pins, or source hashes changed")
    if verify_inputs:
        for path, sha in run["input_sha256"].items():
            if sha256_file(root / path) != sha:
                raise ValueError(f"frozen input SHA-256 mismatch: {path}")
    for path, sha in run["frozen_artifacts_sha256"].items():
        if sha256_file(directory / path) != sha:
            raise ValueError(f"frozen run SHA-256 mismatch: {path}")
    manifest = read_json(directory / ASSIGNMENTS_PATH)
    if manifest["input_sha256"] != run["input_sha256"]:
        raise ValueError("inputs do not match frozen assignment manifest")
    Checkpoint(directory).verify_queues(manifest["assignments"])
    return manifest, run


def preflight(directory: Path, db: Checkpoint, adapter: parallel.StreamingCLIAdapter, resume=()):
    probes = {}
    for provider in PROVIDERS:
        cmd = adapter.build_command(provider, Path("/tmp"), Path("/tmp/unused"))
        if shutil.which(cmd[0]) is None:
            db.provider_state(provider, "FATAL_PROVIDER_ERROR", "provider_cli_not_found")
            probes[provider] = {"status": "unavailable", "reason": "provider_cli_not_found"}
            continue
        if provider == "gpt" and not os.getenv("NINEROUTER_API_KEY"):
            db.provider_state(provider, "AUTH_OR_BILLING_BLOCKED", "router_key_missing_from_environment")
            probes[provider] = {"status": "unavailable", "reason": "router_key_missing_from_environment"}
            continue
        quota = parallel.probe_provider_quota(provider)
        quota = {key: quota[key] for key in ("status", "reason") if key in quota}
        db.observe_quota(provider, quota, resume=provider in resume)
        probes[provider] = quota
    result = {"checked_at_utc": utc(), "quota": probes, "checkpoint": db.status(), "model_calls": 0}
    write_json(directory / "preflight.json", result)
    return result


def _attempt_dir(directory: Path, job: dict) -> Path:
    return directory / "raw" / job["provider"] / job["attempt_id"]


def _result_path(directory: Path, job: dict) -> Path:
    return directory / "results" / job["provider"] / f'{job["assignment_id"]}.json'


def _raw_hashes(directory: Path, attempt_dir: Path) -> dict:
    return {str(p.relative_to(directory)): sha256_file(p) for p in sorted(attempt_dir.iterdir())
            if p.is_file() and p.name != "receipt.json"}


def _receipt(directory: Path, job: dict, fields: dict) -> tuple[dict, str]:
    attempt_dir = _attempt_dir(directory, job)
    proxy = {"raw_sha256": _raw_hashes(directory, attempt_dir), **fields}
    path = attempt_dir / "receipt.json"
    write_json(path, proxy)
    return proxy, sha256_file(path)


def _verify_model(provider: str, result: dict):
    reported = result["reported_models"]
    verification = result["model_verification_status"]
    parallel._verify_resolved_model_matches(provider, reported, model_verification_status=verification)
    pin = protocol.MODELS[provider]
    if (result["model_id"] != pin or (reported and reported != [pin])
            or (result.get("reported_effort") or protocol.EFFORT).lower() != protocol.EFFORT):
        raise ValueError("reported reviewer model or effort differs from frozen pin")
    if not isinstance(result.get("session_id"), str) or not result["session_id"].strip():
        raise ValueError("provider session ID missing")


def _record(directory: Path, job: dict, packet: dict, response: dict, *, raw_sha: dict,
            receipt_hash: str, result=None) -> dict:
    provider, attempt = job["provider"], job["attempt_id"]
    return {
        "review": result if result is not None else protocol.validate_output(response["output_text"], packet),
        "provenance": {
            "run_id": RUN_ID, "provider": provider, "model": response["model_id"],
            "model_verification_status": response["model_verification_status"],
            "session_id": response["session_id"], "configured_effort": protocol.EFFORT,
            "reported_effort": response.get("reported_effort"), "attempt_id": attempt,
            "finished_at_utc": response["finished_at_utc"],
            "text_sha256": packet["annotation_text_sha256"],
            "input_packet_sha256": sha256_file(directory / "packets" / f"{job['assignment_id']}.json"),
            "prompt_sha256": sha256_file(directory / PROMPT_PATH), "raw_sha256": raw_sha,
            "attempt_receipt_sha256": receipt_hash, "tool_use_detected": False,
        },
    }


def _check_result(directory: Path, job: dict, expected_receipt=None, expected_result=None) -> tuple[dict, str, str]:
    provider, attempt = job["provider"], job["attempt_id"]
    path = _result_path(directory, job)
    result_hash = sha256_file(path)
    result = read_json(path)
    prov = result["provenance"]
    attempt_dir = _attempt_dir(directory, job)
    receipt_path = attempt_dir / "receipt.json"
    receipt_hash = sha256_file(receipt_path)
    receipt = read_json(receipt_path)
    packet_path = directory / "packets" / f"{job['assignment_id']}.json"
    raw = _raw_hashes(directory, attempt_dir)
    if (expected_result and expected_result != result_hash or expected_receipt and expected_receipt != receipt_hash
            or prov["attempt_id"] != attempt or prov["provider"] != provider or prov["run_id"] != RUN_ID
            or prov["model"] != protocol.MODELS[provider] or prov["configured_effort"] != protocol.EFFORT
            or prov["session_id"] != receipt["session_id"] or receipt["model_id"] != prov["model"]
            or prov["attempt_receipt_sha256"] != receipt_hash or raw != receipt["raw_sha256"]
            or raw != prov["raw_sha256"] or receipt["tool_use_detected"] is not False
            or any(str((attempt_dir / f"{attempt}.{suffix}").relative_to(directory)) not in raw
                   for suffix in ("stdout.raw", "stderr.txt"))
            or receipt["classification"] != "COMPLETED"
            or prov["input_packet_sha256"] != sha256_file(packet_path)
            or prov["prompt_sha256"] != sha256_file(directory / PROMPT_PATH)):
        raise ValueError("accepted review provenance or artifact hash mismatch")
    _verify_model(provider, receipt)
    protocol.validate_output(json.dumps(result["review"]), read_json(packet_path))
    return result, result_hash, receipt_hash


def _recover(db: Checkpoint):
    directory = db.directory
    # Check exact environment markers, including subprocesses spawned before a PID checkpoint.
    orphans = set()
    for child in Path("/proc").iterdir():
        if child.name.isdigit():
            marks = parallel._read_proc_environ_markers(int(child.name))
            if marks.get("PHASE5_PARALLEL_RUN_ID") == RUN_ID:
                orphans.add(marks.get("PHASE5_PARALLEL_WORKER_ID"))
    for job in db.stale_jobs():
        attempt = job["attempt_id"]
        if attempt in orphans:
            db.provider_state(job["provider"], "ORPHAN_PROCESS", "prior_owned_process_still_alive")
            continue
        if job["state"] == "LEASED":
            with db.connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                db._finish(conn, job, "PENDING", "STALE_PRE_REQUEST_LEASE")
        elif _result_path(directory, job).is_file():
            result, result_sha, receipt_sha = _check_result(directory, job)
            db.completed(job, receipt_sha, result_sha, result["provenance"]["session_id"], recovered=True)
        else:
            attempt_dir = parallel.ensure_private_dir(_attempt_dir(directory, job))
            original = attempt_dir / "receipt.json"
            if original.exists():
                # Preserve the original provider receipt when death occurs before queue commit.
                receipt_sha = sha256_file(original)
            else:
                _, receipt_sha = _receipt(directory, job, {"classification": "UNKNOWN_OUTCOME",
                                                          "interrupted_before_receipt": True})
            db.failed(job, "UNKNOWN_OUTCOME", "interrupted_after_request_checkpoint", receipt_hash=receipt_sha)


def _provider_failure(response: dict) -> tuple[str, str, int | None] | None:
    timed_out = response["timed_out"] or response["terminated_by_stop"]
    if response["tool_use_detected"]:
        return "FATAL_PROVIDER_ERROR", "tool_use_or_workdir_leakage_detected", None
    if timed_out:
        return "UNKNOWN_OUTCOME", "interrupted_or_timed_out_after_request_checkpoint", None
    diagnostics = parallel._cli_error_diagnostics(response["stdout_text"], response["stderr_text"])
    # AGY also emits explicit quota refusals as plain diagnostic text.
    agy_quota = response["provider"] == "gemini" and any(
        "individual quota reached" in message.lower() for message in diagnostics[0]
    )
    if response["exit_code"] == 0 and not diagnostics[3] and not agy_quota:
        return None
    category, detail, retry_after = parallel.classify_error(
        exit_code=response["exit_code"], stdout_text=response["stdout_text"],
        stderr_text=response["stderr_text"], timed_out=False,
        now_dt=parallel._parse_iso(response["finished_at_utc"]),
    )
    no_connection = any(
        any(marker in msg.lower() for marker in
            ("connection refused", "econnrefused", "temporary failure in name resolution"))
        for msg in diagnostics[0]
    )
    if category == "NETWORK_TRANSIENT" and not no_connection:
        return "UNKNOWN_OUTCOME", "ambiguous_transport_failure_after_request_checkpoint", None
    return category, detail, retry_after


def run_one(db: Checkpoint, adapter, job: dict, stop: threading.Event):
    directory = db.directory
    provider, aid, attempt = (job[k] for k in ("provider", "assignment_id", "attempt_id"))
    packet = read_json(directory / "packets" / f"{aid}.json")
    prompt = (directory / PROMPT_PATH).read_text(encoding="utf-8")
    if job["repairs"]:
        prompt += "\nValidation retry. Double-check the exact field names and evidence offsets before returning JSON.\n"
    prompt += "\nAssignment packet (JSON):\n" + json.dumps(packet, ensure_ascii=False, sort_keys=True) + "\n"
    attempt_dir = parallel.ensure_private_dir(_attempt_dir(directory, job))
    if stop.is_set():
        with db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            db._finish(conn, job, "PENDING", "STOPPED_BEFORE_REQUEST")
        return
    if not db.request_started(job):
        return
    try:
        response = adapter.invoke_streaming(
            provider=provider, prompt_stdin=prompt, attempt_dir=attempt_dir, attempt_id=attempt,
            run_id=RUN_ID, worker_id=attempt, item_id=aid, timeout_seconds=600,
            on_process_started=lambda pid, ticks: db.process_started(attempt, pid, ticks),
        )
    except Exception as exc:
        _, receipt_sha = _receipt(directory, job, {"classification": "UNKNOWN_OUTCOME",
                                                  "local_error_type": type(exc).__name__})
        db.failed(job, "UNKNOWN_OUTCOME", "adapter_exception_after_request_checkpoint", receipt_hash=receipt_sha)
        return

    stdout_path = Path(response["raw_stdout_path"])
    if sha256_file(stdout_path) != response["raw_stdout_sha256"]:
        raise ValueError("adapter raw stdout hash mismatch")
    stderr_path = attempt_dir / f"{attempt}.stderr.txt"
    if response.get("raw_stderr_path") is None:
        parallel.atomic_write_private_bytes(stderr_path, b"")
    failure = _provider_failure(response)
    result = None
    if failure is None:
        try:
            _verify_model(provider, response)
        except (ValueError, RuntimeError) as exc:
            failure = ("FATAL_PROVIDER_ERROR", str(exc), None)
        else:
            try:
                result = protocol.validate_output(response["output_text"], packet)
            except (ValueError, RecursionError) as exc:
                failure = ("INVALID_SCHEMA", str(exc), None)

    receipt_fields = (
        "exit_code", "timed_out", "terminated_by_stop", "started_at_utc", "finished_at_utc", "model_id",
        "reported_models", "model_verification_status", "reported_effort", "session_id",
        "execution_policy", "tool_free_guaranteed", "tool_use_detected", "tool_events",
        "tool_names", "tool_invocation_counts", "tool_invocation_total", "token_usage",
    )
    receipt, receipt_sha = _receipt(directory, job, {
        **{key: response.get(key) for key in receipt_fields},
        "classification": failure[0] if failure else "COMPLETED",
        "detail": failure[1] if failure else None,
    })
    if failure:
        category, detail, retry_after = failure
        db.failed(job, category, detail, receipt_hash=receipt_sha, retry_after=retry_after)
        return

    path = _result_path(directory, job)
    record = _record(directory, job, packet, response, raw_sha=receipt["raw_sha256"],
                     receipt_hash=receipt_sha, result=result)
    write_json(path, record)
    result_sha = sha256_file(path)
    try:
        db.completed(job, receipt_sha, result_sha, response["session_id"])
    except sqlite3.IntegrityError:
        # Keep the rejected duplicate-session record private and out of accepted results.
        os.replace(path, attempt_dir / "rejected-duplicate-session.json")
        _, receipt_sha = _receipt(directory, job, {**{k: v for k, v in receipt.items() if k != "raw_sha256"},
                                                  "classification": "FATAL_PROVIDER_ERROR",
                                                  "detail": "duplicate_provider_session_id"})
        db.failed(job, "FATAL_PROVIDER_ERROR", "duplicate_provider_session_id", receipt_hash=receipt_sha)


def schedule(db: Checkpoint, adapter, stop: threading.Event):
    workers = {}
    with ThreadPoolExecutor(max_workers=GLOBAL_SLOTS) as pool:
        while True:
            active = Counter(workers.values())
            if not stop.is_set():
                for provider in PROVIDERS:
                    for _ in range(MAX_SLOTS - active[provider]):
                        job = db.claim(provider)
                        if job is None:
                            break
                        workers[pool.submit(run_one, db, adapter, job, stop)] = provider
            if not workers:
                next_ready = db.next_ready_at()
                if stop.is_set() or next_ready is None:
                    return
                stop.wait(max(0, min(5, next_ready - time.time())))
                continue
            done, _ = wait(workers, timeout=1, return_when=FIRST_COMPLETED)
            for future in done:
                provider = workers.pop(future)
                try:
                    future.result()
                except Exception as exc:
                    db.provider_state(provider, "FATAL_PROVIDER_ERROR", f"worker_checkpoint_error:{type(exc).__name__}")
                    print(f"{utc()} {provider} worker checkpoint error: {type(exc).__name__}", flush=True)


def score(root: Path, directory: Path):
    report_dir = root / REPORT_PATH
    with exclusive(directory / "report.lock"):
        manifest, run = load_run(root, directory)
        db = Checkpoint(directory)
        reviews = defaultdict(dict)
        committed = db.accepted_snapshot()
        hash_index = []
        for job in committed:
            record, result_sha, receipt_sha = _check_result(directory, job, job["receipt_sha256"], job["result_sha256"])
            reviews[job["assignment_id"]][job["provider"]] = record["review"]["verdict"]
            hash_index.append([job["provider"], job["assignment_id"], result_sha, receipt_sha])
        result = {
            "run_id": RUN_ID, "scored_at_utc": utc(), "graph_version": run["graph_version"],
            "taxonomy_version": manifest["taxonomy_version"], "text_scope": protocol.SCOPE,
            "counts": run["counts"], "planned_reviews": run["planned_reviews"],
            "accepted_reviews": len(committed),
            "model_pins": run["model_pins"], "effort": run["effort"],
            "provenance_limits": {
                "gpt": "The CLI may expose only the configured alias.",
                "gemini": "Tool isolation is unguaranteed. Detected tool activity is rejected.",
            },
            **scoring.summarize(manifest, reviews),
        }
        scoring.write_report(report_dir, result, {
            "run_id": RUN_ID, "scored_at_utc": result["scored_at_utc"],
            "input_sha256": {**run["input_sha256"], **run["source_sha256"]},
            "run_manifest_sha256": sha256_file(directory / RUN_MANIFEST),
            "assignment_manifest_sha256": sha256_file(directory / ASSIGNMENTS_PATH),
            "prompt_sha256": sha256_file(directory / PROMPT_PATH),
            "schema_sha256": sha256_file(directory / SCHEMA_PATH),
            "verified_accepted_snapshot_sha256": protocol._sha256_json(hash_index),
            "verified_accepted_review_count": len(committed),
        })
        return {"accepted_reviews": len(committed), "planned_reviews": run["planned_reviews"],
                "complete_triplets": result["agreement"]["complete_triplets"], "report_dir": str(report_dir)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("dry-run", "preflight", "start", "status", "score"))
    parser.add_argument("--accept-unisolated-gemini-risk", action="store_true")
    parser.add_argument("--resume-provider", action="append", choices=PROVIDERS, default=[])
    args = parser.parse_args(argv)
    root = Path.cwd().resolve()
    directory = root / RUN_PATH
    if args.command == "status":
        print(json.dumps(Checkpoint(directory).status(), indent=2))
        return
    if args.command == "score":
        print(json.dumps(score(root, directory), indent=2))
        return
    if args.command in {"start", "preflight"} and not args.accept_unisolated_gemini_risk:
        parser.error("this frozen three-reviewer run requires --accept-unisolated-gemini-risk")
    os.umask(0o077)
    with exclusive(directory / MUTEX):
        if args.command == "dry-run":
            run = prepare(root, directory)
            summary = {**run["counts"], "planned_reviews": run["planned_reviews"],
                       "max_sessions_per_provider": MAX_SLOTS, "max_sessions_total": GLOBAL_SLOTS,
                       "actual_model_calls": 0}
            write_json(directory / "dry-run.json", summary)
            print(json.dumps(summary, indent=2))
            return
        _, run = load_run(root, directory, verify_inputs=True)
        adapter = parallel.StreamingCLIAdapter(accept_unisolated_gemini_risk=True)
        db = Checkpoint(directory)
        if args.command == "preflight":
            print(json.dumps(preflight(directory, db, adapter, args.resume_provider), indent=2))
            return
        launcher = {"run_id": RUN_ID, "pid": os.getpid(), "started_at_utc": utc(),
                    "run_manifest_sha256": sha256_file(directory / RUN_MANIFEST)}
        write_json(directory / "launcher.json", launcher)
        stop = threading.Event()

        def stop_launching(_signum, _frame):
            stop.set()

        signal.signal(signal.SIGTERM, stop_launching)
        signal.signal(signal.SIGINT, stop_launching)
        print(json.dumps(launcher), flush=True)
        preflight(directory, db, adapter, args.resume_provider)
        _recover(db)
        write_json(directory / "initial-status.json", db.status())
        print(json.dumps({"initial_status": db.status(), "planned_reviews": run["planned_reviews"]}), flush=True)
        schedule(db, adapter, stop)
        print(json.dumps({"final_status": db.status(), "scoring": score(root, directory)}), flush=True)


if __name__ == "__main__":
    main()
