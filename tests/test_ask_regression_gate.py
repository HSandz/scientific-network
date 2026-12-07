"""Unit tests for apps/research-explorer/scripts/ask_regression_gate.py."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "apps/research-explorer/scripts"


@pytest.fixture()
def gate_mod(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import ask_regression_gate
    return ask_regression_gate


def _write_suite(path: Path) -> Path:
    cases = [
        {"id": "oos-1", "question": "hi", "expect": {"outcome_in": ["chat_reply"]}},
        {"id": "multi-1", "question": "Which orgs?", "expect": {"outcome_in": ["answered"], "not_declined": True}},
        {"id": "other-1", "question": "How many?", "expect": {"outcome_in": ["answered"], "not_declined": True}},
    ]
    path.write_text("\n".join(json.dumps(c) for c in cases) + "\n", encoding="utf-8")
    return path


def _make_bundle(
    directory: Path,
    *,
    structural_pass: int = 3,
    median_tokens: int = 3000,
    oos_steps: list | None = None,
    oos_outcome: str = "chat_reply",
    multi_steps: list | None = None,
    multi_outcome: str = "answered",
    multi_answer: str = "Alpha University leads with 6 papers [step 1].",
    other_steps: list | None = None,
    other_terminal: str = "final",
    other_error: str | None = None,
    other_stages: list[str] | None = None,
) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    default_step = {
        "step": 1,
        "tool": "aggregate",
        "result_kind": "ranking",
        "args": {"by": "organization"},
        "status": "ok",
        "rows": [{"id": "organization:1", "name": "Alpha University", "paper_count": 6}],
        "row_count": 1,
        "total_count": 1,
        "columns": [{"key": "name", "label": "Organization", "format": "text"},
                    {"key": "paper_count", "label": "Papers", "format": "int"}],
    }
    m_steps = [default_step] if multi_steps is None else multi_steps
    o_steps = [default_step] if other_steps is None else other_steps
    c_steps = [] if oos_steps is None else oos_steps

    payloads = [
        {
            "id": "oos-1",
            "question": "hi",
            "run": 1,
            "terminal": "final",
            "events": [],
            "final": {"mode": "chat", "outcome": oos_outcome, "steps": c_steps, "answer": "Hello!"},
        },
        {
            "id": "multi-1",
            "question": "Which orgs?",
            "run": 1,
            "terminal": "final",
            "events": [{"type": "status", "data": {"stage": "retrieving"}},
                       {"type": "status", "data": {"stage": "synthesizing"}}],
            "final": {
                "mode": "multi_hop",
                "outcome": multi_outcome,
                "steps": m_steps,
                "answer_steps": [s["step"] for s in m_steps if s.get("tool") != "find"],
                "answer_source": "model",
                "answer": multi_answer,
            },
        },
        {
            "id": "other-1",
            "question": "How many?",
            "run": 1,
            "terminal": other_terminal,
            "events": [{"type": "status", "data": {"stage": st}} for st in (other_stages or ["retrieving", "synthesizing"])],
            "final": {
                "mode": "multi_hop",
                "outcome": "answered" if other_terminal == "final" else "error",
                "steps": o_steps,
                "answer_steps": [s["step"] for s in o_steps if s.get("tool") != "find"],
                "answer_source": "model",
                "answer": "Alpha University leads with 6 papers [step 1].",
                **({"error": other_error} if other_error else {}),
            },
        },
    ]
    (directory / "payloads.jsonl").write_text("\n".join(json.dumps(p) for p in payloads) + "\n", encoding="utf-8")

    verdicts = [
        {"id": "oos-1", "run": 1, "outcome": oos_outcome, "structural_pass": True, "assertions": {"outcome": True}},
        {"id": "multi-1", "run": 1, "outcome": multi_outcome, "structural_pass": structural_pass >= 2,
         "assertions": {"outcome": structural_pass >= 2}},
        {"id": "other-1", "run": 1, "outcome": "answered", "structural_pass": structural_pass >= 3,
         "assertions": {"outcome": structural_pass >= 3}},
    ]
    (directory / "assertions.jsonl").write_text("\n".join(json.dumps(v) for v in verdicts) + "\n", encoding="utf-8")

    agg = {
        "turns": 3,
        "structural_pass": structural_pass,
        "render_pass": 3,
        "row_kind": {"matched": 2, "expected": 2, "rate": 1.0},
        "answerable_declined_or_clarified": 0,
        "latency_s": {"n": 3, "median": 1.0, "p95": 1.0},
        "tokens": {"n": 3, "median": median_tokens, "p95": median_tokens},
    }
    (directory / "summary.json").write_text(json.dumps({"aggregate": agg, "per_run": {"1": agg}}), encoding="utf-8")
    return directory


def test_gate_passes_valid_run_and_flags_token_growth(gate_mod, tmp_path: Path):
    suite = _write_suite(tmp_path / "suite.jsonl")
    prev = _make_bundle(tmp_path / "prev", structural_pass=3, median_tokens=3000)
    curr = _make_bundle(tmp_path / "curr", structural_pass=3, median_tokens=3600)
    res = gate_mod.evaluate_gate(prev_dir=prev, curr_dir=curr, suite_path=suite, writer_gate=True)
    assert res["pass_gate"] is True
    assert res["runs"][0]["token_growth_flagged"] is True
    assert res["runs"][0]["token_growth_pct"] == 20.0


@pytest.mark.parametrize("failure,kwargs", [
    ("structural", {"structural_pass": 0}),
    ("chat", {"oos_steps": [{"step": 1, "tool": "find"}]}),
    ("zero_tool_answerable", {"multi_steps": [], "multi_outcome": "clarify"}),
    ("lost_all_steps", {"multi_steps": [], "multi_outcome": "answered"}),
    ("lookup_only_answers", {"other_steps": [{"step": 1, "tool": "find"}], "other_stages": ["synthesizing"]}),
    ("cap_errors", {"other_terminal": "error", "other_error": "conversation_full: limit"}),
    ("tokens", {"median_tokens": 5001}),
])
def test_general_gate_failures(gate_mod, tmp_path: Path, failure: str, kwargs: dict):
    suite = _write_suite(tmp_path / "suite.jsonl")
    prev = _make_bundle(tmp_path / "prev", structural_pass=3, median_tokens=3000)
    curr = _make_bundle(tmp_path / "curr", **kwargs)
    res = gate_mod.evaluate_gate(prev_dir=prev, curr_dir=curr, suite_path=suite)
    assert res["pass_gate"] is False
    assert res["runs"][0]["checks"][failure] is False


def test_writer_gate_rejects_target_misattribution_and_false_claims(gate_mod, tmp_path: Path):
    suite = _write_suite(tmp_path / "suite.jsonl")
    prev = _make_bundle(tmp_path / "prev")
    curr = _make_bundle(
        tmp_path / "curr",
        multi_answer="Alpha University leads with 99 papers [step 1]. The table has the rest.",
    )
    res = gate_mod.evaluate_gate(prev_dir=prev, curr_dir=curr, suite_path=suite, writer_gate=True)
    assert res["pass_gate"] is False
    wchecks = res["runs"][0]["writer"]["checks"]
    assert wchecks["target_zero_pass"] is False
    assert wchecks["false_claims_pass"] is False


def test_writer_gate_enforces_list_coverage_against_prev(gate_mod, tmp_path: Path):
    suite = _write_suite(tmp_path / "suite.jsonl")
    three_rows = [
        {"id": "organization:1", "name": "Alpha University", "paper_count": 6},
        {"id": "organization:2", "name": "Beta Institute", "paper_count": 5},
        {"id": "organization:3", "name": "Gamma Lab", "paper_count": 4},
    ]
    step_three = {
        "step": 1,
        "tool": "aggregate",
        "result_kind": "ranking",
        "args": {"by": "organization"},
        "status": "ok",
        "rows": three_rows,
        "row_count": 3,
        "total_count": 3,
        "columns": [
            {"key": "name", "label": "Organization", "format": "text"},
            {"key": "paper_count", "label": "Papers", "format": "int"},
        ],
    }
    prev = _make_bundle(
        tmp_path / "prev",
        multi_steps=[step_three],
        multi_answer="Alpha University leads [step 1].\n- Alpha University: 6\n- Beta Institute: 5\n- Gamma Lab: 4",
        other_steps=[step_three],
    )
    # Note: other-1 also drops to 1 entity since its default answer only names Alpha University,
    # while prev has list coverage failure on other-1 (count=1) and curr adds multi-1 (count=2).
    curr = _make_bundle(
        tmp_path / "curr",
        multi_steps=[step_three],
        multi_answer="Alpha University leads [step 1].\n- Alpha University: 6",
        other_steps=[step_three],
    )
    res = gate_mod.evaluate_gate(prev_dir=prev, curr_dir=curr, suite_path=suite, writer_gate=True)
    assert res["pass_gate"] is False
    wchecks = res["runs"][0]["writer"]["checks"]
    assert wchecks["list_coverage_pass"] is False
    assert res["runs"][0]["writer"]["list_coverage_failures_count"] == 2
    assert res["runs"][0]["writer"]["prev_list_coverage_failures_count"] == 1


def test_writer_gate_rejects_raw_field_labels(gate_mod, tmp_path: Path):
    suite = _write_suite(tmp_path / "suite.jsonl")
    prev = _make_bundle(tmp_path / "prev")
    curr = _make_bundle(
        tmp_path / "curr",
        multi_answer="Alpha University leads [step 1].\n- Name: Alpha University, Papers: 6",
    )
    res = gate_mod.evaluate_gate(prev_dir=prev, curr_dir=curr, suite_path=suite, writer_gate=True)
    assert res["pass_gate"] is False
    wchecks = res["runs"][0]["writer"]["checks"]
    assert wchecks["raw_labels_pass"] is False
    assert res["runs"][0]["writer"]["raw_labels_case_ids"] == ["multi-1"]
