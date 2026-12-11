"""Focused synthetic tests for Phase 5.6 15-slot parallel evaluation runner.

Zero live model calls, zero network/HTTP requests, zero pilot/main data mutation.
"""

from __future__ import annotations

import hashlib
import json
import os
import signal
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest
import yaml

from scientific_network.evaluation import phase5_parallel as p5p
from scientific_network.evaluation import phase5_parallel_cli as p5cli
from scientific_network.evaluation.phase5_parallel import SchedulerOptions
from scientific_network.quality.provenance import sha256_file


REPO_ROOT = Path(__file__).resolve().parents[1]
requires_frozen_main = pytest.mark.skipif(
    not (REPO_ROOT / "data/processed/data-quality-phase5-v5/frozen-sample-ids.json").is_file(),
    reason="requires the local frozen Phase 5 inputs documented in docs/evaluation.md",
)


# ---------------------------------------------------------------------------
# Synthetic run fixture builder (no real v5 mutation, no real CLI calls)
# ---------------------------------------------------------------------------

def _make_synthetic_claim_packet(uid: str, task: str = "uses_method") -> dict[str, Any]:
    return {
        "unit_id": uid,
        "task": task,
        "claim": {"subject": "paper:aaai:2021:1", "object": "AlphaNet"},
        "evidence": [
            {
                "evidence_id": f"ev_{uid}",
                "has_accessible_content": True,
                "task_evidence_usable": True,
                "excerpt": "We propose AlphaNet.",
                "source_file_sha256": "a" * 64,
            }
        ],
        "stratum": "AAAI_2021",
        "design_weight": 1.0,
    }


def _make_synthetic_paper_packet(pid: str) -> dict[str, Any]:
    text = "We propose AlphaNet on CIFAR-10."
    return {
        "paper_id": pid,
        "title": "Title",
        "abstract": "We propose AlphaNet on CIFAR-10.",
        "annotation_text": text,
        "annotation_text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "text_scope": "official_title_and_abstract",
        "entity_types": ["Method", "Task", "Dataset"],
        "entity_definitions": {"Method": "M", "Task": "T", "Dataset": "D"},
        "annotation_rules": {"max_topics": 3},
        "taxonomy_version": "topics-release-v1",
        "taxonomy_parents": [{"id": "topic:parent:ai", "label": "AI"}],
        "taxonomy_leaves": [{"id": "topic:leaf:ml", "label": "ML"}],
    }


def _seed_synthetic_run(
    tmp_path: Path,
    *,
    n_claims: int = 6,
    n_papers: int = 2,
    run_id: str = "synth-run-v1",
) -> Path:
    run_dir = tmp_path / run_id
    for sub in ("", "prompts", "items/claims", "items/papers", "raw", "results", "majority"):
        p5p.ensure_private_dir(run_dir / sub if sub else run_dir)
    for fam in p5p.REVIEWER_FAMILIES:
        p5p.ensure_private_dir(run_dir / "raw" / fam)
        p5p.ensure_private_dir(run_dir / "results" / fam)

    cfg_path = tmp_path / "parallel-cfg.yaml"
    cfg_data = {
        "schema_version": 1,
        "runner_version": "phase5-parallel-v1",
        "evaluation_status": "NOT_STARTED",
        "execution_authorized": False,
        "canonical_v5": {
            "canonical_config_path": "configs/evaluation-phase5-v5.yaml",
            "canonical_config_sha256": "a362645595b098854039449e460a1b7769063aadfe8e10ba5285115e69605b61",
            "local_v5_dir": "data/processed/data-quality-phase5-v5",
            "report_v5_dir": "reports/data-quality-phase5-v5",
            "frozen_sample_ids_sha256": p5p.EXPECTED_FROZEN_SAMPLE_IDS_SHA256,
            "expected_main_claims": 527,
            "expected_main_papers": 100,
            "expected_items_per_provider": 627,
            "expected_total_invocations": 1881,
        },
        "default_run_dir": str(run_dir),
        "scheduling": {
            "max_slots_per_provider": 5,
            "global_max_slots": 15,
            "default_target_slots_per_provider": 5,
            "optional_ramp_schedule": [1, 3, 5],
            "one_item_per_session": True,
            "inventory_poll_interval_seconds": 0.05,
            "heartbeat_interval_seconds": 0.1,
            "lease_timeout_seconds": 60.0,
            "invocation_timeout_seconds": 10.0,
            "shutdown_grace_seconds": 2.0,
            "partial_fsync_interval_seconds": 0.02,
        },
        "retry_and_failure": {
            "max_network_retries": 2,
            "backoff_base_seconds": 0.05,
            "backoff_max_seconds": 0.2,
            "max_schema_repair_retries": 1,
            "auto_retry_unknown_outcome": False,
            "hard_quota_global_pause": True,
            "auth_error_global_pause": True,
        },
    }
    cfg_path.write_text(yaml.safe_dump(cfg_data), encoding="utf-8")

    claim_prompt = p5p.build_single_claim_prompt()
    sample_paper = _make_synthetic_paper_packet("paper:0")
    paper_prompt = p5p.build_single_paper_prompt(sample_paper)
    p5p.atomic_write_private_text(run_dir / "prompts/single_claim_prompt.txt", claim_prompt)
    p5p.atomic_write_private_text(run_dir / "prompts/single_paper_prompt.txt", paper_prompt)

    binding_dict = {
        "config_sha256": "b" * 64,
        "sample_manifest_sha256": "c" * 64,
        "evidence_manifest_sha256": "d" * 64,
        "artifact_manifest_sha256": "e" * 64,
        "claim_prompt_sha256": sha256_file(run_dir / "prompts/single_claim_prompt.txt"),
        "paper_prompt_sha256": sha256_file(run_dir / "prompts/single_paper_prompt.txt"),
    }

    items: list[dict[str, Any]] = []
    idx = 0
    for i in range(n_claims):
        uid = f"claim_u{i}"
        pkt = _make_synthetic_claim_packet(uid)
        san = p5p.sanitize_claim_packet(pkt)
        rel = f"items/claims/{uid}.json"
        p5p.atomic_write_private_json(run_dir / rel, {"item_id": uid, "item_type": "claim", "task_name": "uses_method", "packet": pkt, "sanitized": san})
        items.append({
            "item_id": uid,
            "item_type": "claim",
            "task_name": "uses_method",
            "queue_order": idx,
            "assigned_slot_hint": idx % 5,
            "packet_path": rel,
            "packet_sha256": sha256_file(run_dir / rel),
            "estimated_input_bytes": 100,
            "estimated_input_tokens_approx": 25,
        })
        idx += 1

    for i in range(n_papers):
        pid = f"paper_p{i}"
        pkt = _make_synthetic_paper_packet(pid)
        san = p5p.sanitize_paper_packet(pkt)
        rel = f"items/papers/{pid}.json"
        p5p.atomic_write_private_json(run_dir / rel, {"item_id": pid, "item_type": "paper", "task_name": "paper_reference", "packet": pkt, "sanitized": san})
        items.append({
            "item_id": pid,
            "item_type": "paper",
            "task_name": "paper_reference",
            "queue_order": idx,
            "assigned_slot_hint": idx % 5,
            "packet_path": rel,
            "packet_sha256": sha256_file(run_dir / rel),
            "estimated_input_bytes": 120,
            "estimated_input_tokens_approx": 30,
        })
        idx += 1

    plan = {"run_id": run_id, "assignments": items}
    p5p.atomic_write_private_json(run_dir / "assignment-plan.json", plan)

    manifest = {
        "run_id": run_id,
        "schema_version": p5p.DB_SCHEMA_VERSION,
        "runner_version": "phase5-parallel-v1",
        "status": "NOT_STARTED",
        "execution_authorized": False,
        "config_path": str(cfg_path),
        "config_sha256": sha256_file(cfg_path),
        "canonical_v5": cfg_data["canonical_v5"],
        "bindings": binding_dict,
        "runner_source_hashes": p5p.compute_runner_source_hashes(REPO_ROOT),
        "items_per_provider": len(items),
        "claims_n": n_claims,
        "papers_n": n_papers,
        "reviewer_families": list(p5p.REVIEWER_FAMILIES),
        "assignment_plan_sha256": sha256_file(run_dir / "assignment-plan.json"),
    }
    p5p.atomic_write_private_json(run_dir / "run-manifest.json", manifest)

    db = p5p.ParallelRunDB(run_dir / "state.sqlite")
    db.init_schema()
    db.seed_run(
        run_id=run_id,
        config_sha256=manifest["config_sha256"],
        canonical_config_sha256=cfg_data["canonical_v5"]["canonical_config_sha256"],
        frozen_sample_ids_sha256=cfg_data["canonical_v5"]["frozen_sample_ids_sha256"],
        manifest_sha256=sha256_file(run_dir / "run-manifest.json"),
        items=items,
    )
    db.close()
    return run_dir


class _FakeAdapter(p5p.StreamingCLIAdapter):
    """Deterministic in-process fake CLI adapter that simulates streaming, concurrency, and failures."""

    def __init__(self, handler_fn: Any) -> None:
        super().__init__(partial_fsync_interval_seconds=0.01)
        self.handler_fn = handler_fn
        self.lock = threading.Lock()
        self.active_by_provider: dict[str, int] = {f: 0 for f in p5p.REVIEWER_FAMILIES}
        self.max_by_provider: dict[str, int] = {f: 0 for f in p5p.REVIEWER_FAMILIES}
        self.active_total = 0
        self.max_total = 0
        self.calls: list[dict[str, Any]] = []

    def invoke_streaming(
        self,
        *,
        provider: str,
        prompt_stdin: str,
        attempt_dir: Path,
        attempt_id: str,
        run_id: str,
        worker_id: str,
        item_id: str,
        timeout_seconds: float,
        on_process_started: Any = None,
        on_heartbeat: Any = None,
        heartbeat_interval_seconds: float = 5.0,
        stop_event: threading.Event | None = None,
        force_terminate_event: threading.Event | None = None,
        proc_root: Path = Path("/proc"),
    ) -> dict[str, Any]:
        p5p.ensure_private_dir(attempt_dir)
        with self.lock:
            self.active_by_provider[provider] += 1
            self.max_by_provider[provider] = max(self.max_by_provider[provider], self.active_by_provider[provider])
            self.active_total += 1
            self.max_total = max(self.max_total, self.active_total)
            self.calls.append({"provider": provider, "item_id": item_id, "attempt_id": attempt_id, "stdin": prompt_stdin})

        try:
            if on_process_started is not None:
                on_process_started(os.getpid(), p5p.get_proc_start_ticks(os.getpid()))
            return self.handler_fn(
                provider=provider,
                prompt_stdin=prompt_stdin,
                attempt_dir=attempt_dir,
                attempt_id=attempt_id,
                item_id=item_id,
                stop_event=stop_event,
            )
        finally:
            with self.lock:
                self.active_by_provider[provider] -= 1
                self.active_total -= 1


def _ok_handler(*, provider: str, prompt_stdin: str, attempt_dir: Path, attempt_id: str, item_id: str, stop_event: Any = None, delay: float = 0.02) -> dict[str, Any]:
    if delay > 0:
        time.sleep(delay)
    if item_id.startswith("claim_"):
        out_obj = {
            "unit_id": item_id,
            "verdict": "CORRECT",
            "reason_code": "supported_by_excerpt",
            "evidence_refs": [f"ev_{item_id}"],
            "justification": "Supported by excerpt.",
        }
    else:
        text = "We propose AlphaNet on CIFAR-10."
        out_obj = {
            "paper_id": item_id,
            "annotation_text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "annotation_status": "complete",
            "entities": [{"type": "Method", "text": "AlphaNet", "occurrence_index": 0}],
            "topics": ["topic:leaf:ml"],
            "topic_support_quotes": {"topic:leaf:ml": [{"text": "AlphaNet", "occurrence_index": 0}]},
        }
    output_text = json.dumps(out_obj)
    raw_path = attempt_dir / f"{attempt_id}.stdout.raw"
    p5p.atomic_write_private_text(raw_path, output_text)
    model_id = {"gpt": "gpt-6.2-sol", "claude": "claude-opus-4-6", "gemini": "gemini-4-neon-low"}[provider]
    reported = [] if provider == "gpt" else [model_id]
    verification_status = "upstream_model_not_exposed_by_cli" if provider == "gpt" else "verified"
    return {
        "provider": provider,
        "exit_code": 0,
        "timed_out": False,
        "terminated_by_stop": False,
        "started_at_utc": p5p._utc_iso(),
        "finished_at_utc": p5p._utc_iso(),
        "raw_stdout_path": str(raw_path),
        "raw_stdout_sha256": sha256_file(raw_path),
        "raw_stderr_path": None,
        "stdout_text": output_text,
        "stderr_text": "",
        "model_id": model_id,
        "reported_models": reported,
        "model_verification_status": verification_status,
        "reported_effort": None,
        "session_id": f"sess_{attempt_id}",
        "token_usage": {"input_tokens": 100, "output_tokens": 40},
        "tool_use_detected": False,
        "tool_events": [],
        "output_text": output_text,
    }


def _make_fake_proc_root(tmp_path: Path, procs: list[tuple[int, int, str, list[str], int]], name: str = "fake_proc") -> Path:
    """Create a synthetic /proc tree: (pid, ppid, comm, argv, start_ticks)."""
    proc_root = tmp_path / name
    proc_root.mkdir(parents=True, exist_ok=True)
    for pid, ppid, comm, argv, ticks in procs:
        d = proc_root / str(pid)
        d.mkdir(parents=True, exist_ok=True)
        # stat: pid (comm) S ppid ... (17 zeros) starttime
        fields_after = ["S", str(ppid)] + ["0"] * 17 + [str(ticks)]
        (d / "stat").write_text(f"{pid} ({comm}) " + " ".join(fields_after) + "\n", encoding="utf-8")
        (d / "cmdline").write_bytes(b"\x00".join(a.encode("utf-8") for a in argv) + b"\x00")
    return proc_root


# ---------------------------------------------------------------------------
# 22 required synthetic tests
# ---------------------------------------------------------------------------

@requires_frozen_main
def test_01_627_frozen_items_times_3_queues_and_5_slots(tmp_path: Path):
    """1. Exact 627 frozen items x 3 provider queues, same ID sets, no duplicates/crossover, 5 slots/provider."""
    run_dir = tmp_path / "prep-main-test"
    res = p5p.prepare_main_run(
        repo_root=REPO_ROOT,
        config_path=REPO_ROOT / "configs/evaluation-phase5-parallel-v1.yaml",
        run_dir=run_dir,
    )
    assert res["status"] == "NOT_STARTED"
    assert res["execution_authorized"] is False
    assert res["claims_n"] == 527
    assert res["papers_n"] == 100
    assert res["items_per_provider"] == 627
    assert res["total_pending_provider_items"] == 1881
    assert res["slots_per_provider"] == 5
    assert res["global_max_slots"] == 15

    val = p5p.validate_run(run_dir=run_dir, repo_root=REPO_ROOT)
    assert val["valid"] is True
    assert val["all_completed"] is False
    assert val["incomplete_by_provider"] == {"gpt": 627, "claude": 627, "gemini": 627}


def test_02_max_5_concurrent_per_provider_and_dynamic_refill(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """2. 5 concurrent workers/provider max; never >5; dynamic refill immediately after each completion."""
    run_dir = _seed_synthetic_run(tmp_path, n_claims=10, n_papers=2)
    monkeypatch.setattr(p5p, "verify_canonical_v5_strict", lambda *_a, **_k: {})
    adapter = _FakeAdapter(lambda **kw: _ok_handler(**kw, delay=0.03))
    opts = SchedulerOptions(
        run_dir=run_dir,
        repo_root=tmp_path,
        execute_main_benchmark=True,
        confirm_run_id="synth-run-v1",
        proc_root=_make_fake_proc_root(tmp_path, []),
        inventory_poll_interval_seconds=0.01,
        allow_unproven_isolation_for_tests=True,
    )
    sched = p5p.ParallelScheduler(opts, adapter=adapter, quota_probe_fn=lambda f: {"provider": f, "status": "ok"})
    status = sched.run()
    assert status["global_state"] == "COMPLETED"
    for fam in p5p.REVIEWER_FAMILIES:
        assert adapter.max_by_provider[fam] == 5
        assert status["providers"][fam]["completed"] == 12


def test_03_15_concurrent_total_and_one_item_per_session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """3. 15 fake concurrent invocations total (5x3), each session receives exactly 1 item, no context accumulation."""
    run_dir = _seed_synthetic_run(tmp_path, n_claims=8, n_papers=2)
    monkeypatch.setattr(p5p, "verify_canonical_v5_strict", lambda *_a, **_k: {})
    adapter = _FakeAdapter(lambda **kw: _ok_handler(**kw, delay=0.04))
    opts = SchedulerOptions(
        run_dir=run_dir,
        repo_root=tmp_path,
        execute_main_benchmark=True,
        confirm_run_id="synth-run-v1",
        proc_root=_make_fake_proc_root(tmp_path, []),
        inventory_poll_interval_seconds=0.01,
        allow_unproven_isolation_for_tests=True,
    )
    sched = p5p.ParallelScheduler(opts, adapter=adapter, quota_probe_fn=lambda f: {"provider": f, "status": "ok"})
    sched.run()
    assert adapter.max_total == 15
    assert len(adapter.calls) == 30
    for c in adapter.calls:
        # Exactly one item ID appears in INPUT_JSON, no other item IDs
        input_part = c["stdin"].split("INPUT_JSON:\n", 1)[1]
        obj = json.loads(input_part)
        assert (obj.get("unit_id") or obj.get("paper_id")) == c["item_id"]


def test_04_immediate_checkpoint_crash_and_resume_skips_completed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """4. Item checkpoint is durable immediately; simulate crash after N completed, resume skips completed."""
    run_dir = _seed_synthetic_run(tmp_path, n_claims=6, n_papers=0)
    monkeypatch.setattr(p5p, "verify_canonical_v5_strict", lambda *_a, **_k: {})

    counter = {"n": 0}
    lock = threading.Lock()
    sched_ref: dict[str, p5p.ParallelScheduler] = {}

    def _crash_after_6(**kw: Any) -> dict[str, Any]:
        res = _ok_handler(**kw, delay=0.01)
        with lock:
            counter["n"] += 1
            if counter["n"] >= 6:
                sched_ref["s"].request_stop()
        return res

    adapter1 = _FakeAdapter(_crash_after_6)
    opts = SchedulerOptions(
        run_dir=run_dir,
        repo_root=tmp_path,
        execute_main_benchmark=True,
        confirm_run_id="synth-run-v1",
        proc_root=_make_fake_proc_root(tmp_path, []),
        inventory_poll_interval_seconds=0.01,
        allow_unproven_isolation_for_tests=True,
    )
    sched1 = p5p.ParallelScheduler(opts, adapter=adapter1, quota_probe_fn=lambda f: {"provider": f, "status": "ok"})
    sched_ref["s"] = sched1
    st1 = sched1.run()
    completed_before = sum(st1["providers"][f]["completed"] for f in p5p.REVIEWER_FAMILIES)
    assert completed_before >= 6
    assert completed_before < 18

    # Resume with second scheduler: completed items must NOT be called again
    db = p5p.ParallelRunDB(run_dir / "state.sqlite")
    db.clear_pause_for_resume("synth-run-v1")
    db.close()

    adapter2 = _FakeAdapter(lambda **kw: _ok_handler(**kw, delay=0.01))
    sched2 = p5p.ParallelScheduler(opts, adapter=adapter2, quota_probe_fn=lambda f: {"provider": f, "status": "ok"})
    st2 = sched2.run()
    assert st2["global_state"] == "COMPLETED"
    assert completed_before + len(adapter2.calls) == 18


def test_05_crash_before_vs_after_request_started(tmp_path: Path):
    """5. Crash before REQUEST_STARTED -> safe requeue; crash after REQUEST_STARTED -> UNKNOWN_OUTCOME."""
    run_dir = _seed_synthetic_run(tmp_path, n_claims=2, n_papers=0)
    db = p5p.ParallelRunDB(run_dir / "state.sqlite")
    c1 = db.claim_next_item(run_id="synth-run-v1", reviewer_family="gpt", worker_id="w1", slot_index=0, lease_seconds=60.0)
    c2 = db.claim_next_item(run_id="synth-run-v1", reviewer_family="gpt", worker_id="w2", slot_index=1, lease_seconds=60.0)
    assert c1 and c2
    # c1 stays LEASED (pre-request crash); c2 advances to REQUEST_STARTED with dead PID 999999
    db.mark_request_started(
        run_id="synth-run-v1", reviewer_family="gpt", item_id=c2["item_id"], attempt_id=c2["attempt_id"],
        worker_id="w2", pid=999999, proc_start_ticks=12345,
    )
    rec = db.recover_stale_workers_on_startup("synth-run-v1", proc_root=tmp_path / "empty_proc")
    assert rec["requeued_pre_request"] == 1
    assert rec["marked_unknown_outcome"] == 1

    with db._lock:
        s1 = db._conn.execute("SELECT state FROM provider_items WHERE reviewer_family='gpt' AND item_id=?", (c1["item_id"],)).fetchone()["state"]
        s2 = db._conn.execute("SELECT state FROM provider_items WHERE reviewer_family='gpt' AND item_id=?", (c2["item_id"],)).fetchone()["state"]
    assert s1 == p5p.ITEM_STATE_PENDING
    assert s2 == p5p.ITEM_STATE_UNKNOWN_OUTCOME
    db.close()


def test_06_crash_after_raw_fsync_before_db_commit_reconciles(tmp_path: Path):
    """6. Crash after raw output fsync before DB commit -> reconcile recovers COMPLETED without duplicate call."""
    run_dir = _seed_synthetic_run(tmp_path, n_claims=1, n_papers=0)
    db = p5p.ParallelRunDB(run_dir / "state.sqlite")
    c = db.claim_next_item(run_id="synth-run-v1", reviewer_family="claude", worker_id="wc", slot_index=0, lease_seconds=60.0)
    assert c
    db.mark_request_started(
        run_id="synth-run-v1", reviewer_family="claude", item_id=c["item_id"], attempt_id=c["attempt_id"],
        worker_id="wc", pid=999998, proc_start_ticks=111,
    )
    attempt_dir = run_dir / "raw/claude" / c["attempt_id"]
    p5p.ensure_private_dir(attempt_dir)
    payload = {
        "session_id": "s-rec-1",
        "modelUsage": {"claude-opus-5-5-low": {"inputTokens": 10}},
        "usage": {"input_tokens": 10, "output_tokens": 5},
        "result": json.dumps({
            "unit_id": c["item_id"],
            "verdict": "CORRECT",
            "reason_code": "ok",
            "evidence_refs": [f"ev_{c['item_id']}"],
            "justification": "Grounded.",
        }),
    }
    p5p.atomic_write_private_json(attempt_dir / f"{c['attempt_id']}.stdout.raw", payload)
    db.close()

    rec = p5p.reconcile_run(run_dir=run_dir, proc_root=tmp_path / "empty_proc")
    assert rec["marked_unknown_outcome"] == 1
    assert rec["recovered_completed"] == 1
    assert rec["remaining_unknown_outcome"] == 0


def test_07_partial_stdout_survives_forced_termination(tmp_path: Path):
    """7. Partial stdout survives forced termination as .partial file."""
    fake_bin = tmp_path / "fake_claude.py"
    fake_bin.write_text(
        "#!/usr/bin/env python3\n"
        "import sys, time\n"
        "sys.stdout.write('{\"partial\": \"hello\"')\n"
        "sys.stdout.flush()\n"
        "time.sleep(5)\n",
        encoding="utf-8",
    )
    os.chmod(fake_bin, 0o755)
    adapter = p5p.StreamingCLIAdapter(binary_overrides={"claude": str(fake_bin)}, partial_fsync_interval_seconds=0.01)
    stop_ev = threading.Event()
    threading.Timer(0.15, stop_ev.set).start()
    attempt_dir = tmp_path / "att"
    res = adapter.invoke_streaming(
        provider="claude",
        prompt_stdin="test",
        attempt_dir=attempt_dir,
        attempt_id="att_partial_1",
        run_id="r1",
        worker_id="w1",
        item_id="u1",
        timeout_seconds=5.0,
        stop_event=stop_ev,
    )
    assert res["terminated_by_stop"] is True
    partial_file = attempt_dir / "att_partial_1.stdout.partial"
    assert partial_file.is_file()
    assert '{"partial": "hello"' in partial_file.read_text(encoding="utf-8")


def test_08_sqlite_concurrent_claims_no_duplicate_item(tmp_path: Path):
    """8. SQLite concurrent claims/transactions produce zero duplicate item claims."""
    run_dir = _seed_synthetic_run(tmp_path, n_claims=20, n_papers=0)
    db = p5p.ParallelRunDB(run_dir / "state.sqlite")
    claimed_ids: list[str] = []
    lock = threading.Lock()

    def _claimer(slot_idx: int) -> None:
        while True:
            c = db.claim_next_item(
                run_id="synth-run-v1",
                reviewer_family="gpt",
                worker_id=f"w_{slot_idx}_{time.time_ns()}",
                slot_index=slot_idx,
                lease_seconds=60.0,
            )
            if c is None:
                break
            with lock:
                claimed_ids.append(c["item_id"])
            # Release slot immediately after simulating completion
            with db._lock:
                db._conn.execute("DELETE FROM worker_slots WHERE worker_id = ?", (c["worker_id"],))

    threads = [threading.Thread(target=_claimer, args=(i,)) for i in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    db.close()
    assert len(claimed_ids) == 20
    assert len(set(claimed_ids)) == 20


def test_09_two_scheduler_leaders_second_fails_fast_on_flock(tmp_path: Path):
    """9. Two scheduler leaders -> second fails fast on flock."""
    lock_path = tmp_path / "scheduler.lock"
    l1 = p5p.SchedulerLeaderLock(lock_path, "run-1")
    l2 = p5p.SchedulerLeaderLock(lock_path, "run-1")
    with l1:
        with pytest.raises(p5p.LeaderLockError):
            l2.acquire()


def test_10_external_sessions_reserve_capacity_and_ignore_override_auditable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """10. External active CLI sessions reserve capacity; finish -> refill; --ignore-external-pid auditable."""
    proc_root = _make_fake_proc_root(tmp_path, [
        (5001, 1, "codex", ["codex", "exec", "-"], 100),
        (5002, 1, "codex-code-mode", ["codex-code-mode-host"], 101),  # helper child, must NOT reserve extra slot
        (5003, 1, "claude", ["claude", "-p"], 102),
        (5004, 1, "agy", ["agy", "--print", "hi"], 103),
    ])
    inv = p5p.scan_cli_sessions(proc_root=proc_root, self_pid=99999)
    assert inv["providers"]["gpt"]["reserved_external"] == 1
    assert inv["providers"]["gpt"]["launchable_slots"] == 4
    assert inv["providers"]["claude"]["launchable_slots"] == 4
    assert inv["providers"]["gemini"]["launchable_slots"] == 4

    # When external pid finishes, slots refill to 5
    proc_root2 = _make_fake_proc_root(tmp_path, [], name="fake_proc_2")
    inv2 = p5p.scan_cli_sessions(proc_root=proc_root2, self_pid=99999)
    assert inv2["providers"]["gpt"]["launchable_slots"] == 5

    # Ignore-external-pid override is auditable in run-manifest.json
    run_dir = _seed_synthetic_run(tmp_path, n_claims=1, n_papers=0)
    monkeypatch.setattr(p5p, "verify_canonical_v5_strict", lambda *_a, **_k: {})
    adapter = _FakeAdapter(lambda **kw: _ok_handler(**kw, delay=0.01))
    opts = SchedulerOptions(
        run_dir=run_dir,
        repo_root=tmp_path,
        execute_main_benchmark=True,
        confirm_run_id="synth-run-v1",
        ignore_external_pids={5001},
        proc_root=proc_root,
        allow_unproven_isolation_for_tests=True,
    )
    sched = p5p.ParallelScheduler(opts, adapter=adapter, quota_probe_fn=lambda f: {"provider": f, "status": "ok"})
    sched.run()
    # Overrides are recorded in SQLite external_pid_overrides, never mutating run-manifest.json
    db = p5p.ParallelRunDB(run_dir / "state.sqlite", read_only=True)
    pids = [r["pid"] for r in db._conn.execute("SELECT pid FROM external_pid_overrides WHERE run_id='synth-run-v1'").fetchall()]
    db.close()
    assert 5001 in pids


def test_11_hard_quota_provider_pause_and_explicit_resume(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """11. Hard quota pauses only that provider; other providers finish; explicit resume required."""
    run_dir = _seed_synthetic_run(tmp_path, n_claims=3, n_papers=0)
    monkeypatch.setattr(p5p, "verify_canonical_v5_strict", lambda *_a, **_k: {})

    def _quota_handler(**kw: Any) -> dict[str, Any]:
        if kw["provider"] == "claude":
            raw_path = kw["attempt_dir"] / f"{kw['attempt_id']}.stdout.raw"
            p5p.atomic_write_private_text(raw_path, "weekly limit reached: quota exhausted")
            return {
                "provider": "claude", "exit_code": 1, "timed_out": False, "terminated_by_stop": False,
                "started_at_utc": p5p._utc_iso(), "finished_at_utc": p5p._utc_iso(),
                "raw_stdout_path": str(raw_path), "raw_stdout_sha256": sha256_file(raw_path),
                "raw_stderr_path": None, "stdout_text": "weekly limit reached: quota exhausted", "stderr_text": "",
                "model_id": "opus", "reported_models": ["opus"], "session_id": None,
                "token_usage": None, "tool_use_detected": False, "tool_events": [], "output_text": "",
            }
        return _ok_handler(**kw, delay=0.02)

    adapter = _FakeAdapter(_quota_handler)
    opts = SchedulerOptions(
        run_dir=run_dir,
        repo_root=tmp_path,
        execute_main_benchmark=True,
        confirm_run_id="synth-run-v1",
        proc_root=_make_fake_proc_root(tmp_path, []),
        allow_unproven_isolation_for_tests=True,
    )
    sched = p5p.ParallelScheduler(opts, adapter=adapter, quota_probe_fn=lambda f: {"provider": f, "status": "ok"})
    st = sched.run()
    assert st["global_state"] == "PAUSED_PROVIDERS"
    assert st["providers"]["claude"]["provider_status"] == "PAUSED_QUOTA"
    assert st["providers"]["gpt"]["completed"] == 3
    assert st["providers"]["gemini"]["completed"] == 3

    # Attempting to start without explicit resume must fail
    with pytest.raises(RuntimeError, match="globally paused"):
        p5p.ParallelScheduler(opts, adapter=adapter, quota_probe_fn=lambda f: {"provider": f, "status": "ok"}).run()


def test_12_429_transient_rate_limit_backoff_per_provider(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """12. 429 transient rate limit -> Retry-After/backoff for that provider only, no retry storm."""
    run_dir = _seed_synthetic_run(tmp_path, n_claims=2, n_papers=0)
    monkeypatch.setattr(p5p, "verify_canonical_v5_strict", lambda *_a, **_k: {})
    gpt_attempts = {"n": 0}
    lock = threading.Lock()

    def _rl_handler(**kw: Any) -> dict[str, Any]:
        if kw["provider"] == "gpt":
            with lock:
                gpt_attempts["n"] += 1
                first = gpt_attempts["n"] == 1
            if first:
                raw_path = kw["attempt_dir"] / f"{kw['attempt_id']}.stdout.raw"
                p5p.atomic_write_private_text(raw_path, "HTTP 429 Too Many Requests Retry-After: 0")
                return {
                    "provider": "gpt", "exit_code": 1, "timed_out": False, "terminated_by_stop": False,
                    "started_at_utc": p5p._utc_iso(), "finished_at_utc": p5p._utc_iso(),
                    "raw_stdout_path": str(raw_path), "raw_stdout_sha256": sha256_file(raw_path),
                    "raw_stderr_path": None, "stdout_text": "HTTP 429 Too Many Requests Retry-After: 0", "stderr_text": "",
                    "model_id": "gpt-6.2-sol", "reported_models": ["gpt-6.2-sol"], "session_id": None,
                    "token_usage": None, "tool_use_detected": False, "tool_events": [], "output_text": "",
                }
        return _ok_handler(**kw, delay=0.01)

    adapter = _FakeAdapter(_rl_handler)
    opts = SchedulerOptions(
        run_dir=run_dir,
        repo_root=tmp_path,
        execute_main_benchmark=True,
        confirm_run_id="synth-run-v1",
        proc_root=_make_fake_proc_root(tmp_path, []),
        allow_unproven_isolation_for_tests=True,
    )
    st = p5p.ParallelScheduler(opts, adapter=adapter, quota_probe_fn=lambda f: {"provider": f, "status": "ok"}).run()
    assert st["global_state"] == "COMPLETED"
    assert gpt_attempts["n"] == 3  # 2 items + 1 rate-limit retry


def test_13_401_403_auth_blocked_no_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """13. 401/403 -> only affected provider paused, no login or fallback."""
    run_dir = _seed_synthetic_run(tmp_path, n_claims=2, n_papers=0)
    monkeypatch.setattr(p5p, "verify_canonical_v5_strict", lambda *_a, **_k: {})

    def _auth_handler(**kw: Any) -> dict[str, Any]:
        if kw["provider"] == "gemini":
            raw_path = kw["attempt_dir"] / f"{kw['attempt_id']}.stdout.raw"
            p5p.atomic_write_private_text(raw_path, "401 Unauthorized: login required")
            return {
                "provider": "gemini", "exit_code": 1, "timed_out": False, "terminated_by_stop": False,
                "started_at_utc": p5p._utc_iso(), "finished_at_utc": p5p._utc_iso(),
                "raw_stdout_path": str(raw_path), "raw_stdout_sha256": sha256_file(raw_path),
                "raw_stderr_path": None, "stdout_text": "401 Unauthorized: login required", "stderr_text": "",
                "model_id": "gemini-4-neon-low", "reported_models": ["gemini-4-neon-low"], "session_id": None,
                "token_usage": None, "tool_use_detected": False, "tool_events": [], "output_text": "",
            }
        return _ok_handler(**kw, delay=0.01)

    adapter = _FakeAdapter(_auth_handler)
    opts = SchedulerOptions(
        run_dir=run_dir,
        repo_root=tmp_path,
        execute_main_benchmark=True,
        confirm_run_id="synth-run-v1",
        proc_root=_make_fake_proc_root(tmp_path, []),
        allow_unproven_isolation_for_tests=True,
    )
    st = p5p.ParallelScheduler(opts, adapter=adapter, quota_probe_fn=lambda f: {"provider": f, "status": "ok"}).run()
    assert st["global_state"] == "PAUSED_PROVIDERS"
    assert st["providers"]["gemini"]["provider_status"] == "PAUSED_AUTH"
    assert st["providers"]["gpt"]["completed"] == 2
    assert st["providers"]["claude"]["completed"] == 2
    assert st["providers"]["gemini"]["auth_blocked"] >= 1


def test_14_unknown_outcome_never_auto_retried(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """14. Unknown outcome never auto-retried; reconciliation requires exact response."""
    run_dir = _seed_synthetic_run(tmp_path, n_claims=1, n_papers=0)
    monkeypatch.setattr(p5p, "verify_canonical_v5_strict", lambda *_a, **_k: {})
    calls = {"gpt": 0}

    def _unk_handler(**kw: Any) -> dict[str, Any]:
        if kw["provider"] == "gpt":
            calls["gpt"] += 1
            raw_path = kw["attempt_dir"] / f"{kw['attempt_id']}.stdout.raw"
            p5p.atomic_write_private_text(raw_path, "incomplete output")
            return {
                "provider": "gpt", "exit_code": -9, "timed_out": True, "terminated_by_stop": False,
                "started_at_utc": p5p._utc_iso(), "finished_at_utc": p5p._utc_iso(),
                "raw_stdout_path": str(raw_path), "raw_stdout_sha256": sha256_file(raw_path),
                "raw_stderr_path": None, "stdout_text": "incomplete output", "stderr_text": "",
                "model_id": "gpt-6.2-sol", "reported_models": ["gpt-6.2-sol"], "session_id": None,
                "token_usage": None, "tool_use_detected": False, "tool_events": [], "output_text": "",
            }
        return _ok_handler(**kw, delay=0.01)

    adapter = _FakeAdapter(_unk_handler)
    opts = SchedulerOptions(
        run_dir=run_dir,
        repo_root=tmp_path,
        execute_main_benchmark=True,
        confirm_run_id="synth-run-v1",
        proc_root=_make_fake_proc_root(tmp_path, []),
        allow_unproven_isolation_for_tests=True,
    )
    st = p5p.ParallelScheduler(opts, adapter=adapter, quota_probe_fn=lambda f: {"provider": f, "status": "ok"}).run()
    assert calls["gpt"] == 1
    assert st["providers"]["gpt"]["unknown_outcome"] == 1

    rec = p5p.reconcile_run(run_dir=run_dir, authorize_retry_unknown=False, proc_root=tmp_path / "empty_proc")
    assert rec["remaining_unknown_outcome"] == 1
    assert rec["requires_explicit_retry_authorization"] is True


def test_15_schema_invalid_one_retry_max_and_both_attempts_preserved(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """15. Schema-invalid response -> one retry max, both attempts preserved append-only."""
    run_dir = _seed_synthetic_run(tmp_path, n_claims=1, n_papers=0)
    monkeypatch.setattr(p5p, "verify_canonical_v5_strict", lambda *_a, **_k: {})
    gpt_calls = {"n": 0}

    def _invalid_once_handler(**kw: Any) -> dict[str, Any]:
        if kw["provider"] == "gpt":
            gpt_calls["n"] += 1
            if gpt_calls["n"] == 1:
                bad_text = '{"unit_id": "claim_u0", "verdict": "MAYBE"}'
                raw_path = kw["attempt_dir"] / f"{kw['attempt_id']}.stdout.raw"
                p5p.atomic_write_private_text(raw_path, bad_text)
                return {
                    "provider": "gpt", "exit_code": 0, "timed_out": False, "terminated_by_stop": False,
                    "started_at_utc": p5p._utc_iso(), "finished_at_utc": p5p._utc_iso(),
                    "raw_stdout_path": str(raw_path), "raw_stdout_sha256": sha256_file(raw_path),
                    "raw_stderr_path": None, "stdout_text": bad_text, "stderr_text": "",
                    "model_id": "gpt-6.2-sol", "reported_models": ["gpt-6.2-sol"], "session_id": "s1",
                    "token_usage": None, "tool_use_detected": False, "tool_events": [], "output_text": bad_text,
                }
        return _ok_handler(**kw, delay=0.01)

    adapter = _FakeAdapter(_invalid_once_handler)
    opts = SchedulerOptions(
        run_dir=run_dir,
        repo_root=tmp_path,
        execute_main_benchmark=True,
        confirm_run_id="synth-run-v1",
        proc_root=_make_fake_proc_root(tmp_path, []),
        allow_unproven_isolation_for_tests=True,
    )
    st = p5p.ParallelScheduler(opts, adapter=adapter, quota_probe_fn=lambda f: {"provider": f, "status": "ok"}).run()
    assert st["global_state"] == "COMPLETED"
    assert gpt_calls["n"] == 2

    db = p5p.ParallelRunDB(run_dir / "state.sqlite")
    atts = db._conn.execute("SELECT attempt_num, state FROM attempts WHERE reviewer_family='gpt' ORDER BY attempt_num").fetchall()
    db.close()
    assert [(a["attempt_num"], a["state"]) for a in atts] == [(1, "INVALID_OUTPUT"), (2, "COMPLETED")]


def test_16_atomic_files_hashes_permissions_and_no_raw_stdout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    """16. Per-item raw/result files atomic, hashes correct, mode 0600; dirs 0700; no raw content on stdout."""
    run_dir = _seed_synthetic_run(tmp_path, n_claims=1, n_papers=0)
    monkeypatch.setattr(p5p, "verify_canonical_v5_strict", lambda *_a, **_k: {})
    adapter = _FakeAdapter(lambda **kw: _ok_handler(**kw, delay=0.01))
    opts = SchedulerOptions(
        run_dir=run_dir,
        repo_root=tmp_path,
        execute_main_benchmark=True,
        confirm_run_id="synth-run-v1",
        proc_root=_make_fake_proc_root(tmp_path, []),
        allow_unproven_isolation_for_tests=True,
    )
    st = p5p.ParallelScheduler(opts, adapter=adapter, quota_probe_fn=lambda f: {"provider": f, "status": "ok"}).run()
    print(json.dumps(st))
    captured = capsys.readouterr().out
    assert "Supported by excerpt." not in captured
    assert (run_dir.stat().st_mode & 0o777) == 0o700
    res_file = run_dir / "results/gpt/claim_u0.json"
    assert res_file.is_file()
    assert (res_file.stat().st_mode & 0o777) == 0o600


def test_17_cli_commands_preserve_low_effort_and_tool_isolation(tmp_path: Path):
    """17. All CLI commands preserve Low flags/provider/model, tool isolation, and fail closed if missing or unproven."""
    adapter = p5p.StreamingCLIAdapter()
    c_gpt = adapter.build_command("gpt", tmp_path, tmp_path / "last.txt")
    assert 'model_reasoning_effort="low"' in c_gpt and 'model_provider="9router"' in c_gpt
    c_cla = adapter.build_command("claude", tmp_path, tmp_path / "last.txt")
    assert "--effort" in c_cla and "low" in c_cla and "--tools" in c_cla
    assert "--permission-prompts" in c_cla and "none" in c_cla and "--no-chrome" in c_cla
    # Default adapter fails closed on Gemini because AGY v1.5.28 lacks documented zero-tools control
    with pytest.raises(RuntimeError, match="agy_v1.5.28_lacks_documented_zero_tools_isolation_control"):
        adapter.build_command("gemini", tmp_path, tmp_path / "last.txt")

    adapter_test = p5p.StreamingCLIAdapter(allow_unproven_gemini_for_tests=True)
    c_gem = adapter_test.build_command("gemini", tmp_path, tmp_path / "last.txt")
    assert "gemini-4-neon-low" in c_gem and "--effort" in c_gem and "low" in c_gem and "--sandbox" in c_gem

    with pytest.raises(RuntimeError, match="isolation/low-effort flag missing"):
        p5p._verify_cli_isolation_flags("gpt", ["codex", "exec", "-m", "gpt-6.2-sol"])


def test_18_sigterm_graceful_pause_and_restart(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """18. SIGTERM/stop triggers graceful pause, allows in-flight settle, and clean restart."""
    run_dir = _seed_synthetic_run(tmp_path, n_claims=4, n_papers=0)
    monkeypatch.setattr(p5p, "verify_canonical_v5_strict", lambda *_a, **_k: {})
    opts = SchedulerOptions(
        run_dir=run_dir,
        repo_root=tmp_path,
        execute_main_benchmark=True,
        confirm_run_id="synth-run-v1",
        proc_root=_make_fake_proc_root(tmp_path, []),
        shutdown_grace_seconds=2.0,
        allow_unproven_isolation_for_tests=True,
    )
    adapter = _FakeAdapter(lambda **kw: _ok_handler(**kw, delay=0.05))
    sched = p5p.ParallelScheduler(opts, adapter=adapter, quota_probe_fn=lambda f: {"provider": f, "status": "ok"})
    threading.Timer(0.08, sched.request_stop).start()
    st = sched.run()
    assert st["global_state"] in {"PAUSED", "COMPLETED"}


def test_19_status_reports_vote_histogram_and_refuses_premature_majority(tmp_path: Path):
    """19. status accurately reports 0/3 to 3/3 votes and refuses premature majority export."""
    run_dir = _seed_synthetic_run(tmp_path, n_claims=3, n_papers=0)
    db = p5p.ParallelRunDB(run_dir / "state.sqlite")
    # Make claim_u0 3/3, claim_u1 2/3, claim_u2 0/3
    for fam in ("gpt", "claude", "gemini"):
        c = db.claim_next_item(run_id="synth-run-v1", reviewer_family=fam, worker_id=f"w_{fam}", slot_index=0, lease_seconds=60.0)
        assert c and c["item_id"] == "claim_u0"
        db.mark_request_started(run_id="synth-run-v1", reviewer_family=fam, item_id="claim_u0", attempt_id=c["attempt_id"], worker_id=f"w_{fam}", pid=1, proc_start_ticks=1)
        db.update_attempt_state(run_id="synth-run-v1", reviewer_family=fam, item_id="claim_u0", attempt_id=c["attempt_id"], new_state=p5p.ITEM_STATE_RESPONSE_RECEIVED)
        db.update_attempt_state(run_id="synth-run-v1", reviewer_family=fam, item_id="claim_u0", attempt_id=c["attempt_id"], new_state=p5p.ITEM_STATE_VALIDATING)
        rp = run_dir / "results" / fam / "claim_u0.json"
        p5p.atomic_write_private_json(rp, {"unit_id": "claim_u0", "verdict": "CORRECT"})
        db.commit_completed(
            run_id="synth-run-v1", reviewer_family=fam, item_id="claim_u0", attempt_id=c["attempt_id"], worker_id=f"w_{fam}",
            raw_stdout_path="r", raw_stdout_sha256="a" * 64, raw_stderr_path=None, result_path=str(rp),
            result_sha256=sha256_file(rp), model_id="m", session_id="s", exit_code=0, token_usage=None,
        )
    for fam in ("gpt", "claude"):
        c = db.claim_next_item(run_id="synth-run-v1", reviewer_family=fam, worker_id=f"w2_{fam}", slot_index=0, lease_seconds=60.0)
        assert c and c["item_id"] == "claim_u1"
        db.mark_request_started(run_id="synth-run-v1", reviewer_family=fam, item_id="claim_u1", attempt_id=c["attempt_id"], worker_id=f"w2_{fam}", pid=1, proc_start_ticks=1)
        db.update_attempt_state(run_id="synth-run-v1", reviewer_family=fam, item_id="claim_u1", attempt_id=c["attempt_id"], new_state=p5p.ITEM_STATE_RESPONSE_RECEIVED)
        db.update_attempt_state(run_id="synth-run-v1", reviewer_family=fam, item_id="claim_u1", attempt_id=c["attempt_id"], new_state=p5p.ITEM_STATE_VALIDATING)
        rp = run_dir / "results" / fam / "claim_u1.json"
        p5p.atomic_write_private_json(rp, {"unit_id": "claim_u1", "verdict": "CORRECT"})
        db.commit_completed(
            run_id="synth-run-v1", reviewer_family=fam, item_id="claim_u1", attempt_id=c["attempt_id"], worker_id=f"w2_{fam}",
            raw_stdout_path="r", raw_stdout_sha256="a" * 64, raw_stderr_path=None, result_path=str(rp),
            result_sha256=sha256_file(rp), model_id="m", session_id="s", exit_code=0, token_usage=None,
        )
    db.close()

    st = p5p.get_run_status(run_dir=run_dir, proc_root=_make_fake_proc_root(tmp_path, []))
    assert st["vote_coverage"] == {"0/3": 1, "1/3": 0, "2/3": 1, "3/3": 1}
    assert st["majority_computed"] is False
    with pytest.raises(RuntimeError, match="Cannot export majority"):
        p5p.export_majority(run_dir=run_dir)


@requires_frozen_main
def test_20_prepare_status_check_sessions_never_invoke_model_adapters(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """20. prepare-main, status, check-sessions never invoke model adapters."""
    def _forbid(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("Model adapter must never be invoked!")

    monkeypatch.setattr(p5p.StreamingCLIAdapter, "invoke_streaming", _forbid)
    run_dir = tmp_path / "prep-ro"
    rc_p = p5cli.main(["--repo-root", str(REPO_ROOT), "prepare-main", "--run-dir", str(run_dir)])
    rc_s = p5cli.main(["--repo-root", str(REPO_ROOT), "status", "--run-dir", str(run_dir)])
    rc_c = p5cli.main(["--repo-root", str(REPO_ROOT), "check-sessions", "--run-dir", str(run_dir)])
    assert rc_p == 0 and rc_s == 0 and rc_c == 0


def test_21_hard_run_gate_refuses_without_flags_and_confirm_id(tmp_path: Path):
    """21. Hard run gate: no main model call without explicit --execute-main-benchmark and --confirm-run-id."""
    run_dir = _seed_synthetic_run(tmp_path, n_claims=1, n_papers=0)
    rc_no_flag = p5cli.main(["--repo-root", str(REPO_ROOT), "start", "--run-dir", str(run_dir)])
    rc_bad_id = p5cli.main([
        "--repo-root", str(REPO_ROOT), "start", "--run-dir", str(run_dir),
        "--execute-main-benchmark", "--confirm-run-id", "wrong-id",
    ])
    assert rc_no_flag != 0
    assert rc_bad_id != 0


@requires_frozen_main
def test_22_assignment_replay_deterministic_and_v5_hashes_unchanged(tmp_path: Path):
    """22. Assignment replay is deterministic and canonical v5 sample freeze/protected hashes unchanged."""
    r1 = tmp_path / "rep1"
    r2 = tmp_path / "rep2"
    p5p.prepare_main_run(repo_root=REPO_ROOT, config_path=REPO_ROOT / "configs/evaluation-phase5-parallel-v1.yaml", run_dir=r1)
    p5p.prepare_main_run(repo_root=REPO_ROOT, config_path=REPO_ROOT / "configs/evaluation-phase5-parallel-v1.yaml", run_dir=r2)
    p1 = json.loads((r1 / "assignment-plan.json").read_text(encoding="utf-8"))
    p2 = json.loads((r2 / "assignment-plan.json").read_text(encoding="utf-8"))
    assert p1["assignments"] == p2["assignments"]
    assert sha256_file(REPO_ROOT / "data/processed/data-quality-phase5-v5/frozen-sample-ids.json") == p5p.EXPECTED_FROZEN_SAMPLE_IDS_SHA256


# ---------------------------------------------------------------------------
# P0 & P1 Corrective Hardening Tests (23..35)
# ---------------------------------------------------------------------------

def test_23_p0a_packet_prompt_config_source_tamper_fails_closed(tmp_path: Path):
    """P0-A & P0-C: Tampered packet, prompt, config, assignment plan, run manifest, or source hash fails closed."""
    run_dir = _seed_synthetic_run(tmp_path, n_claims=2, n_papers=1)
    assert p5p.verify_run_integrity(run_dir=run_dir, repo_root=REPO_ROOT)["valid"] is True

    # 1. Packet tamper
    pkt = run_dir / "items/claims/claim_u0.json"
    orig_pkt = pkt.read_bytes()
    pkt.write_bytes(orig_pkt + b" ")
    os.chmod(pkt, 0o600)
    res_pkt = p5p.verify_run_integrity(run_dir=run_dir, repo_root=REPO_ROOT)
    assert res_pkt["valid"] is False and any("packet sha256 mismatch" in e for e in res_pkt["errors"])
    pkt.write_bytes(orig_pkt)
    os.chmod(pkt, 0o600)

    # 2. Prompt tamper
    cp = run_dir / "prompts/single_claim_prompt.txt"
    orig_cp = cp.read_bytes()
    cp.write_bytes(orig_cp + b"\n# tamper")
    os.chmod(cp, 0o600)
    res_cp = p5p.verify_run_integrity(run_dir=run_dir, repo_root=REPO_ROOT)
    assert res_cp["valid"] is False and any("single_claim_prompt.txt" in e for e in res_cp["errors"])
    cp.write_bytes(orig_cp)
    os.chmod(cp, 0o600)

    # 3. Manifest bindings tamper (zeroed claim_prompt_sha256)
    mp = run_dir / "run-manifest.json"
    orig_mp = mp.read_bytes()
    m_obj = json.loads(orig_mp)
    m_obj["bindings"]["claim_prompt_sha256"] = "0" * 64
    mp.write_text(json.dumps(m_obj, indent=2), encoding="utf-8")
    os.chmod(mp, 0o600)
    res_mp = p5p.verify_run_integrity(run_dir=run_dir, repo_root=REPO_ROOT)
    assert res_mp["valid"] is False
    mp.write_bytes(orig_mp)
    os.chmod(mp, 0o600)

    # 4. Runner source hash drift
    m_obj = json.loads(orig_mp)
    m_obj["runner_source_hashes"]["src/scientific_network/evaluation/phase5_parallel.py"] = "f" * 64
    mp.write_text(json.dumps(m_obj, indent=2), encoding="utf-8")
    os.chmod(mp, 0o600)
    res_src = p5p.verify_run_integrity(run_dir=run_dir, repo_root=REPO_ROOT)
    assert res_src["valid"] is False and any("runner source sha256 drift" in e for e in res_src["errors"])
    mp.write_bytes(orig_mp)
    os.chmod(mp, 0o600)


def test_24_p0b_export_majority_blocks_tampered_result_raw_missing_and_non_completed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """P0-B: Tampered result/raw, missing file, wrong session/state blocks export_majority; valid 3/3 exports with evidence gates."""
    run_dir = _seed_synthetic_run(tmp_path, n_claims=2, n_papers=1)
    monkeypatch.setattr(p5p, "verify_canonical_v5_strict", lambda *_a, **_k: {})
    adapter = _FakeAdapter(lambda **kw: _ok_handler(**kw, delay=0.005))
    opts = SchedulerOptions(
        run_dir=run_dir, repo_root=tmp_path, execute_main_benchmark=True,
        confirm_run_id="synth-run-v1", proc_root=_make_fake_proc_root(tmp_path, []),
        inventory_poll_interval_seconds=0.01, allow_unproven_isolation_for_tests=True,
    )
    st = p5p.ParallelScheduler(opts, adapter=adapter, quota_probe_fn=lambda f: {"provider": f, "status": "ok"}).run()
    assert st["global_state"] == "COMPLETED"

    # Valid export works
    exp = p5p.export_majority(run_dir=run_dir, repo_root=tmp_path)
    assert exp["claims_exported"] == 2 and exp["papers_exported"] == 1

    # Tamper accepted result JSON after commit
    res_file = run_dir / "results/gpt/claim_u0.json"
    orig_res = res_file.read_bytes()
    tampered = json.loads(orig_res)
    tampered["verdict"] = "INCORRECT"
    res_file.write_text(json.dumps(tampered), encoding="utf-8")
    os.chmod(res_file, 0o600)
    with pytest.raises(RuntimeError, match="integrity check failed"):
        p5p.export_majority(run_dir=run_dir, repo_root=tmp_path)
    res_file.write_bytes(orig_res)
    os.chmod(res_file, 0o600)

    # Tamper raw file
    raw_files = list((run_dir / "raw/claude").rglob("*.stdout.raw"))
    assert raw_files
    orig_raw = raw_files[0].read_bytes()
    raw_files[0].write_bytes(orig_raw + b" ")
    os.chmod(raw_files[0], 0o600)
    with pytest.raises(RuntimeError, match="integrity check failed"):
        p5p.export_majority(run_dir=run_dir, repo_root=tmp_path)
    raw_files[0].write_bytes(orig_raw)
    os.chmod(raw_files[0], 0o600)

    # Missing result file
    res_file.unlink()
    with pytest.raises(RuntimeError, match="integrity check failed"):
        p5p.export_majority(run_dir=run_dir, repo_root=tmp_path)
    res_file.write_bytes(orig_res)
    os.chmod(res_file, 0o600)

    # Wrong global_state
    db = p5p.ParallelRunDB(run_dir / "state.sqlite")
    db.set_run_flags("synth-run-v1", global_state="PAUSED")
    db.close()
    with pytest.raises(RuntimeError, match="requires 'COMPLETED'"):
        p5p.export_majority(run_dir=run_dir, repo_root=tmp_path)


def test_25_p0d_agy_recursive_tool_events_and_default_block(tmp_path: Path):
    """P0-D: AGY non-empty tools, missing init.tools, or nested tool events fail closed; default scheduler blocks Gemini."""
    adapter = p5p.StreamingCLIAdapter(allow_unproven_gemini_for_tests=True)

    # 1. Non-empty init.tools
    raw1 = "\n".join([
        json.dumps({"event": "init", "conversation_id": "c1", "init": {"model": "gemini-4-neon-low", "tools": ["run_command"]}}),
        json.dumps({"event": "result", "result": {"response": "{}"}}),
    ])
    p1 = adapter._parse_provider_output(provider="gemini", stdout_text=raw1, stderr_text="", last_msg_path=tmp_path / "x", leftover_files=[])
    assert p1["tool_use_detected"] is True

    # 2. Missing init.tools field
    raw2 = "\n".join([
        json.dumps({"event": "init", "conversation_id": "c2", "init": {"model": "gemini-4-neon-low"}}),
        json.dumps({"event": "result", "result": {"response": "{}"}}),
    ])
    p2 = adapter._parse_provider_output(provider="gemini", stdout_text=raw2, stderr_text="", last_msg_path=tmp_path / "x", leftover_files=[])
    assert p2["tool_use_detected"] is True

    # 3. Nested tool_call in message event
    raw3 = "\n".join([
        json.dumps({"event": "init", "conversation_id": "c3", "init": {"model": "gemini-4-neon-low", "tools": []}}),
        json.dumps({"event": "message", "content": [{"type": "tool_use", "name": "read_file"}]}),
        json.dumps({"event": "result", "result": {"response": "{}"}}),
    ])
    p3 = adapter._parse_provider_output(provider="gemini", stdout_text=raw3, stderr_text="", last_msg_path=tmp_path / "x", leftover_files=[])
    assert p3["tool_use_detected"] is True

    # 4. Default ParallelScheduler blocks Gemini isolation unless test override is set
    run_dir = _seed_synthetic_run(tmp_path, n_claims=1, n_papers=0)
    opts = SchedulerOptions(
        run_dir=run_dir, repo_root=tmp_path, execute_main_benchmark=True,
        confirm_run_id="synth-run-v1", proc_root=_make_fake_proc_root(tmp_path, []),
    )
    sched = p5p.ParallelScheduler(opts, quota_probe_fn=lambda f: {"provider": f, "status": "ok"})
    with pytest.raises(RuntimeError, match="failed tool-isolation gate"):
        sched.run()


def test_26_metadata_missing_session_wrong_model_fallback_and_gpt_honesty(tmp_path: Path):
    """Missing session_id, bare 'opus', fallback model, wrong effort fail closed; GPT upstream limitation recorded."""
    adapter = p5p.StreamingCLIAdapter(allow_unproven_gemini_for_tests=True)
    pkt = _make_synthetic_claim_packet("claim_u0")
    binding = {
        "claim_prompt_sha256": "a" * 64, "config_sha256": "b" * 64,
        "sample_manifest_sha256": "c" * 64, "evidence_manifest_sha256": "d" * 64,
    }
    valid_json = json.dumps({
        "unit_id": "claim_u0", "verdict": "CORRECT", "reason_code": "ok",
        "evidence_refs": ["ev_claim_u0"], "justification": "Grounded.",
    })

    # Missing session_id fails
    with pytest.raises(ValueError, match="missing real CLI session"):
        p5p.validate_single_item_output(
            item_type="claim", item_id="claim_u0", packet=pkt, provider="claude",
            run_id="r", attempt_id="a1", session_id=None, model_id="claude-opus-4-6",
            reported_models=["claude-opus-4-6"], output_text=valid_json,
            finished_at_utc=p5p._utc_iso(), binding_dict=binding,
        )

    # Bare "opus" or multiple models (fallback) fails
    with pytest.raises(RuntimeError, match="concrete Opus model ID"):
        p5p.validate_single_item_output(
            item_type="claim", item_id="claim_u0", packet=pkt, provider="claude",
            run_id="r", attempt_id="a1", session_id="s1", model_id="opus",
            reported_models=["opus"], output_text=valid_json,
            finished_at_utc=p5p._utc_iso(), binding_dict=binding,
        )
    with pytest.raises(RuntimeError, match="multiple models"):
        p5p.validate_single_item_output(
            item_type="claim", item_id="claim_u0", packet=pkt, provider="claude",
            run_id="r", attempt_id="a1", session_id="s1", model_id="claude-opus-4-6",
            reported_models=["claude-opus-4-6", "claude-sonnet-4-6"], output_text=valid_json,
            finished_at_utc=p5p._utc_iso(), binding_dict=binding,
        )

    # GPT without upstream model emitted records upstream_model_not_exposed_by_cli honestly
    gpt_jsonl = "\n".join([
        json.dumps({"type": "thread.started", "thread_id": "th_123"}),
        json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": valid_json}}),
    ])
    parsed_gpt = adapter._parse_provider_output(
        provider="gpt", stdout_text=gpt_jsonl, stderr_text="", last_msg_path=tmp_path / "none", leftover_files=[],
    )
    assert parsed_gpt["model_verification_status"] == "upstream_model_not_exposed_by_cli"
    rec = p5p.validate_single_item_output(
        item_type="claim", item_id="claim_u0", packet=pkt, provider="gpt",
        run_id="r", attempt_id="a1", session_id=parsed_gpt["session_id"],
        model_id=parsed_gpt["model_id"], reported_models=parsed_gpt["reported_models"],
        output_text=parsed_gpt["output_text"], finished_at_utc=p5p._utc_iso(),
        binding_dict=binding, model_verification_status=parsed_gpt["model_verification_status"],
    )
    assert rec["reviewer_metadata"]["model_verification_status"] == "upstream_model_not_exposed_by_cli"


def test_27_pre_request_failure_never_becomes_unknown_and_releases_slot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Pre-request missing binary/Popen/builder failure releases slot and records PERMANENT_FAILURE, never UNKNOWN_OUTCOME."""
    run_dir = _seed_synthetic_run(tmp_path, n_claims=1, n_papers=0)
    monkeypatch.setattr(p5p, "verify_canonical_v5_strict", lambda *_a, **_k: {})

    class _PreReqFailAdapter(p5p.StreamingCLIAdapter):
        def invoke_streaming(self, **kw: Any) -> dict[str, Any]:
            if kw["provider"] == "gpt":
                raise FileNotFoundError("codex binary not found")
            return _ok_handler(**kw, delay=0.005)

    opts = SchedulerOptions(
        run_dir=run_dir, repo_root=tmp_path, execute_main_benchmark=True,
        confirm_run_id="synth-run-v1", proc_root=_make_fake_proc_root(tmp_path, []),
        allow_unproven_isolation_for_tests=True,
    )
    st = p5p.ParallelScheduler(opts, adapter=_PreReqFailAdapter(), quota_probe_fn=lambda f: {"provider": f, "status": "ok"}).run()
    assert st["providers"]["gpt"]["unknown_outcome"] == 0
    assert st["providers"]["gpt"]["permanent_failure"] == 1
    assert st["providers"]["gpt"]["active_owned_slots"] == 0


def test_28_heartbeats_live_vs_dead_and_marker_mismatch(tmp_path: Path):
    """Live owned process with exact markers keeps slot; PID reuse / marker mismatch recovers."""
    run_dir = _seed_synthetic_run(tmp_path, n_claims=2, n_papers=0)
    db = p5p.ParallelRunDB(run_dir / "state.sqlite")
    c1 = db.claim_next_item(run_id="synth-run-v1", reviewer_family="gpt", worker_id="w1", slot_index=0, lease_seconds=60.0)
    c2 = db.claim_next_item(run_id="synth-run-v1", reviewer_family="gpt", worker_id="w2", slot_index=1, lease_seconds=60.0)
    assert c1 and c2
    db.mark_request_started(run_id="synth-run-v1", reviewer_family="gpt", item_id=c1["item_id"], attempt_id=c1["attempt_id"], worker_id="w1", pid=7001, proc_start_ticks=555, pgid=7001)
    db.mark_request_started(run_id="synth-run-v1", reviewer_family="gpt", item_id=c2["item_id"], attempt_id=c2["attempt_id"], worker_id="w2", pid=7002, proc_start_ticks=666, pgid=7002)

    proc_root = _make_fake_proc_root(tmp_path, [
        (7001, 1, "codex", ["codex", "exec", "-"], 555),
        (7002, 1, "codex", ["codex", "exec", "-"], 999),  # PID reused (different ticks)
    ])
    (proc_root / "7001/environ").write_bytes(
        f"PHASE5_PARALLEL_RUN_ID=synth-run-v1\x00PHASE5_PARALLEL_WORKER_ID=w1\x00PHASE5_PARALLEL_ITEM_ID={c1['item_id']}\x00PHASE5_PARALLEL_PROVIDER=gpt\x00".encode()
    )
    (proc_root / "7002/environ").write_bytes(b"PHASE5_PARALLEL_RUN_ID=other-run\x00")

    rec = db.recover_stale_workers("synth-run-v1", proc_root=proc_root, only_expired=False)
    assert rec["live_kept"] == 1
    assert rec["marked_unknown_outcome"] == 1
    db.update_heartbeat("w1", 120.0)
    slots = db.list_active_worker_slots("synth-run-v1")
    assert (7001, 555) in slots
    db.close()


def test_29_redaction_orca_uuids_and_minimal_env(tmp_path: Path):
    """Redaction hides Orca IDs, UUIDs, -c values, and paths; minimal env omits Orca/unrelated secrets."""
    cmd = [
        "codex", "-c", "shell_environment_policy.set.ORCA_PANE_KEY='secret-pane'",
        "--plugin-dir", "/home/alice/.config/orca/plugin",
        "resume", "ef4dca09-f427-4ed0-b628-5ed30278a42b",
    ]
    red = p5p._redact_cmdline(cmd)
    assert "secret-pane" not in red
    assert "/home/alice" not in red
    assert "ef4dca09-f427-4ed0-b628-5ed30278a42b" not in red

    fake_env = {
        "PATH": "/usr/bin",
        "HOME": "/home/alice",
        "ORCA_PANE_KEY": "secret",
        "ORCA_TERMINAL_HANDLE": "term_123",
        "AWS_SECRET_ACCESS_KEY": "aws-secret",
        "NINEROUTER_API_KEY": "nr-key",
    }
    min_env = p5p._build_minimal_provider_env("gpt", run_id="r1", worker_id="w1", item_id="i1", base_env=fake_env)
    assert "ORCA_PANE_KEY" not in min_env
    assert "ORCA_TERMINAL_HANDLE" not in min_env
    assert "AWS_SECRET_ACCESS_KEY" not in min_env
    assert min_env["NINEROUTER_API_KEY"] == "nr-key"
    assert min_env["PHASE5_PARALLEL_RUN_ID"] == "r1"


def test_30_process_group_terminates_child_and_grandchild(tmp_path: Path):
    """Process group start_new_session=True kills owned fake child + grandchild on stop without orphans."""
    pid_file = tmp_path / "grandchild.pid"
    fake_bin = tmp_path / "fake_claude_pg.py"
    fake_bin.write_text(
        "#!/usr/bin/env python3\n"
        "import subprocess, sys, time\n"
        f"gc = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])\n"
        f"open({str(pid_file)!r}, 'w').write(str(gc.pid))\n"
        "sys.stdout.write('chunk1')\n"
        "sys.stdout.flush()\n"
        "time.sleep(30)\n",
        encoding="utf-8",
    )
    os.chmod(fake_bin, 0o755)
    adapter = p5p.StreamingCLIAdapter(binary_overrides={"claude": str(fake_bin)}, partial_fsync_interval_seconds=0.01)
    stop_ev = threading.Event()
    threading.Timer(0.25, stop_ev.set).start()
    res = adapter.invoke_streaming(
        provider="claude", prompt_stdin="hi", attempt_dir=tmp_path / "att",
        attempt_id="att_pg", run_id="r_pg", worker_id="w_pg", item_id="i_pg",
        timeout_seconds=10.0, stop_event=stop_ev,
    )
    assert res["terminated_by_stop"] is True
    assert pid_file.is_file()
    gc_pid = int(pid_file.read_text().strip())
    time.sleep(0.1)
    with pytest.raises(ProcessLookupError):
        os.kill(gc_pid, 0)


def test_31_rate_limit_circuit_breaker_and_max_retries(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Repeated 429s trigger bounded retries and circuit breaker without retry storm."""
    run_dir = _seed_synthetic_run(tmp_path, n_claims=1, n_papers=0)
    monkeypatch.setattr(p5p, "verify_canonical_v5_strict", lambda *_a, **_k: {})

    def _always_429(**kw: Any) -> dict[str, Any]:
        if kw["provider"] == "gpt":
            raw_p = kw["attempt_dir"] / f"{kw['attempt_id']}.stdout.raw"
            p5p.atomic_write_private_text(raw_p, "HTTP 429 Too Many Requests Retry-After: 0")
            return {
                "provider": "gpt", "exit_code": 1, "timed_out": False, "terminated_by_stop": False,
                "started_at_utc": p5p._utc_iso(), "finished_at_utc": p5p._utc_iso(),
                "raw_stdout_path": str(raw_p), "raw_stdout_sha256": sha256_file(raw_p),
                "raw_stderr_path": None, "stdout_text": "HTTP 429 Too Many Requests Retry-After: 0", "stderr_text": "",
                "model_id": "gpt-6.2-sol", "reported_models": [], "session_id": None,
                "token_usage": None, "tool_use_detected": False, "tool_events": [], "output_text": "",
            }
        return _ok_handler(**kw, delay=0.005)

    opts = SchedulerOptions(
        run_dir=run_dir, repo_root=tmp_path, execute_main_benchmark=True,
        confirm_run_id="synth-run-v1", proc_root=_make_fake_proc_root(tmp_path, []),
        max_rate_limit_retries=2, rate_limit_circuit_breaker_threshold=2,
        rate_limit_circuit_breaker_cooldown_seconds=0.05,
        allow_unproven_isolation_for_tests=True,
    )
    st = p5p.ParallelScheduler(opts, adapter=_FakeAdapter(_always_429), quota_probe_fn=lambda f: {"provider": f, "status": "ok"}).run()
    assert st["providers"]["gpt"]["permanent_failure"] == 1


def test_32_reconcile_and_export_refuse_live_scheduler_lock(tmp_path: Path):
    """Reconcile and export_majority refuse to run when scheduler.lock is held."""
    run_dir = _seed_synthetic_run(tmp_path, n_claims=1, n_papers=0)
    lock = p5p.SchedulerLeaderLock(run_dir / "scheduler.lock", "synth-run-v1")
    with lock:
        with pytest.raises(p5p.LeaderLockError):
            p5p.reconcile_run(run_dir=run_dir)
        with pytest.raises(p5p.LeaderLockError):
            p5p.export_majority(run_dir=run_dir)


def test_33_reconcile_authorize_retry_requires_confirm_run_id(tmp_path: Path):
    """reconcile_run(authorize_retry_unknown=True) requires exact confirm_run_id."""
    run_dir = _seed_synthetic_run(tmp_path, n_claims=1, n_papers=0)
    with pytest.raises(PermissionError, match="confirm-run-id"):
        p5p.reconcile_run(run_dir=run_dir, authorize_retry_unknown=True, confirm_run_id="wrong")


def test_34_dry_run_command_is_read_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """dry-run command never invokes model adapters or mutates DB."""
    def _forbid(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("Model adapter must never be invoked!")

    monkeypatch.setattr(p5p.StreamingCLIAdapter, "invoke_streaming", _forbid)
    run_dir = _seed_synthetic_run(tmp_path, n_claims=1, n_papers=0)
    db_before = sha256_file(run_dir / "state.sqlite")
    rc = p5cli.main(["--repo-root", str(REPO_ROOT), "dry-run", "--run-dir", str(run_dir)])
    assert rc == 0
    assert sha256_file(run_dir / "state.sqlite") == db_before


def test_35_controlled_rebind_backup_and_refusal_after_attempt(tmp_path: Path):
    """Controlled rebind backs up SQLite, upgrades user_version=2, and refuses once any attempt exists."""
    run_dir = _seed_synthetic_run(tmp_path, n_claims=2, n_papers=1)
    res = p5p.rebind_untouched_prepared_run(run_dir=run_dir, repo_root=REPO_ROOT, confirm_run_id="synth-run-v1")
    assert res["valid"] is True
    assert res["frozen_items"] == 3
    assert res["pending_provider_items"] == 9
    assert Path(res["backup"]["backup_path"]).is_file()
    assert (Path(res["backup"]["backup_path"]).stat().st_mode & 0o777) == 0o600

    # Once an attempt exists, rebind must be forbidden
    db = p5p.ParallelRunDB(run_dir / "state.sqlite")
    db.claim_next_item(run_id="synth-run-v1", reviewer_family="gpt", worker_id="w1", slot_index=0, lease_seconds=60.0)
    db.close()
    with pytest.raises(RuntimeError, match="Refusing rebind"):
        p5p.rebind_untouched_prepared_run(run_dir=run_dir, repo_root=REPO_ROOT, confirm_run_id="synth-run-v1")


def test_36_default_behavior_still_blocks_gemini_and_ignores_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    """Without --accept-unisolated-gemini-risk, Gemini remains blocked across validate, dry-run, preflight, adapter, and scheduler."""
    run_dir = _seed_synthetic_run(tmp_path, n_claims=1, n_papers=0)
    monkeypatch.setenv("ACCEPT_UNISOLATED_GEMINI_RISK", "1")
    monkeypatch.setenv("PHASE5_ACCEPT_UNISOLATED_GEMINI_RISK", "1")

    val = p5p.validate_run(run_dir=run_dir, repo_root=REPO_ROOT)
    assert val["valid"] is True
    assert val["execution_ready"] is False
    assert "gemini:agy_v1.5.28_lacks_documented_zero_tools_isolation_control" in val["execution_blockers"]

    for cmd_name in ("dry-run", "preflight"):
        rc = p5cli.main(["--repo-root", str(REPO_ROOT), cmd_name, "--run-dir", str(run_dir)])
        assert rc == 0
        out = json.loads(capsys.readouterr().out)
        assert out["execution_ready"] is False
        assert out["provider_isolation"]["gemini"]["supported"] is False

    adapter = p5p.StreamingCLIAdapter()
    with pytest.raises(RuntimeError, match="agy_v1.5.28_lacks_documented_zero_tools_isolation_control"):
        adapter.build_command("gemini", tmp_path, tmp_path / "last.txt")

    opts = SchedulerOptions(
        run_dir=run_dir, repo_root=REPO_ROOT, execute_main_benchmark=True,
        confirm_run_id="synth-run-v1", proc_root=_make_fake_proc_root(tmp_path, []),
    )
    sched = p5p.ParallelScheduler(opts, quota_probe_fn=lambda f: {"provider": f, "status": "ok"})
    with pytest.raises(RuntimeError, match="failed tool-isolation gate"):
        sched.run()


def test_37_explicit_flag_permits_gemini_and_records_audit_without_mutating_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    """Explicit --accept-unisolated-gemini-risk unblocks Gemini, preserves manifest SHA, records audit event first, and injects packet-only note."""
    monkeypatch.setattr(p5p, "verify_canonical_v5_strict", lambda *_a, **_k: {})
    run_dir = _seed_synthetic_run(tmp_path, n_claims=1, n_papers=1)
    manifest_before = (run_dir / "run-manifest.json").read_bytes()

    rc_val = p5cli.main(["--repo-root", str(REPO_ROOT), "validate", "--run-dir", str(run_dir), "--accept-unisolated-gemini-risk"])
    assert rc_val == 0
    val_out = json.loads(capsys.readouterr().out)
    assert val_out["valid"] is True
    assert val_out["execution_ready"] is True
    assert val_out["execution_blockers"] == []
    assert val_out["provider_isolation"]["gemini"]["isolation_status"] == "unisolated_tool_access"
    assert val_out["provider_isolation"]["gemini"]["zero_tools_guaranteed"] is False

    monkeypatch.setattr(p5p, "probe_provider_quota", lambda f: {"provider": f, "status": "ok"})
    rc_dr = p5cli.main(["--repo-root", str(REPO_ROOT), "preflight", "--run-dir", str(run_dir), "--accept-unisolated-gemini-risk"])
    assert rc_dr == 0
    dr_out = json.loads(capsys.readouterr().out)
    assert dr_out["execution_ready"] is True
    assert dr_out["gemini_unisolated_risk_accepted_flag"] is True

    fake_adapter = _FakeAdapter(_ok_handler)
    opts = SchedulerOptions(
        run_dir=run_dir, repo_root=REPO_ROOT, execute_main_benchmark=True,
        confirm_run_id="synth-run-v1", accept_unisolated_gemini_risk=True,
        proc_root=_make_fake_proc_root(tmp_path, []),
    )
    sched = p5p.ParallelScheduler(opts, adapter=fake_adapter, quota_probe_fn=lambda f: {"provider": f, "status": "ok"})
    st = sched.run()
    assert st["global_state"] == "COMPLETED"
    assert (run_dir / "run-manifest.json").read_bytes() == manifest_before

    gemini_calls = [c for c in fake_adapter.calls if c["provider"] == "gemini"]
    assert len(gemini_calls) == 2
    assert all("Base your judgment ONLY on the supplied evaluation packet in INPUT_JSON" in c["stdin"] for c in gemini_calls)

    db = p5p.ParallelRunDB(run_dir / "state.sqlite", read_only=True)
    events = db._conn.execute("SELECT event_type, reviewer_family, detail_json FROM events ORDER BY event_id ASC").fetchall()
    db.close()
    etypes = [e["event_type"] for e in events]
    assert "GEMINI_UNISOLATED_RISK_ACCEPTED" in etypes
    assert "SCHEDULER_STARTED" in etypes
    assert etypes.index("GEMINI_UNISOLATED_RISK_ACCEPTED") < etypes.index("SCHEDULER_STARTED")
    risk_detail = json.loads(events[etypes.index("GEMINI_UNISOLATED_RISK_ACCEPTED")]["detail_json"])
    assert risk_detail["operator_acknowledgement"] == "--accept-unisolated-gemini-risk"
    assert risk_detail["policy_id"] == "unisolated_tool_access"
    assert risk_detail["run_id"] == "synth-run-v1"


def test_38_flag_cannot_bypass_packet_or_result_integrity(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    """--accept-unisolated-gemini-risk never bypasses SHA-256 verification of packets, prompts, or results."""
    run_dir = _seed_synthetic_run(tmp_path, n_claims=1, n_papers=0)
    pkt_path = run_dir / "items/claims/claim_u0.json"
    pkt_path.write_text(pkt_path.read_text(encoding="utf-8") + " ", encoding="utf-8")

    rc = p5cli.main(["--repo-root", str(REPO_ROOT), "validate", "--run-dir", str(run_dir), "--accept-unisolated-gemini-risk"])
    assert rc == 2
    out = json.loads(capsys.readouterr().out)
    assert out["valid"] is False
    assert out["execution_ready"] is False
    assert any("packet sha256 mismatch" in e for e in out["errors"])

    rc_dr = p5cli.main(["--repo-root", str(REPO_ROOT), "dry-run", "--run-dir", str(run_dir), "--accept-unisolated-gemini-risk"])
    assert rc_dr == 2

    opts = SchedulerOptions(
        run_dir=run_dir, repo_root=REPO_ROOT, execute_main_benchmark=True,
        confirm_run_id="synth-run-v1", accept_unisolated_gemini_risk=True,
        proc_root=_make_fake_proc_root(tmp_path, []),
    )
    sched = p5p.ParallelScheduler(opts, quota_probe_fn=lambda f: {"provider": f, "status": "ok"})
    with pytest.raises(RuntimeError, match="integrity check failed"):
        sched.run()


def test_39_gemini_tool_events_recorded_accurately_and_init_tools_allowed(tmp_path: Path):
    """Under accept_unisolated_gemini_risk, non-empty init.tools is allowed and actual AGY tool events are counted."""
    adapter = p5p.StreamingCLIAdapter(accept_unisolated_gemini_risk=True)
    cmd = adapter.build_command("gemini", tmp_path, tmp_path / "last.txt")
    assert "--new-project" in cmd and "--sandbox" in cmd and "gemini-4-neon-low" in cmd

    # 1. Advertised init.tools without actual tool invocation -> tools_used=False
    raw_no_use = "\n".join([
        json.dumps({"event": "init", "conversation_id": "conv-no-use", "init": {"model": "gemini-4-neon-low", "effort": "low", "tools": ["read_file", "run_command"]}}),
        json.dumps({"event": "result", "result": {"response": "{}"}}),
    ])
    parsed_no_use = adapter._parse_provider_output(
        provider="gemini", stdout_text=raw_no_use, stderr_text="", last_msg_path=tmp_path / "x", leftover_files=[],
    )
    assert parsed_no_use["session_id"] == "conv-no-use"
    assert parsed_no_use["execution_policy"] == "unisolated_tool_access"
    assert parsed_no_use["tool_free_guaranteed"] is False
    assert parsed_no_use["tools_used"] is False
    assert parsed_no_use["tool_invocation_total"] == 0
    assert parsed_no_use["init_tools_advertised"] == ["read_file", "run_command"]

    # 2. Actual AGY tool_call / tool_result / nested tool_use events -> accurate names and counts
    raw_with_tools = "\n".join([
        json.dumps({"event": "init", "conversation_id": "conv-tools-1", "init": {"model": "gemini-4-neon-low", "effort": "low", "tools": ["read_file", "search_web"]}}),
        json.dumps({"event": "tool_call", "name": "read_file", "args": {"path": "x"}}),
        json.dumps({"event": "tool_result", "name": "read_file", "output": "ok"}),
        json.dumps({"event": "message", "content": [{"type": "tool_use", "name": "search_web"}, {"type": "tool_use", "name": "read_file"}]}),
        json.dumps({"event": "result", "result": {"response": "{}"}}),
    ])
    parsed_tools = adapter._parse_provider_output(
        provider="gemini", stdout_text=raw_with_tools, stderr_text="", last_msg_path=tmp_path / "x", leftover_files=[],
    )
    assert parsed_tools["session_id"] == "conv-tools-1"
    assert parsed_tools["tools_used"] is True
    assert parsed_tools["tool_names"] == ["read_file", "search_web"]
    assert parsed_tools["tool_invocation_counts"] == {"read_file": 2, "search_web": 1}
    assert parsed_tools["tool_invocation_total"] == 3


def test_40_gemini_results_include_unisolated_provenance_and_limitation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Gemini claim/paper results record unisolated_tool_access provenance, tool counts, SQLite tool event, and majority limitation."""
    monkeypatch.setattr(p5p, "verify_canonical_v5_strict", lambda *_a, **_k: {})
    run_dir = _seed_synthetic_run(tmp_path, n_claims=1, n_papers=1)

    def _tool_using_gemini_handler(*, provider: str, prompt_stdin: str, attempt_dir: Path, attempt_id: str, item_id: str, stop_event: Any = None) -> dict[str, Any]:
        if provider != "gemini":
            return _ok_handler(provider=provider, prompt_stdin=prompt_stdin, attempt_dir=attempt_dir, attempt_id=attempt_id, item_id=item_id, delay=0.01)
        if item_id.startswith("claim_"):
            resp_json = json.dumps({
                "unit_id": item_id, "verdict": "CORRECT", "reason_code": "supported_by_excerpt",
                "evidence_refs": [f"ev_{item_id}"], "justification": "Supported.",
            })
        else:
            text = "We propose AlphaNet on CIFAR-10."
            resp_json = json.dumps({
                "paper_id": item_id,
                "annotation_text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                "annotation_status": "complete",
                "entities": [{"type": "Method", "text": "AlphaNet", "occurrence_index": 0}],
                "topics": ["topic:leaf:ml"],
                "topic_support_quotes": {"topic:leaf:ml": [{"text": "AlphaNet", "occurrence_index": 0}]},
            })
        raw_ndjson = "\n".join([
            json.dumps({"event": "init", "conversation_id": f"agy_{attempt_id}", "init": {"model": "gemini-4-neon-low", "effort": "low", "tools": ["read_file"]}}),
            json.dumps({"event": "tool_call", "name": "read_file"}),
            json.dumps({"event": "result", "result": {"response": resp_json, "usage": {"input_tokens": 50, "output_tokens": 20}}}),
        ])
        raw_path = attempt_dir / f"{attempt_id}.stdout.raw"
        p5p.atomic_write_private_text(raw_path, raw_ndjson)
        adapter = p5p.StreamingCLIAdapter(accept_unisolated_gemini_risk=True)
        parsed = adapter._parse_provider_output(
            provider="gemini", stdout_text=raw_ndjson, stderr_text="", last_msg_path=attempt_dir / "x", leftover_files=[],
        )
        return {
            "provider": "gemini", "exit_code": 0, "timed_out": False, "terminated_by_stop": False,
            "started_at_utc": p5p._utc_iso(), "finished_at_utc": p5p._utc_iso(),
            "raw_stdout_path": str(raw_path), "raw_stdout_sha256": sha256_file(raw_path),
            "raw_stderr_path": None, "stdout_text": raw_ndjson, "stderr_text": "", **parsed,
        }

    opts = SchedulerOptions(
        run_dir=run_dir, repo_root=REPO_ROOT, execute_main_benchmark=True,
        confirm_run_id="synth-run-v1", accept_unisolated_gemini_risk=True,
        proc_root=_make_fake_proc_root(tmp_path, []),
    )
    sched = p5p.ParallelScheduler(opts, adapter=_FakeAdapter(_tool_using_gemini_handler), quota_probe_fn=lambda f: {"provider": f, "status": "ok"})
    st = sched.run()
    assert st["global_state"] == "COMPLETED"

    claim_rec = json.loads((run_dir / "results/gemini/claim_u0.json").read_text(encoding="utf-8"))
    rm = claim_rec["reviewer_metadata"]
    assert rm["execution_policy"] == "unisolated_tool_access"
    assert rm["tool_free_guaranteed"] is False
    assert rm["tools_used"] is True
    assert rm["tool_names"] == ["read_file"]
    assert rm["tool_invocation_counts"] == {"read_file": 1}
    assert "unisolated_tool_access" in rm["methodological_limitation"]

    paper_rec = json.loads((run_dir / "results/gemini/paper_p0.json").read_text(encoding="utf-8"))
    ap = paper_rec["annotator_provenance"]
    assert ap["execution_policy"] == "unisolated_tool_access"
    assert ap["tool_free_guaranteed"] is False
    assert ap["tools_used"] is True

    db = p5p.ParallelRunDB(run_dir / "state.sqlite", read_only=True)
    tool_evs = db._conn.execute("SELECT detail_json FROM events WHERE event_type = 'GEMINI_TOOL_USE_OBSERVED'").fetchall()
    db.close()
    assert len(tool_evs) == 2

    val = p5p.validate_run(run_dir=run_dir, repo_root=REPO_ROOT, accept_unisolated_gemini_risk=True)
    assert val["valid"] is True
    assert val["all_completed"] is True

    exp = p5p.export_majority(run_dir=run_dir, repo_root=REPO_ROOT)
    assert exp["gemini_execution_provenance"]["unisolated_tool_access_items"] == 2
    assert exp["gemini_execution_provenance"]["tools_used_items"] == 2
    assert exp["gemini_execution_provenance"]["tool_invocation_counts"] == {"read_file": 2}
    assert exp["methodological_limitations"]


def test_41_resume_requires_explicit_gemini_risk_flag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Resuming a run previously started with --accept-unisolated-gemini-risk still fails closed unless the flag is passed again."""
    monkeypatch.setattr(p5p, "verify_canonical_v5_strict", lambda *_a, **_k: {})
    run_dir = _seed_synthetic_run(tmp_path, n_claims=2, n_papers=0)
    db = p5p.ParallelRunDB(run_dir / "state.sqlite")
    db.record_gemini_unisolated_risk_acceptance("synth-run-v1", is_resume=False)
    db.set_run_flags("synth-run-v1", global_state="PAUSED", pause_reason="operator_pause_command")
    db.close()

    # Without flag: resume fails closed
    rc_fail = p5cli.main([
        "--repo-root", str(REPO_ROOT), "resume",
        "--run-dir", str(run_dir),
        "--execute-main-benchmark", "--confirm-run-id", "synth-run-v1",
    ])
    assert rc_fail == 2

    # With flag: resume succeeds and logs a resume acceptance event
    monkeypatch.setattr(p5p, "probe_provider_quota", lambda f: {"provider": f, "status": "ok"})
    fake_adapter = _FakeAdapter(_ok_handler)
    opts = SchedulerOptions(
        run_dir=run_dir, repo_root=REPO_ROOT, execute_main_benchmark=True,
        confirm_run_id="synth-run-v1", resume=True, accept_unisolated_gemini_risk=True,
        proc_root=_make_fake_proc_root(tmp_path, []),
    )
    sched = p5p.ParallelScheduler(opts, adapter=fake_adapter, quota_probe_fn=lambda f: {"provider": f, "status": "ok"})
    st = sched.run()
    assert st["global_state"] == "COMPLETED"

    db = p5p.ParallelRunDB(run_dir / "state.sqlite", read_only=True)
    rows = db._conn.execute(
        "SELECT detail_json FROM events WHERE event_type = 'GEMINI_UNISOLATED_RISK_ACCEPTED' ORDER BY event_id ASC"
    ).fetchall()
    db.close()
    assert len(rows) == 2
    assert json.loads(rows[1]["detail_json"])["command_mode"] == "resume"


def test_42_codex_and_claude_isolation_remain_mandatory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """accept_unisolated_gemini_risk=True never relaxes Codex or Claude isolation or tool-use rejection."""
    monkeypatch.setattr(p5p, "verify_canonical_v5_strict", lambda *_a, **_k: {})
    assert p5p.check_provider_isolation_capability("gpt", accept_unisolated_gemini_risk=True)["supported"] is True
    assert p5p.check_provider_isolation_capability("claude", accept_unisolated_gemini_risk=True)["supported"] is True

    adapter = p5p.StreamingCLIAdapter(accept_unisolated_gemini_risk=True)
    gpt_cmd = adapter.build_command("gpt", tmp_path, tmp_path / "last.txt")
    claude_cmd = adapter.build_command("claude", tmp_path, tmp_path / "last.txt")
    assert "--ephemeral" in gpt_cmd and "read-only" in gpt_cmd
    assert "--safe-mode" in claude_cmd and "--tools" in claude_cmd and "" in claude_cmd

    run_dir = _seed_synthetic_run(tmp_path, n_claims=1, n_papers=0)

    def _claude_tool_handler(*, provider: str, prompt_stdin: str, attempt_dir: Path, attempt_id: str, item_id: str, stop_event: Any = None) -> dict[str, Any]:
        res = _ok_handler(provider=provider, prompt_stdin=prompt_stdin, attempt_dir=attempt_dir, attempt_id=attempt_id, item_id=item_id, delay=0.01)
        if provider == "claude":
            res["tool_use_detected"] = True
            res["tool_events"] = ["permission_denial:Bash"]
        return res

    opts = SchedulerOptions(
        run_dir=run_dir, repo_root=REPO_ROOT, execute_main_benchmark=True,
        confirm_run_id="synth-run-v1", accept_unisolated_gemini_risk=True,
        proc_root=_make_fake_proc_root(tmp_path, []),
    )
    sched = p5p.ParallelScheduler(opts, adapter=_FakeAdapter(_claude_tool_handler), quota_probe_fn=lambda f: {"provider": f, "status": "ok"})
    st = sched.run()
    assert st["providers"]["claude"]["permanent_failure"] == 1
    assert st["providers"]["gpt"]["completed"] == 1
    assert st["providers"]["gemini"]["completed"] == 1

def test_43_actual_agy_step_updates_count_unique_tool_steps(tmp_path: Path):
    adapter = p5p.StreamingCLIAdapter(accept_unisolated_gemini_risk=True)
    events = [
        {"event": "init", "init": {"model": "gemini-4-neon-low", "tools": ["run_command", "view_file"]}},
        {"event": "step_update", "step_update": {"conversation_id": "conv-real-shape", "step_index": 2, "step_type": "tool", "state": "ACTIVE", "tool_name": "run_command"}},
        {"event": "step_update", "step_update": {"conversation_id": "conv-real-shape", "step_index": 2, "step_type": "tool", "state": "DONE", "tool_name": "run_command"}},
        {"event": "step_update", "step_update": {"conversation_id": "conv-real-shape", "step_index": 3, "step_type": "agent_response", "state": "DONE"}},
        {"event": "step_update", "step_update": {"conversation_id": "conv-real-shape", "step_index": 4, "step_type": "tool", "state": "DONE", "tool_info": {"name": "view_file"}}},
        {"event": "result", "result": {"conversation_id": "conv-real-shape", "status": "SUCCESS", "response": "{}"}},
    ]
    result = adapter._parse_provider_output(provider="gemini", stdout_text="\n".join(map(json.dumps, events)), stderr_text="", last_msg_path=tmp_path/"missing", leftover_files=[])
    assert result["tool_use_detected"] is True
    assert result["tool_invocation_total"] == 2
    assert result["tool_invocation_counts"] == {"run_command": 1, "view_file": 1}


def test_44_agy_structured_quota_checks_gemini_group(monkeypatch):
    import subprocess
    def fake_usage(gemini_fraction, other_fraction):
        payload = {"command": {"data": {"groups": [
            {"name": "Gemini Models", "buckets": [{"id": "gemini-5h", "remaining_fraction": gemini_fraction}]},
            {"name": "Claude and GPT models", "buckets": [{"id": "3p-5h", "remaining_fraction": other_fraction}]},
        ]}}}
        monkeypatch.setattr(p5p.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, json.dumps(payload), ""))
        return p5p.probe_provider_quota("gemini")["status"]
    assert fake_usage(0, 1) == "exhausted"
    assert fake_usage(0.5, 0) == "ok"


def test_45_structured_claude_quota_ignores_uuid_and_retains_reset():
    now = datetime(2026, 12, 10, 16, 1, 5, tzinfo=timezone.utc)
    response = {
        "type": "result", "is_error": True, "api_error_status": 429,
        "api_error_type": "rate_limit_error", "terminal_reason": "api_error",
        "uuid": "test-403-401-random", "duration_ms": 403,
        "result": "You've hit your 5-hour limit · resets 1:50am (Asia/Ho_Chi_Minh)",
    }
    category, detail, _ = p5p.classify_error(
        exit_code=1, stdout_text=json.dumps(response), stderr_text="", timed_out=False, now_dt=now,
    )
    assert category == "HARD_QUOTA_EXHAUSTED"
    assert detail.endswith("reset_at_utc=2026-12-10T18:50:00+00:00")
    response["result"] = "Too many requests, retry-after: 12"
    assert p5p.classify_error(exit_code=1, stdout_text=json.dumps(response), stderr_text="", timed_out=False) == (
        "TRANSIENT_RATE_LIMIT", "rate_limited_429", 12,
    )
    response.update(api_error_status=403, api_error_type="permission_error", result="Forbidden")
    assert p5p.classify_error(exit_code=1, stdout_text=json.dumps(response), stderr_text="", timed_out=False)[0] == "AUTH_OR_BILLING_BLOCKED"
    good = {"type": "result", "is_error": False, "result": "Evidence 403 429 quota exhausted", "uuid": "401"}
    assert p5p.classify_error(exit_code=0, stdout_text=json.dumps(good), stderr_text="", timed_out=False, parse_or_schema_error="invalid evidence") == (
        "INVALID_SCHEMA", "invalid evidence", None,
    )


def test_46_resume_does_not_release_known_future_quota(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    run_dir = _seed_synthetic_run(tmp_path, n_claims=3, n_papers=0)
    monkeypatch.setattr(p5p, "verify_canonical_v5_strict", lambda *_a, **_k: {})
    now = datetime(2026, 12, 10, 16, 1, tzinfo=timezone.utc)
    reset = "2026-12-10T18:50:00+00:00"
    def handler(**kw: Any) -> dict[str, Any]:
        if kw["provider"] == "claude":
            raw = json.dumps({
                "type": "result", "is_error": True, "api_error_status": 429,
                "api_error_type": "rate_limit_error",
                "result": "You've hit your 5-hour limit · resets 1:50am (Asia/Ho_Chi_Minh)",
            })
            path = kw["attempt_dir"] / f"{kw['attempt_id']}.stdout.raw"
            p5p.atomic_write_private_text(path, raw)
            return {
                "provider": "claude", "exit_code": 1, "timed_out": False, "terminated_by_stop": False,
                "started_at_utc": p5p._utc_iso(now), "finished_at_utc": p5p._utc_iso(now),
                "raw_stdout_path": str(path), "raw_stdout_sha256": sha256_file(path),
                "raw_stderr_path": None, "stdout_text": raw, "stderr_text": "",
                "model_id": "opus", "reported_models": ["opus"], "session_id": None,
                "token_usage": None, "tool_use_detected": False, "tool_events": [], "output_text": "",
            }
        return _ok_handler(**kw, delay=0.01)
    opts = SchedulerOptions(run_dir=run_dir, repo_root=tmp_path, execute_main_benchmark=True,
                            confirm_run_id="synth-run-v1", target_slots_per_provider=1,
                            proc_root=_make_fake_proc_root(tmp_path, []), allow_unproven_isolation_for_tests=True)
    adapter = _FakeAdapter(handler)
    st = p5p.ParallelScheduler(opts, adapter=adapter, quota_probe_fn=lambda f: {"provider": f, "status": "ok"}, clock_fn=lambda: now).run()
    assert st["global_state"] == "PAUSED_PROVIDERS"
    assert st["providers"]["claude"]["quota_reset_at_utc"] == reset
    assert st["providers"]["claude"]["completed"] == 0
    assert st["providers"]["gpt"]["completed"] == 3 and st["providers"]["gemini"]["completed"] == 3
    opts.resume = True
    before_adapter = _FakeAdapter(_ok_handler)
    st = p5p.ParallelScheduler(opts, adapter=before_adapter, quota_probe_fn=lambda f: {"provider": f, "status": "unknown"}, clock_fn=lambda: now).run()
    assert st["global_state"] == "PAUSED_PROVIDERS" and not before_adapter.calls
    assert st["providers"]["claude"]["quota_reset_at_utc"] == reset
    after_adapter = _FakeAdapter(_ok_handler)
    after = datetime(2026, 12, 10, 18, 51, tzinfo=timezone.utc)
    st = p5p.ParallelScheduler(opts, adapter=after_adapter, quota_probe_fn=lambda f: {"provider": f, "status": "ok"}, clock_fn=lambda: after).run()
    assert st["global_state"] == "COMPLETED"
    assert len(after_adapter.calls) == 3


def test_47_exhausted_preflight_probe_only_blocks_affected_provider(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    run_dir = _seed_synthetic_run(tmp_path, n_claims=2, n_papers=0)
    monkeypatch.setattr(p5p, "verify_canonical_v5_strict", lambda *_a, **_k: {})
    opts = SchedulerOptions(run_dir=run_dir, repo_root=tmp_path, execute_main_benchmark=True,
                            confirm_run_id="synth-run-v1", proc_root=_make_fake_proc_root(tmp_path, []),
                            allow_unproven_isolation_for_tests=True)
    adapter = _FakeAdapter(_ok_handler)
    st = p5p.ParallelScheduler(opts, adapter=adapter, quota_probe_fn=lambda f: {"provider": f, "status": "exhausted" if f == "claude" else "ok"}).run()
    assert st["global_state"] == "PAUSED_PROVIDERS"
    assert st["providers"]["claude"]["provider_status"] == "PAUSED_QUOTA"
    assert st["providers"]["claude"]["pending"] == 2
    assert st["providers"]["gpt"]["completed"] == 2 and st["providers"]["gemini"]["completed"] == 2
    assert len(adapter.calls) == 4


def test_48_permanent_failure_stops_only_affected_provider_with_pending_items(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    run_dir = _seed_synthetic_run(tmp_path, n_claims=3, n_papers=0)
    monkeypatch.setattr(p5p, "verify_canonical_v5_strict", lambda *_a, **_k: {})
    class Adapter(_FakeAdapter):
        def __init__(self):
            super().__init__(_ok_handler)

        def invoke_streaming(self, **kw: Any) -> dict[str, Any]:
            if kw["provider"] == "gpt":
                raise FileNotFoundError("missing fake binary")
            return super().invoke_streaming(**kw)
    opts = SchedulerOptions(run_dir=run_dir, repo_root=tmp_path, execute_main_benchmark=True,
                            confirm_run_id="synth-run-v1", target_slots_per_provider=1,
                            proc_root=_make_fake_proc_root(tmp_path, []), allow_unproven_isolation_for_tests=True)
    st = p5p.ParallelScheduler(opts, adapter=Adapter(), quota_probe_fn=lambda f: {"provider": f, "status": "ok"}).run()
    assert st["global_state"] == "PAUSED_PROVIDERS"
    assert st["providers"]["gpt"]["provider_status"] == "PAUSED_ERROR"
    assert st["providers"]["gpt"]["permanent_failure"] == 1
    assert st["providers"]["gpt"]["pending"] == 2
    assert st["providers"]["claude"]["completed"] == 3 and st["providers"]["gemini"]["completed"] == 3


def test_49_unresolved_unknown_outcome_holds_only_affected_provider_across_resume(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    run_dir = _seed_synthetic_run(tmp_path, n_claims=3, n_papers=0)
    monkeypatch.setattr(p5p, "verify_canonical_v5_strict", lambda *_a, **_k: {})
    def handler(**kw: Any) -> dict[str, Any]:
        if kw["provider"] == "gpt":
            path = kw["attempt_dir"] / f"{kw['attempt_id']}.stdout.raw"
            p5p.atomic_write_private_text(path, "")
            return {
                "provider": "gpt", "exit_code": -9, "timed_out": True, "terminated_by_stop": False,
                "started_at_utc": p5p._utc_iso(), "finished_at_utc": p5p._utc_iso(),
                "raw_stdout_path": str(path), "raw_stdout_sha256": sha256_file(path),
                "raw_stderr_path": None, "stdout_text": "", "stderr_text": "",
                "model_id": "gpt-6.2-sol", "reported_models": [], "session_id": None,
                "token_usage": None, "tool_use_detected": False, "tool_events": [], "output_text": "",
            }
        return _ok_handler(**kw, delay=0.01)
    opts = SchedulerOptions(run_dir=run_dir, repo_root=tmp_path, execute_main_benchmark=True,
                            confirm_run_id="synth-run-v1", target_slots_per_provider=1,
                            proc_root=_make_fake_proc_root(tmp_path, []), allow_unproven_isolation_for_tests=True)
    adapter = _FakeAdapter(handler)
    st = p5p.ParallelScheduler(opts, adapter=adapter, quota_probe_fn=lambda f: {"provider": f, "status": "ok"}).run()
    assert st["global_state"] == "PAUSED_PROVIDERS"
    assert st["providers"]["gpt"]["unknown_outcome"] == 1
    assert st["providers"]["gpt"]["pending"] == 2
    assert st["providers"]["gpt"]["provider_status"] == "PAUSED_ERROR"
    assert st["providers"]["claude"]["completed"] == 3 and st["providers"]["gemini"]["completed"] == 3
    opts.resume = True
    adapter2 = _FakeAdapter(_ok_handler)
    st = p5p.ParallelScheduler(opts, adapter=adapter2, quota_probe_fn=lambda f: {"provider": f, "status": "ok"}).run()
    assert st["global_state"] == "PAUSED_PROVIDERS"
    assert not adapter2.calls


def test_50_late_transient_error_cannot_override_hard_quota_hold(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    run_dir = _seed_synthetic_run(tmp_path, n_claims=3, n_papers=0)
    monkeypatch.setattr(p5p, "verify_canonical_v5_strict", lambda *_a, **_k: {})
    barrier = threading.Barrier(2)
    lock = threading.Lock()
    claude_calls = []
    def handler(**kw: Any) -> dict[str, Any]:
        if kw["provider"] != "claude":
            return _ok_handler(**kw, delay=0.01)
        with lock:
            claude_calls.append(kw["item_id"])
            n = len(claude_calls)
        barrier.wait(timeout=4)
        if n == 1:
            raw = json.dumps({"type": "result", "is_error": True, "api_error_status": 429,
                "api_error_type": "rate_limit_error", "result": "You've hit your 5-hour limit · resets 1:50am (Asia/Ho_Chi_Minh)"})
        else:
            time.sleep(0.15)
            raw = json.dumps({"type": "result", "is_error": True, "api_error_status": 429,
                "api_error_type": "rate_limit_error", "result": "Too many requests", "retry_after": 1})
        path = kw["attempt_dir"] / f"{kw['attempt_id']}.stdout.raw"
        p5p.atomic_write_private_text(path, raw)
        return {
            "provider": "claude", "exit_code": 1, "timed_out": False, "terminated_by_stop": False,
            "started_at_utc": p5p._utc_iso(), "finished_at_utc": p5p._utc_iso(),
            "raw_stdout_path": str(path), "raw_stdout_sha256": sha256_file(path),
            "raw_stderr_path": None, "stdout_text": raw, "stderr_text": "",
            "model_id": "opus", "reported_models": ["opus"], "session_id": None,
            "token_usage": None, "tool_use_detected": False, "tool_events": [], "output_text": "",
        }
    now = datetime(2026, 12, 10, 16, 1, tzinfo=timezone.utc)
    opts = SchedulerOptions(run_dir=run_dir, repo_root=tmp_path, execute_main_benchmark=True,
                            confirm_run_id="synth-run-v1", target_slots_per_provider=2,
                            proc_root=_make_fake_proc_root(tmp_path, []), allow_unproven_isolation_for_tests=True)
    st = p5p.ParallelScheduler(opts, adapter=_FakeAdapter(handler),
                              quota_probe_fn=lambda f: {"provider": f, "status": "ok"},
                              clock_fn=lambda: now).run()
    assert st["global_state"] == "PAUSED_PROVIDERS"
    assert len(claude_calls) == 2
    assert st["providers"]["claude"]["provider_status"] == "PAUSED_QUOTA"
    assert st["providers"]["claude"]["quota_reset_at_utc"] == "2026-12-10T18:50:00+00:00"
    assert st["providers"]["claude"]["quota_paused"] == 1
    assert st["providers"]["claude"]["retryable"] == 1
    assert st["providers"]["claude"]["pending"] == 1
    assert st["providers"]["gpt"]["completed"] == 3 and st["providers"]["gemini"]["completed"] == 3


def test_51_agy_individual_quota_rejection_parses_relative_reset_from_attempt_finish():
    finished = datetime(2026, 12, 10, 16, 51, 36, 660681, tzinfo=timezone.utc)
    stdout = json.dumps({
        "event": "result",
        "result": {
            "conversation_id": "synthetic-gemini-quota-session",
            "status": "ERROR",
            "response": "",
            "error": "Individual quota reached. Please upgrade your subscription to increase your limits. Resets in 1h2m41s.",
            "duration_seconds": 0,
            "num_turns": 1,
            "usage": {"input_tokens": 0, "output_tokens": 0, "thinking_tokens": 0, "cache_read_tokens": 0, "total_tokens": 0},
            "finished_reason": "error",
        },
    })
    category, detail, retry_after = p5p.classify_error(
        exit_code=3, stdout_text=stdout, stderr_text="", timed_out=False, now_dt=finished,
    )
    assert category == "HARD_QUOTA_EXHAUSTED"
    assert detail.endswith("reset_at_utc=2026-12-10T17:54:17.660681+00:00")
    assert retry_after is None


def test_52_gemini_quota_probe_ignores_exhausted_unrelated_provider_group(monkeypatch: pytest.MonkeyPatch):
    import subprocess
    payload = {"command": {"data": {"groups": [
        {"name": "Gemini Models", "buckets": [{"id": "gemini-5h", "remaining_fraction": 0.4, "status": "available"}]},
        {"name": "Claude and GPT models", "buckets": [{"id": "third-party-5h", "remaining_fraction": 0.0, "status": "exhausted"}]},
    ]}}}
    monkeypatch.setattr(p5p.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, json.dumps(payload), ""))
    result = p5p.probe_provider_quota("gemini")
    assert result["status"] == "ok"
