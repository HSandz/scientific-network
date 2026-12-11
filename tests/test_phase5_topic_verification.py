import json
import threading
import time
from collections import Counter
from pathlib import Path

import pytest

from scientific_network.evaluation import phase5_topic_protocol as protocol
from scientific_network.evaluation import phase5_topic_scoring as scoring
from scientific_network.evaluation import phase5_topic_verification as runner

ROOT = Path(__file__).resolve().parents[1]
S, N, U = protocol.VERDICTS


@pytest.fixture(scope="module")
def frozen_checkout():
    if not (ROOT / protocol.BLIND).is_file():
        pytest.skip("requires local frozen Topic Verification inputs documented in docs/evaluation.md")
    return ROOT


@pytest.fixture(scope="module")
def frozen(frozen_checkout):
    return protocol.frozen_inputs(frozen_checkout)


def test_frozen_membership_counts_and_empty_topic_papers(frozen):
    manifest, packets = frozen
    distribution = Counter(Counter(p["paper_id"] for p in packets.values()).values())
    assert manifest["counts"] == {
        "papers": 100, "assignments": 99, "taxonomy_leaves": 16, "papers_with_topics": 86,
        "papers_without_topics": 14, "assignments_per_paper": {0: 14, 1: 75, 2: 9, 3: 2},
    }
    assert distribution == {1: 75, 2: 9, 3: 2}
    assert len(manifest["topics"]) == 16
    for packet in packets.values():
        _assert_packet_fields(packet)
    assert {p["paper_id"] for p in packets.values()}.isdisjoint(
        row["paper_id"] for row in manifest["paper_design"] if row["stratum"].endswith("__topic_0")
    )


def test_frozen_hash_check_rejects_tampering(monkeypatch, frozen_checkout):
    original = protocol.sha256_file
    monkeypatch.setattr(protocol, "sha256_file", lambda p: "0" * 64 if p == frozen_checkout / protocol.BLIND else original(p))
    with pytest.raises(ValueError, match="SHA-256 mismatch.*blind_reference_packets"):
        protocol.frozen_inputs(frozen_checkout)


@pytest.fixture
def packet():
    paper = {
        "paper_id": "paper:fixture", "title": "A Ω🙂 study", "annotation_text": "A Ω🙂 study\nPrimary result.",
        "text_scope": protocol.SCOPE, "annotation_text_sha256": "fixture",
        "gold_topics": ["GOLD-SENTINEL"], "reference": "REFERENCE-SENTINEL",
        "gold_entities": ["GOLD-SENTINEL"], "stratum": "DESIGN-SENTINEL",
    }
    leaf = {"id": "topic:target", "name": "Target", "definition": "A definition",
            "include": ["test"], "exclude": [], "synonyms": [], "reference": "REFERENCE-SENTINEL"}
    parent = {"id": "topic:parent", "name": "Parent", "reference": "REFERENCE-SENTINEL"}
    return protocol.make_packet(paper, leaf, parent)


def _assert_packet_fields(packet):
    assert set(packet) == protocol.PACKET_FIELDS
    assert set(packet["candidate_topic"]) == {*protocol.TOPIC_FIELDS, "parent"}
    assert set(packet["candidate_topic"]["parent"]) == {"id", "name"}


def test_packet_is_recursive_allowlist(packet):
    _assert_packet_fields(packet)
    assert "SENTINEL" not in json.dumps(packet)


def response_for(p, verdict=S):
    return {
        "schema_version": protocol.VERSION, "assignment_id": p["assignment_id"], "paper_id": p["paper_id"],
        "topic_id": p["candidate_topic"]["id"], "verdict": verdict,
        "evidence_spans": [{"quote": p["annotation_text"][2:4], "start": 2, "end": 4}] if verdict == S else [],
        "rationale": "Primary focus is described in the title.",
    }


@pytest.mark.parametrize("patch", [
    {"reviewer": "should not come from reviewer"}, {"assignment_id": "wrong"},
    {"paper_id": "wrong"}, {"topic_id": "wrong"}, {"schema_version": "wrong"},
    {"verdict": "MAYBE"}, {"rationale": " "}, {"evidence_spans": []},
    {"evidence_spans": [{"quote": "Ω🙂", "start": True, "end": 4}]},
])
def test_strict_review_contract(packet, patch):
    model_output = response_for(packet)
    assert protocol.validate_output(json.dumps(model_output), packet) == model_output
    with pytest.raises(ValueError):
        protocol.validate_output(json.dumps({**model_output, **patch}), packet)


def test_strict_json_and_exact_unicode_offsets(packet):
    result = response_for(packet)
    output = json.dumps(result)
    for invalid in ("\x60\x60\x60json\n" + output + "\n\x60\x60\x60", '{"verdict":"SUPPORTED",' + output[1:]):
        with pytest.raises(ValueError):
            protocol.validate_output(invalid, packet)
    for bad in ({"start": 3}, {"end": 5}, {"quote": "Ω"}):
        span = {**result["evidence_spans"][0], **bad}
        with pytest.raises(ValueError, match="quote|offset"):
            protocol.validate_output(json.dumps({**result, "evidence_spans": [span]}), packet)
    for verdict in (N, U):
        assert protocol.validate_output(json.dumps(response_for(packet, verdict)), packet)["verdict"] == verdict


@pytest.mark.parametrize(("reviews", "majority", "unanimous"), [
    ([S, S, N], S, "UNRESOLVED"), ([N, N, U], N, "UNRESOLVED"),
    ([U, U, N], U, "UNRESOLVED"), ([S, N, U], "UNRESOLVED", "UNRESOLVED"),
    ([S, S, S], S, S), ([S, S], "PENDING", "PENDING"),
])
def test_votes_require_all_three(reviews, majority, unanimous):
    assert scoring.vote(reviews) == majority
    assert scoring.vote(reviews, 3) == unanimous


def test_fleiss_and_pairwise_kappa():
    data = {str(i): dict(zip(runner.PROVIDERS, votes))
            for i, votes in enumerate(((S, S, S), (N, N, S), (U, U, U)))}
    result = scoring.agreement(data)
    assert result["fleiss_kappa"] == pytest.approx(17 / 26)
    assert result["pairwise"]["gpt/claude"]["cohens_kappa"] == 1
    assert result["pairwise"]["gpt/gemini"]["cohens_kappa"] == pytest.approx(0.5)
    assert result["unanimity_rate"] == pytest.approx(2 / 3)
    assert scoring.agreement({"1": dict(zip(runner.PROVIDERS, (S, S, S)))})["fleiss_kappa"] is None


def test_weighted_ratio_and_fpc_at_paper_level():
    def paper(pid, stratum, N_h, n_h):
        return {"paper_id": pid, "stratum": stratum, "design_weight": N_h / n_h,
                "stratum_population_n": N_h, "stratum_sample_n": n_h}

    design = [paper("a1", "a__topic_1", 8, 2), paper("a2", "a__topic_1", 8, 2),
              paper("b1", "b__topic_1", 2, 2), paper("b2", "b__topic_1", 2, 2),
              paper("c1", "c__topic_0", 100, 1)]
    counts = {"a1": Counter({S: 2, N: 1}), "a2": Counter({N: 1}), "b1": Counter({S: 1})}
    result = scoring.cluster_metrics(design, counts)
    weighted = result["weighted"]["conditional_verified_precision"]
    assert weighted["estimate"] == pytest.approx(9 / 17)
    assert weighted["se"] == pytest.approx((3072 / 289) ** 0.5 / 17)
    assert weighted["ci_95"] is not None
    assert result["unweighted"]["conditional_verified_precision"]["estimate"] == 3 / 5
    counts["a2"]["PENDING"] = 1
    partial = scoring.cluster_metrics(design, counts)["weighted"]["conditional_verified_precision"]
    assert partial["estimate"] is None and partial["ci_withheld_reason"] == "incomplete_reviewer_triplets"


class FakeAdapter:
    def __init__(self, responses=None, delay=0):
        self.responses = responses or {}
        self.delay = delay
        self.calls = Counter()
        self.active = Counter()
        self.peak = Counter()
        self.peak_total = 0
        self._lock = threading.Lock()

    def invoke_streaming(self, **args):
        p = args["provider"]
        with self._lock:
            self.calls[p] += 1
            call = self.calls[p]
            self.active[p] += 1
            self.peak[p] = max(self.peak[p], self.active[p])
            self.peak_total = max(self.peak_total, sum(self.active.values()))
        time.sleep(self.delay)
        with self._lock:
            self.active[p] -= 1
        packet = json.loads(args["prompt_stdin"].split("Assignment packet (JSON):\n")[-1])
        assert "SENTINEL" not in args["prompt_stdin"]
        attempt, directory = args["attempt_id"], args["attempt_dir"]
        timestamp = runner.utc()
        result = json.dumps(response_for(packet))
        resp = {
            "provider": p, "stdout_text": result, "stderr_text": "", "raw_stderr_path": None,
            "exit_code": 0, "timed_out": False, "terminated_by_stop": False,
            "tool_use_detected": False, "tool_events": [], "session_id": f"fake-{p}-{attempt}",
            "model_id": protocol.MODELS[p], "reported_models": [protocol.MODELS[p]],
            "model_verification_status": "verified", "reported_effort": "low",
            "started_at_utc": timestamp, "finished_at_utc": timestamp, "output_text": result,
            **self.responses.get((p, call), {}),
        }
        stdout = directory / f"{attempt}.stdout.raw"
        runner.parallel.atomic_write_private_text(stdout, resp["stdout_text"])
        if resp["stderr_text"]:
            stderr = directory / f"{attempt}.stderr.txt"
            runner.parallel.atomic_write_private_text(stderr, resp["stderr_text"])
            resp["raw_stderr_path"] = str(stderr)
        return {**resp, "raw_stdout_path": str(stdout), "raw_stdout_sha256": runner.sha256_file(stdout)}


def make_queue(tmp_path, packet, n=1):
    packets = [{**packet, "assignment_id": f"fixture-{i}"} for i in range(n)]
    for pkt in packets:
        runner.write_json(tmp_path / "packets" / f"{pkt['assignment_id']}.json", pkt)
    runner.parallel.atomic_write_private_text(tmp_path / runner.PROMPT_PATH, protocol.PROMPT)
    db = runner.Checkpoint(tmp_path)
    db.initialize([p["assignment_id"] for p in packets])
    return db


def test_duplicate_prevention_and_recover_pre_request_lease(tmp_path, packet):
    with pytest.raises(ValueError, match="duplicate assignment_id"):
        protocol._index([packet, packet], "assignment_id")
    db = make_queue(tmp_path, packet)
    job = db.claim("gpt")
    assert db.claim("gpt") is None
    runner._recover(runner.Checkpoint(tmp_path))
    resumed = db.claim("gpt")
    assert resumed["assignment_id"] == job["assignment_id"]
    assert resumed["attempt_id"] != job["attempt_id"]


def test_quota_pause_is_provider_local_and_classifies_documented_agy_diagnostic(tmp_path, packet):
    db = make_queue(tmp_path, packet, 8)
    adapter = FakeAdapter({("gemini", 1): {
        "exit_code": 1, "stdout_text": "", "stderr_text": "Individual quota reached. Resets in 1h2m41s.",
    }})
    runner.schedule(db, adapter, threading.Event())
    status = db.status()
    assert status["gpt"]["completed"] == status["claude"]["completed"] == 8
    assert status["gemini"]["state"] == "HARD_QUOTA_EXHAUSTED"
    assert status["gemini"]["pending"] >= 1
    assert "reset_at_utc=" in status["gemini"]["reason"]
    db.observe_quota("gemini", {"status": "ok"})
    assert db.claim("gemini") is None
    db.observe_quota("gemini", {"status": "ok"}, resume=True)
    runner.schedule(db, adapter, threading.Event())
    assert db.status()["gemini"]["completed"] == 8


def test_rate_limit_cooldown_is_provider_local(tmp_path, packet):
    db = make_queue(tmp_path, packet, 2)
    job = db.claim("gpt")
    assert db.request_started(job)
    now = time.time()
    db.failed(job, "TRANSIENT_RATE_LIMIT", "rate_limited_429", retry_after=10, now=now)
    assert db.claim("gpt", now=now + 9) is None
    assert db.claim("claude", now=now) is not None
    assert db.claim("gpt", now=now + 10) is not None


def test_slot_cap_and_dynamic_refill(tmp_path, packet):
    db = make_queue(tmp_path, packet, 12)
    adapter = FakeAdapter(delay=0.08)
    runner.schedule(db, adapter, threading.Event())
    assert adapter.calls == dict.fromkeys(runner.PROVIDERS, 12)
    assert adapter.peak == dict.fromkeys(runner.PROVIDERS, 5)
    assert adapter.peak_total <= 15
    assert all(row["completed"] == 12 for row in db.status().values())


def test_completed_checkpoint_and_file_before_commit_recovery(tmp_path, packet, monkeypatch):
    db = make_queue(tmp_path, packet, 2)
    adapter = FakeAdapter()
    runner.run_one(db, adapter, db.claim("gpt"), threading.Event())

    def crash(*args, **kwargs):
        raise RuntimeError("simulated crash between result file and commit")

    with monkeypatch.context() as m:
        m.setattr(db, "completed", crash)
        with pytest.raises(RuntimeError, match="simulated crash"):
            runner.run_one(db, adapter, db.claim("gpt"), threading.Event())
    reopened = runner.Checkpoint(tmp_path)
    runner._recover(reopened)
    assert reopened.status()["gpt"]["completed"] == 2
    assert reopened.claim("gpt") is None
    for row in reopened.accepted_snapshot():
        runner._check_result(tmp_path, row, row["receipt_sha256"], row["result_sha256"])
    row = reopened.accepted_snapshot()[0]
    path = runner._result_path(tmp_path, row)
    path.write_text(path.read_text() + "\n")
    with pytest.raises(ValueError, match="hash mismatch"):
        runner._check_result(tmp_path, row, row["receipt_sha256"], row["result_sha256"])


def test_unknown_outcomes_are_not_retried(tmp_path, packet):
    db = make_queue(tmp_path, packet, 3)
    lost = db.claim("gpt")
    assert db.request_started(lost)
    runner._recover(runner.Checkpoint(tmp_path))
    adapter = FakeAdapter({("gpt", 1): {"timed_out": True, "exit_code": -9}})
    runner.schedule(db, adapter, threading.Event())
    assert adapter.calls["gpt"] == 2
    assert db.status()["gpt"]["states"] == {"COMPLETED": 1, "UNKNOWN_OUTCOME": 2}
    assert db.claim("gpt") is None


def test_bounded_schema_repair_and_tool_contamination(tmp_path, packet):
    db = make_queue(tmp_path, packet)
    adapter = FakeAdapter({
        ("gpt", 1): {"output_text": "invalid"}, ("gpt", 2): {"output_text": "still invalid"},
        ("gemini", 1): {"tool_use_detected": True, "tool_events": ["step_update:tool:web_search"]},
    })
    runner.schedule(db, adapter, threading.Event())
    assert adapter.calls == {"gpt": 2, "gemini": 1, "claude": 1}
    assert db.status()["gpt"]["states"] == {"INVALID_SCHEMA": 1}
    assert db.status()["gemini"]["state"] == "FATAL_PROVIDER_ERROR"
    assert db.status()["claude"]["completed"] == 1
    receipt = next((tmp_path / "raw/gemini").glob("*/receipt.json"))
    assert runner.read_json(receipt)["tool_events"] == ["step_update:tool:web_search"]
    assert not (tmp_path / "results/gemini").exists()


def test_duplicate_session_is_rejected(tmp_path, packet):
    db = make_queue(tmp_path, packet, 2)
    adapter = FakeAdapter({("gpt", i): {"session_id": "reused"} for i in (1, 2)})
    for _ in range(2):
        runner.run_one(db, adapter, db.claim("gpt"), threading.Event())
    assert db.status()["gpt"]["completed"] == 1
    assert db.status()["gpt"]["state"] == "FATAL_PROVIDER_ERROR"
    assert len(list((tmp_path / "results/gpt").glob("*.json"))) == 1


def test_dry_run_plans_297_and_invokes_no_models(tmp_path, frozen, monkeypatch, capsys):
    def unexpected(*args, **kwargs):
        pytest.fail("dry-run attempted a provider call")

    monkeypatch.setattr(runner, "RUN_PATH", tmp_path)
    monkeypatch.setattr(protocol, "frozen_inputs", lambda _: frozen)
    monkeypatch.setattr(runner.parallel, "probe_provider_quota", unexpected)
    monkeypatch.setattr(runner.parallel.StreamingCLIAdapter, "invoke_streaming", unexpected)
    monkeypatch.chdir(ROOT)
    original_umask = runner.os.umask(0o077)
    try:
        runner.main(["dry-run"])
    finally:
        runner.os.umask(original_umask)
    info = json.loads(capsys.readouterr().out)
    assert (info["assignments"], info["planned_reviews"], info["actual_model_calls"]) == (99, 297, 0)
    assert (info["max_sessions_per_provider"], info["max_sessions_total"]) == (5, 15)
    assert all(row["pending"] == 99 for row in runner.Checkpoint(tmp_path).status().values())
    assert not (tmp_path / "raw").exists()
    assert (tmp_path / "state.sqlite").stat().st_mode & 0o777 == 0o600
    assert (tmp_path / "packets").stat().st_mode & 0o777 == 0o700


def test_aggregate_output_contains_no_item_evidence(tmp_path, frozen, monkeypatch):
    manifest, packets = frozen
    monkeypatch.setattr(protocol, "frozen_inputs", lambda _: frozen)
    run_dir, report_dir = tmp_path / "private", tmp_path / "aggregate"
    monkeypatch.setattr(runner, "REPORT_PATH", report_dir)
    runner.prepare(ROOT, run_dir)
    db = runner.Checkpoint(run_dir)
    runner.run_one(db, FakeAdapter(), db.claim("gpt"), threading.Event())
    assert runner.score(ROOT, run_dir)["accepted_reviews"] == 1
    summary = runner.read_json(report_dir / "topic-verification-summary.json")
    assert summary["agreement"]["complete_triplets"] == 0
    for method in summary["sensitivity"].values():
        assert len(method["per_topic"]) == 16
        assert method["overall"]["counts"]["PENDING"] == 99
    filenames = ("topic-verification-summary.json", "topic-verification-report.md")
    hashes = runner.read_json(report_dir / "report-manifest.json")["output_sha256"]
    for name in filenames:
        path = report_dir / name
        assert hashes[name] == runner.sha256_file(path)
        text = path.read_text()
        assert all(row["paper_id"] not in text for row in manifest["paper_design"])
        assert all(aid not in text for aid in packets)
        assert "Primary focus is described" not in text
