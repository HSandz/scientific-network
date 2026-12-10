"""Focused unit tests for Phase 5.5 pilot-only adapter (no real model calls)."""

from pathlib import Path
import pytest

from scientific_network.evaluation.phase5_pilot import (
    DEFAULT_INVOCATION_BUDGET,
    _agy_cmd,
    _claim_subgroup_stats,
    _claude_cmd,
    _codex_cmd,
    _confusion_matrix_3x3,
    extract_json_object,
    resolve_exact_span,
    sanitize_claim_packet,
    sanitize_paper_packet,
)


def test_sanitize_projections_strip_design_and_labels():
    claim = {
        "unit_id": "u1",
        "task": "uses_method",
        "claim": {"subject": "p1", "object": "m1"},
        "evidence": [{"evidence_id": "e1"}],
        "stratum": "AAAI_2021",
        "design_weight": 12.5,
        "inclusion_probability": 0.08,
        "stratum_population_n": 100,
        "stratum_sample_n": 8,
        "evaluation_status": "NOT_STARTED",
        "verdict": None,
        "is_pilot": True,
    }
    sc = sanitize_claim_packet(claim)
    assert set(sc.keys()) == {"unit_id", "task", "claim", "evidence"}

    paper = {
        "paper_id": "paper:aaai:2021:1",
        "title": "Test",
        "abstract": "Abstract",
        "annotation_text": "Test\nAbstract",
        "annotation_text_sha256": "a" * 64,
        "text_scope": "official_title_and_abstract",
        "gold_entities": [],
        "gold_topics": [],
        "stratum": "X",
        "design_weight": 5.0,
    }
    sp = sanitize_paper_packet(paper)
    assert set(sp.keys()) == {
        "paper_id",
        "title",
        "abstract",
        "annotation_text",
        "annotation_text_sha256",
        "text_scope",
    }


def test_resolve_exact_span_deterministic():
    text = "We propose AlphaNet. AlphaNet outperforms baselines on CIFAR-10."
    assert resolve_exact_span(text, {"text": "CIFAR-10"}, paper_id="p1", kind="Dataset") == (
        55, 63, "CIFAR-10", "unique_exact_substring"
    )
    assert resolve_exact_span(text, {"text": "AlphaNet", "occurrence_index": 1}, paper_id="p1", kind="Method") == (
        21, 29, "AlphaNet", "occurrence_index:1_of_2"
    )
    assert resolve_exact_span(text, {"text": "AlphaNet", "start": 11, "end": 19}, paper_id="p1", kind="Method") == (
        11, 19, "AlphaNet", "explicit_exact_offsets"
    )
    with pytest.raises(ValueError, match="ambiguous substring"):
        resolve_exact_span(text, {"text": "AlphaNet"}, paper_id="p1", kind="Method")
    with pytest.raises(ValueError, match="not found"):
        resolve_exact_span(text, {"text": "BetaNet"}, paper_id="p1", kind="Method")


def test_extract_json_object_with_fences():
    raw = "```json\n{\"verdicts\": [{\"unit_id\": \"u1\", \"verdict\": \"CORRECT\"}]}\n```"
    obj = extract_json_object(raw)
    assert obj["verdicts"][0]["unit_id"] == "u1"


def test_pilot_subgroup_stats_and_confusion_matrix():
    pkts = [
        {"unit_id": "u1", "task": "uses_method", "claim": {}},
        {"unit_id": "u2", "task": "organization_sector", "claim": {"stated_sector": "unknown"}},
        {"unit_id": "u3", "task": "cites", "claim": {}},
    ]
    verdicts = {
        "u1": {"verdict": "CORRECT"},
        "u2": {"verdict": "UNVERIFIABLE"},
        "u3": {"verdict": "UNVERIFIABLE"},
    }
    sg = _claim_subgroup_stats(pkts, verdicts)
    assert sg["n_planned"] == 3
    assert sg["n_scorable"] == 2
    assert sg["unknown_sector_abstentions"] == 1
    assert sg["counts"] == {"correct": 1, "incorrect": 0, "unverifiable": 1}
    assert sg["decided_precision"] == 1.0
    assert sg["verified_correct_fraction"] == 0.5
    assert sg["correctness_bounds"] == [0.5, 1.0]

    mat = _confusion_matrix_3x3(
        {"u1": "CORRECT", "u2": "UNVERIFIABLE", "u3": "UNVERIFIABLE"},
        {"u1": "CORRECT", "u2": "UNVERIFIABLE", "u3": "INCORRECT"},
        ["u1", "u2", "u3"],
    )
    assert mat["CORRECT"]["CORRECT"] == 1
    assert mat["UNVERIFIABLE"]["UNVERIFIABLE"] == 1
    assert mat["UNVERIFIABLE"]["INCORRECT"] == 1


def test_low_effort_and_isolation_commands():
    assert DEFAULT_INVOCATION_BUDGET == 11

    codex_cmd = _codex_cmd(Path("/tmp/empty"), Path("/tmp/last.txt"))
    assert "--ignore-user-config" in codex_cmd
    assert "--ephemeral" in codex_cmd
    assert "-s" in codex_cmd and "read-only" in codex_cmd
    assert "-m" in codex_cmd and "gpt-6.2-sol" in codex_cmd
    assert 'model_reasoning_effort="low"' in codex_cmd
    assert 'model_reasoning_effort="medium"' not in codex_cmd
    for feat in ("apps", "hooks", "memories", "plugins", "shell_tool", "in_app_browser"):
        assert feat in codex_cmd

    claude_cmd = _claude_cmd()
    assert "--model" in claude_cmd and "opus" in claude_cmd
    assert "--effort" in claude_cmd and "low" in claude_cmd
    assert "--safe-mode" in claude_cmd
    assert "--tools" in claude_cmd and "" in claude_cmd
    assert "--strict-mcp-config" in claude_cmd
    assert "--disable-slash-commands" in claude_cmd
    assert "--no-session-persistence" in claude_cmd

    agy_cmd = _agy_cmd()
    assert "--new-project" in agy_cmd
    assert "--model" in agy_cmd and "gemini-4-neon-low" in agy_cmd
    assert "--effort" in agy_cmd and "low" in agy_cmd
    assert "--mode" in agy_cmd and "plan" in agy_cmd
    assert "--sandbox" in agy_cmd
    assert "--disable-slash-commands" in agy_cmd
    assert "--settings" in agy_cmd
    assert "--input-format" in agy_cmd and "--output-format" in agy_cmd and "stream-json" in agy_cmd
