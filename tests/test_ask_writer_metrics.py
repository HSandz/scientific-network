"""Unit tests for apps/research-explorer/scripts/ask_writer_metrics.py."""
from __future__ import annotations

from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "apps/research-explorer/scripts"


@pytest.fixture()
def metrics_mod(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import ask_writer_metrics
    return ask_writer_metrics


def _record(
    cid: str,
    answer: str,
    *,
    rows: list[dict] | None = None,
    total_count: int | None = None,
    extra_steps: list[dict] | None = None,
    caveats: list[str] | None = None,
    source: str = "model",
    attempts: int | None = None,
) -> dict:
    cols = [
        {"key": "name", "label": "Organization", "format": "text"},
        {"key": "paper_count", "label": "Papers", "format": "int"},
    ]
    step_rows = rows if rows is not None else [
        {"id": "organization:1", "name": "Alpha University", "paper_count": 6},
        {"id": "organization:2", "name": "Beta Institute", "paper_count": 4},
    ]
    steps = list(extra_steps or [])
    ans_step = {
        "step": len(steps) + 1,
        "tool": "aggregate",
        "result_kind": "ranking",
        "title": "Papers by organization",
        "columns": cols,
        "rows": step_rows,
        "row_count": len(step_rows),
        "total_count": total_count if total_count is not None else len(step_rows),
        "caveats": caveats or [],
    }
    steps.append(ans_step)
    agent_meta = {"rounds": 1, "tool_calls": len(steps)}
    if attempts is not None:
        agent_meta["writer_attempts"] = attempts
    return {
        "id": cid,
        "question": "Which organizations published the most?",
        "run": 1,
        "final": {
            "mode": "multi_hop",
            "answer": answer,
            "answer_source": source,
            "answer_steps": [ans_step["step"]],
            "steps": steps,
            "linked": [],
            "agent": agent_meta,
        },
    }


def test_detects_cross_row_misattribution_and_bad_number(metrics_mod):
    r_cross = _record("cmp-1", "1. Alpha University: 4 papers\n2. Beta Institute: 6 papers")
    r_invented = _record("multi-1", "Alpha University leads with 99 papers [step 1].")
    res = metrics_mod.analyze_run([r_cross, r_invented])
    assert res["misattributed_case_ids"] == ["cmp-1", "multi-1"]


def test_detects_non_answer_step_number_leakage(metrics_mod):
    prior = {
        "step": 1,
        "tool": "neighbors",
        "result_kind": "neighborhood",
        "columns": [{"key": "name", "label": "Name", "format": "text"},
                    {"key": "support_count", "label": "Shared", "format": "int"}],
        "rows": [{"id": "organization:9", "name": "Gamma Lab", "support_count": 42}],
        "row_count": 1,
        "total_count": 1,
    }
    rec = _record("collab-3", "Alpha University has 42 collaborators [step 2].", extra_steps=[prior])
    res = metrics_mod.analyze_run([rec])
    assert res["non_answer_step_numbers_case_ids"] == ["collab-3"]
    assert res["misattributed_case_ids"] == ["collab-3"]


def test_false_rest_and_n_of_m_vs_valid_claims(metrics_mod):
    false_rest = _record(
        "c1",
        "Alpha University leads with 6 papers.\n- Alpha University: 6\n- Beta Institute: 4\nThe table has the rest.",
        total_count=2,
    )
    false_nofm = _record("c2", "Showing 2 of 2 organizations.", total_count=2)
    valid_nofm = _record("c3", "Showing 2 of 20 organizations.", total_count=20)
    valid_caveat = _record(
        "c4",
        "Alpha University leads with 6 papers (only 13,181 of 13,617 papers have affiliations).",
        total_count=2,
        caveats=["Only 13,181 of 13,617 papers have recorded affiliations."],
    )
    res = metrics_mod.analyze_run([false_rest, false_nofm, valid_nofm, valid_caveat])
    assert res["false_rest_or_n_of_m_case_ids"] == ["c1", "c2"]


def test_counts_fallbacks_and_retries_and_in_at_on_not_merged(metrics_mod):
    ok = _record(
        "ok-1",
        "Alpha University in AAAI published 6 papers [step 1].",
        attempts=2,
    )
    fb = _record("fb-1", "Alpha University leads with 6 papers [step 1].", source="fallback", attempts=2)
    res = metrics_mod.analyze_run([ok, fb])
    assert res["misattributed_count"] == 0
    assert res["fallback_case_ids"] == ["fb-1"]
    assert res["fallback_rate"] == 0.5
    assert res["retries_recorded"] is True
    assert res["retry_case_ids"] == ["fb-1", "ok-1"]


def test_comparison_sentence_with_parenthetical_org_suffix_is_not_false_row_mismatch(metrics_mod):
    rec = _record(
        "cmp-2",
        "Tencent has 328 papers compared to Alibaba Group (China) with 238 papers [step 1].",
        rows=[
            {"id": "organization:1", "name": "Tencent (China)", "paper_count": 328},
            {"id": "organization:2", "name": "Alibaba Group (China)", "paper_count": 238},
        ],
    )
    res = metrics_mod.analyze_run([rec])
    assert res["misattributed_count"] == 0


def test_list_line_row_mismatch_fails_while_multi_clause_prose_passes(metrics_mod):
    bad_list = _record("list-1", "1. Alpha University: 4 papers")
    ok_prose = _record(
        "prose-1",
        "Alpha University leads with 6 papers, followed by another organization with 4 papers [step 1].",
    )
    res = metrics_mod.analyze_run([bad_list, ok_prose])
    assert res["misattributed_case_ids"] == ["list-1"]


def test_list_coverage_pass_fail_and_exemptions(metrics_mod):
    five_rows = [
        {"id": f"organization:{i}", "name": name, "paper_count": 10 - i}
        for i, name in enumerate(["Alpha University", "Beta Institute", "Gamma Lab", "Delta Tech", "Epsilon College"], 1)
    ]
    trend_rows = [
        {"id": f"method:{i}", "name": name, "class": "rising", "total_papers": 20 - i}
        for i, name in enumerate(["Large Language Models", "Graph Contrastive Learning", "Diffusion Models", "U-Net", "RL"], 1)
    ]
    passing = _record(
        "rank-pass",
        "Alpha University leads [step 1].\n- Alpha University: 9 papers\n- Beta Institute: 8 papers\n- Gamma Lab: 7 papers",
        rows=five_rows,
    )
    failing_ranking = _record(
        "rank-fail",
        "Alpha University leads with 9 papers [step 1].\n- Alpha University: 9 papers",
        rows=five_rows,
    )
    failing_trend = _record(
        "trend-fail",
        "Large Language Models leads among rising methods [step 1].\n- Large Language Models: 19 papers, rising",
        rows=trend_rows,
    )
    failing_trend["final"]["steps"][0]["result_kind"] = "trend"
    failing_trend["final"]["steps"][0]["metric"] = "total_papers"
    failing_trend["final"]["steps"][0]["columns"] = [
        {"key": "name", "label": "Subject", "format": "text"},
        {"key": "class", "label": "Trend", "format": "text"},
        {"key": "total_papers", "label": "Papers", "format": "int"},
    ]

    exempt_text = _record(
        "text-exempt",
        "One matching passage discusses Alpha University.",
        rows=five_rows,
    )
    exempt_text["final"]["steps"][0]["tool"] = "search_text"
    exempt_text["final"]["steps"][0]["result_kind"] = "context"

    exempt_chat = _record("chat-exempt", "Hello!", rows=five_rows)
    exempt_chat["final"]["mode"] = "chat"

    exempt_clarify = _record("clarify-exempt", "Which entity?", rows=five_rows)
    exempt_clarify["final"]["outcome"] = "clarify"

    res = metrics_mod.analyze_run([passing, failing_ranking, failing_trend, exempt_text, exempt_chat, exempt_clarify])
    assert res["list_coverage_failures_case_ids"] == ["rank-fail", "trend-fail"]
    assert res["list_coverage_failures_count"] == 2

    value_rows = [
        {"year": 2021, "paper_count": 12},
        {"year": 2022, "paper_count": 25},
        {"year": 2023, "paper_count": 41},
    ]
    val_pass = _record("val-pass", "Papers rose from 12 to 25 and 41 [step 1].", rows=value_rows)
    val_pass["final"]["steps"][0]["metric"] = "paper_count"
    val_pass["final"]["steps"][0]["columns"] = [
        {"key": "year", "label": "Year", "format": "int"},
        {"key": "paper_count", "label": "Papers", "format": "int"},
    ]
    res_val = metrics_mod.analyze_run([val_pass])
    assert res_val["list_coverage_failures_count"] == 0


def test_raw_field_labels_metric_passing_and_failing(metrics_mod):
    clean = _record(
        "clean-1",
        "Alpha University leads with 6 papers [step 1].\n- Alpha University: 6 papers\n- Beta Institute: 4 papers",
    )
    leaked_prefix = _record(
        "leak-prefix",
        "Alpha University leads [step 1].\n- Name: Alpha University, Papers: 6",
    )
    leaked_bare = _record(
        "leak-bare",
        "Papers declined [step 1].\n- 2021:",
    )
    res = metrics_mod.analyze_run([clean, leaked_prefix, leaked_bare])
    assert res["raw_labels_case_ids"] == ["leak-bare", "leak-prefix"]
    assert res["raw_labels_count"] == 2
    assert "Name:" in res["raw_labels_details"]["leak-prefix"]
    assert "Papers:" in res["raw_labels_details"]["leak-prefix"]
