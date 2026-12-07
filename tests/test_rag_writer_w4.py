"""Unit tests for W4 writer input, column meanings, and per-kind fallback."""
from __future__ import annotations

import pytest

from scientific_network.rag.answer import (
    check_shown_claims,
    render_results,
    writer_trace,
)
from scientific_network.rag.tools import column, metric_column


def test_columns_carry_meaning_and_trace_includes_only_answer_steps_and_assumptions():
    cols = [column("rank", "Rank", "int"), column("name", "Organization"), metric_column("paper_count")]
    assert all(c.get("meaning") for c in cols)
    steps = [
        {"step": 1, "tool": "find", "result_kind": "entity", "columns": [column("name", "Name")],
         "rows": [{"name": "Alpha"}], "row_count": 1, "total_count": 1},
        {"step": 2, "tool": "aggregate", "result_kind": "ranking", "title": "Old attempt",
         "columns": cols, "rows": [{"rank": 1, "name": "Wrong Org", "paper_count": 99}],
         "row_count": 1, "total_count": 1},
        {"step": 3, "tool": "aggregate", "result_kind": "ranking", "title": "Final ranking",
         "columns": cols, "rows": [{"rank": 1, "name": "Alpha University", "paper_count": 6}],
         "row_count": 1, "total_count": 10, "population_papers": 1578},
    ]
    trace = writer_trace(steps, {3}, assumptions=["Read 'AAAI 2023' as venue AAAI in 2023."])
    assert [s["step"] for s in trace["steps"]] == [3]
    s3 = trace["steps"][0]
    assert s3["rows_shown"] == 1
    assert s3["rows_total"] == 10
    assert "shown" not in s3
    assert s3["population_papers"] == 1578
    assert "population_meaning" in s3
    assert all("meaning" in c and c["meaning"] for c in s3["columns"])
    assert trace["assumptions"] == ["Read 'AAAI 2023' as venue AAAI in 2023."]


def test_shown_claims_rejects_false_rest_and_invalid_n_of_m():
    trace = {"steps": [{"step": 1, "rows_shown": 2, "rows_total": 2, "rows": [{"a": 1}, {"a": 2}],
                        "caveats": ["Only 13,181 of 13,617 papers have affiliations."]}]}
    assert check_shown_claims("Alpha leads. The table has the rest.", trace)
    assert check_shown_claims("Showing 2 of 2 results.", trace)
    assert check_shown_claims("Only 13,181 of 13,617 papers have affiliations.", trace) == []


def test_population_papers_satisfies_check_results_used_and_connectors_do_not_merge():
    from scientific_network.rag.answer import check_results_used, unsupported_names

    step = {
        "step": 1,
        "tool": "aggregate",
        "result_kind": "ranking",
        "columns": [column("name", "Organization"), metric_column("paper_count")],
        "rows": [{"id": "o1", "name": "Alpha University", "paper_count": 576}],
        "row_count": 1,
        "total_count": 2047,
        "population_papers": 13617,
    }
    trace = writer_trace([step], {1})
    assert check_results_used("The collection contains 13,617 distinct papers [step 1].", [step], trace, "How many papers?") == []
    assert unsupported_names("Papers by Tsinghua University at AAAI and Peking University in IJCAI.", "Tsinghua University; Peking University; AAAI; IJCAI") == []


@pytest.mark.parametrize("kind,row,extra", [
    ("ranking", {"id": "o1", "name": "Alpha University", "paper_count": 60}, {"metric": "paper_count", "total_count": 635}),
    ("comparison", {"id": "o1", "name": "Alpha University", "paper_count": 10}, {"metric": "paper_count", "total_count": 1}),
    ("series", {"id": "2021", "name": "2021", "type": "Year", "year": 2021, "paper_count": 20}, {"metric": "paper_count", "total_count": 1}),
    ("trend", {"id": "m1", "name": "Transformers", "total_papers": 151, "class": "rising"}, {"total_count": 1}),
    ("growth", {"id": "o1", "name": "Alpha University", "share_delta": 0.2}, {"metric": "share_delta", "total_count": 1}),
    ("neighborhood", {"id": "o2", "name": "Beta Institute", "support_count": 12}, {"metric": "support_count", "total_count": 5}),
    ("path", {"source_name": "Alpha", "target_name": "Paper 1"}, {"total_count": 1}),
    ("paper_list", {"id": "paper:aaai:2024:1", "name": "Study 1", "in_citations": 5}, {"total_count": 10, "population_papers": 10}),
    ("profile", {"id": "o1", "name": "Alpha University", "paper_count": 485}, {"total_count": 1}),
    ("community", {"id": "o1", "name": "Alpha University", "community_report": "Multimodal AI"}, {"total_count": 50}),
    ("context", {"id": "paper:aaai:2024:1", "name": "Study 1", "excerpt": "Contrastive loss helps."}, {"total_count": 1}),
    ("findings", {"claim": "Multimodal learning is dominant."}, {"total_count": 1}),
])
def test_fallback_writes_one_sentence_per_kind_without_row_dump_or_no_summary(kind, row, extra):
    cols = [column("name", "Name"), column("paper_count", "Papers", "int"),
            column("share_delta", "Change", "share_change"), column("support_count", "Shared", "int")]
    step = {"step": 1, "tool": "aggregate", "result_kind": kind, "status": "ok", "empty": False,
            "columns": cols, "rows": [row], "row_count": 1, **extra}
    for lang in ("en", "vi"):
        text = render_results([step], {1}, lang)
        assert "could not write a summary" not in text.lower()
        assert "không viết được bản tóm tắt" not in text.lower()
        assert "[step 1]" in text
        assert "\n- " not in text
        if extra.get("total_count", 1) > 1 and kind not in ("profile", "community"):
            assert "1 of" in text or "1 trên" in text
        else:
            assert "1 of" not in text
