"""Unit tests for W4 Step G1: column meanings, honest counts, fallback, count-2."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from scientific_network.rag.answer import (
    check_absence_claims,
    check_hybrid_prose,
    check_paper_scope,
    check_results_used,
    check_table_size_claims,
    compact_trace,
    is_list_step,
    render_results,
    render_step_items,
    truncation_footer,
    verify_answer,
    write_answer,
    writer_trace,
)
from scientific_network.rag.tools import column, metric_column


def test_columns_carry_meaning_and_trace_separates_rows_shown_total_and_in_prompt():
    cols = [column("rank", "Rank", "int"), column("name", "Organization"), metric_column("paper_count")]
    assert all(c.get("meaning") for c in cols)
    twenty_five_rows = [
        {"id": f"organization:{i}", "rank": i, "name": f"University {i}", "paper_count": 100 - i}
        for i in range(1, 26)
    ]
    steps = [
        {
            "step": 1,
            "tool": "find",
            "result_kind": "entity",
            "columns": [column("name", "Name")],
            "rows": [{"name": "Alpha"}],
            "row_count": 1,
            "total_count": 1,
        },
        {
            "step": 2,
            "tool": "aggregate",
            "result_kind": "ranking",
            "title": "Prior rejected step",
            "columns": cols,
            "rows": [{"rank": 1, "name": "Wrong Org", "paper_count": 99}],
            "row_count": 1,
            "total_count": 1,
        },
        {
            "step": 3,
            "tool": "aggregate",
            "result_kind": "ranking",
            "title": "Papers by organization",
            "columns": cols,
            "rows": twenty_five_rows,
            "row_count": 25,
            "total_count": 2033,
            "population_papers": 1578,
        },
    ]
    trace = writer_trace(steps, {3}, assumptions=["Read 'AAAI 2023' as venue AAAI in 2023."])
    assert [s["step"] for s in trace["steps"]] == [3]
    s3 = trace["steps"][0]
    assert s3["rows_shown"] == 25
    assert s3["rows_total"] == 2033
    assert s3["rows_in_prompt"] == 10
    assert len(s3["rows"]) == 10
    assert "shown" not in s3
    assert s3["population_papers"] == 1578
    assert "population_meaning" in s3
    assert all("meaning" in c and c["meaning"] for c in s3["columns"])
    assert trace["assumptions"] == ["Read 'AAAI 2023' as venue AAAI in 2023."]


def test_trace_omits_rows_in_prompt_when_not_truncated_and_omits_pop_on_profile():
    cols = [column("name", "Entity"), metric_column("paper_count")]
    step = {
        "step": 1,
        "tool": "profile",
        "result_kind": "profile",
        "columns": cols,
        "rows": [{"id": "method:1", "name": "MARL", "paper_count": 24}],
        "row_count": 1,
        "total_count": 1,
        "population_papers": 24,
    }
    trace = writer_trace([step], {1})
    s1 = trace["steps"][0]
    assert s1["rows_shown"] == 1
    assert s1["rows_total"] == 1
    assert "rows_in_prompt" not in s1
    assert "population_papers" not in s1


def test_table_size_claims_and_prompt_cap_leakage_are_rejected():
    cols = [column("name", "Paper"), column("year", "Year", "int")]
    seventeen_rows = [{"id": f"paper:aaai:2024:{i}", "name": f"Study {i}", "year": 2024, "type": "Paper"} for i in range(1, 18)]
    step = {
        "step": 1,
        "tool": "search_text",
        "result_kind": "context",
        "columns": cols,
        "rows": seventeen_rows,
        "row_count": 17,
        "total_count": None,
        "caveats": ["Only 13,181 of 13,617 papers have affiliations."],
    }
    trace = writer_trace([step], {1})
    assert trace["steps"][0]["rows_shown"] == 17
    assert trace["steps"][0]["rows_total"] == 17
    assert trace["steps"][0]["rows_in_prompt"] == 10

    assert check_table_size_claims("Study 1 leads. The table has the rest.", trace)
    assert check_table_size_claims("Only 10 rows are displayed.", trace)
    assert check_table_size_claims("The results show 10 of 17 papers.", trace)
    assert check_table_size_claims("Only 13,181 of 13,617 papers have affiliations.", trace) == []

    errs = verify_answer("Only 10 rows are displayed [step 1].", trace, "Find papers about hallucinations.")
    assert errs


def test_truncation_footer_only_when_rows_total_gt_rows_shown():
    cols = [column("name", "Organization"), metric_column("paper_count")]
    ranking = {
        "step": 1,
        "tool": "aggregate",
        "result_kind": "ranking",
        "status": "ok",
        "columns": cols,
        "rows": [{"id": f"o:{i}", "type": "Organization", "name": f"Org {i}", "paper_count": 100 - i} for i in range(10)],
        "row_count": 10,
        "total_count": 2047,
    }
    assert truncation_footer([ranking], {1}, "en") == ["10 of 2,047 organizations shown [step 1]."]

    context = {
        "step": 1,
        "tool": "search_text",
        "result_kind": "context",
        "status": "ok",
        "columns": [column("name", "Match")],
        "rows": [{"id": f"p:{i}", "type": "Paper", "name": f"Paper {i}"} for i in range(17)],
        "row_count": 17,
        "total_count": None,
    }
    assert truncation_footer([context], {1}, "en") == []


def test_count2_population_papers_and_connector_split_pass():
    cols = [column("rank", "Rank", "int"), column("name", "Organization"), metric_column("paper_count")]
    step = {
        "step": 1,
        "tool": "aggregate",
        "result_kind": "ranking",
        "status": "ok",
        "columns": cols,
        "rows": [{"id": "o:1", "name": "Tsinghua University", "paper_count": 90, "type": "Organization"}],
        "row_count": 1,
        "total_count": 755,
        "population_papers": 1578,
    }
    trace = writer_trace([step], {1})
    ans = "AAAI published 1,578 papers in 2023, led by Tsinghua University at AAAI [step 1]."
    assert verify_answer(ans, trace, "How many papers did AAAI publish in 2023?") == []
    assert check_results_used("AAAI published 1,578 papers in 2023 [step 1].", [step], trace, "How many papers?") == []


def test_write_answer_tracks_tokens_and_appends_truncation_only_when_needed():
    class StubLLM:
        def __init__(self, reply: str) -> None:
            self.reply = reply
            self.tokens = 100

        def complete(self, **kwargs):
            self.tokens += 350
            return SimpleNamespace(content=self.reply, cache_hit=False, prompt_tokens=250, completion_tokens=100)

    cols = [column("name", "Organization"), metric_column("paper_count")]
    rows = [{"id": f"o:{i}", "type": "Organization", "name": f"Org {i}", "paper_count": 20 - i} for i in range(10)]
    step = {
        "step": 1,
        "tool": "aggregate",
        "result_kind": "ranking",
        "status": "ok",
        "columns": cols,
        "rows": rows,
        "row_count": 10,
        "total_count": 2047,
    }
    llm = StubLLM("Org 0 leads with 20 papers [step 1].\n- Org 0: 20 papers\n- Org 1: 19 papers\n- Org 2: 18 papers")
    res = write_answer("Top orgs?", [step], llm, final_numbers={1})
    assert res["source"] == "model"
    assert res["writer_tokens"] == 350
    assert res["answer"].endswith("10 of 2,047 organizations shown [step 1].")


@pytest.mark.parametrize(
    "kind,row,extra",
    [
        ("ranking", {"id": "o1", "name": "Alpha University", "paper_count": 60, "type": "Organization"}, {"metric": "paper_count", "total_count": 635}),
        ("comparison", {"id": "o1", "name": "Alpha University", "paper_count": 10, "type": "Organization"}, {"metric": "paper_count", "total_count": 1}),
        ("series", {"id": "2021", "name": "2021", "type": "Year", "year": 2021, "paper_count": 20}, {"metric": "paper_count", "total_count": 1}),
        ("trend", {"id": "m1", "name": "Transformers", "total_papers": 151, "class": "rising"}, {"total_count": 1}),
        ("growth", {"id": "o1", "name": "Alpha University", "share_delta": 0.2}, {"metric": "share_delta", "total_count": 1}),
        ("neighborhood", {"id": "o2", "name": "Beta Institute", "support_count": 12}, {"metric": "support_count", "total_count": 5}),
        ("path", {"source_name": "Alpha", "target_name": "Paper 1"}, {"total_count": 1}),
        ("paper_list", {"id": "paper:aaai:2024:1", "name": "Study 1", "in_citations": 5, "type": "Paper"}, {"total_count": 10, "population_papers": 10}),
        ("profile", {"id": "o1", "name": "Alpha University", "paper_count": 485, "type": "Organization"}, {"total_count": 1}),
        ("community", {"id": "o1", "name": "Alpha University", "community_report": "Multimodal AI"}, {"total_count": 50}),
        ("context", {"id": "paper:aaai:2024:1", "name": "Study 1", "excerpt": "Contrastive loss helps.", "type": "Paper"}, {"total_count": 1}),
        ("findings", {"claim": "Multimodal learning is dominant."}, {"total_count": 1}),
    ],
)
def test_fallback_writes_one_sentence_per_kind_without_row_dump_or_no_summary(kind, row, extra):
    cols = [
        column("name", "Name"),
        column("paper_count", "Papers", "int"),
        column("share_delta", "Change", "share_change"),
        column("support_count", "Shared", "int"),
    ]
    step = {
        "step": 1,
        "tool": "aggregate",
        "result_kind": kind,
        "status": "ok",
        "empty": False,
        "columns": cols,
        "rows": [row],
        "row_count": 1,
        **extra,
    }
    for lang in ("en", "vi"):
        text = render_results([step], {1}, lang)
        assert "could not write a summary" not in text.lower()
        assert "không viết được bản tóm tắt" not in text.lower()
        assert "[step 1]" in text
        assert "\n- " not in text
        assert "1 of" not in text and "1 trên" not in text


@pytest.mark.parametrize("kind", ["ranking", "trend", "growth", "paper_list", "comparison", "series", "neighborhood", "community"])
def test_hybrid_renders_multiple_rows_only_for_list_kinds(kind):
    assert is_list_step({"result_kind": kind, "rows": [{}, {}]})
    assert not is_list_step({"result_kind": kind, "rows": [{}]})
    for other in ("path", "profile", "context", "findings", "report"):
        assert not is_list_step({"result_kind": other, "rows": [{}, {}]})


def test_hybrid_abbreviates_row_headers_and_keeps_legacy_text_rows():
    step = {"step": 1, "tool": "search_text", "columns": [column("name", "Name"), metric_column("paper_count")],
            "rows": [{"name": "Blue Institute", "paper_count": 0}]}
    compact = compact_trace(writer_trace([step], {1}))["steps"][0]
    assert compact["rows"] == ["Blue Institute | 0"]
    assert len(compact["columns"]) == 2
    legacy = writer_trace([step], {1}, text_only=True)["steps"][0]
    assert "columns" not in legacy and legacy["rows"] == [{"Name": "Blue Institute", "Papers": "0"}]


def test_hybrid_fills_aggregate_year_gap_only_with_full_trace():
    step = {"step": 1, "tool": "aggregate", "metric": "paper_count", "result_kind": "series",
            "title": "Publications", "args": {"by": "year", "filters": {"year_max": 2023}},
            "rows": [{"year": 2021, "paper_count": 6}, {"year": 2023, "paper_count": 8}]}
    line, = render_step_items(step, "en")
    assert "2021: 6 papers, 2022: 0 papers, 2023: 8 papers" in line
    line, note = render_step_items({**step, "row_count": 3}, "en")
    assert "2022" not in line and "Only years with reported values" in note


def test_hybrid_prose_checks_values_shared_claims_and_raw_labels():
    step = {"step": 1, "rows": [{"name": "Alpha Institute", "paper_count": 2},
                                {"name": "Beta Institute", "paper_count": 3}]}
    assert check_hybrid_prose("Alpha Institute published 2 papers. Beta Institute published 3 papers.", [step], "") == []
    assert check_hybrid_prose("Alpha Institute published 66 papers.", [step], "")
    assert check_hybrid_prose("Alpha Institute and Beta Institute each published 2 papers.", [step], "")
    assert check_hybrid_prose("- Name: Alpha Institute", [step], "")
    cited = {"step": 2, "rows": [{"name": "Alpha Institute", "paper_count": 10, "citations": 1}]}
    assert check_hybrid_prose("Alpha Institute received 1 citation [step 2].", [step, cited], "") == []
    assert check_hybrid_prose("Alpha Institute received 10 citations [step 2].", [step, cited], "")


def test_fallback_mentions_could_not_write_summary_only_when_no_rows():
    empty_step = {
        "step": 1,
        "tool": "aggregate",
        "result_kind": "ranking",
        "status": "empty",
        "empty": True,
        "note": "No matching papers.",
        "rows": [],
    }
    text = render_results([empty_step], {1}, "en")
    assert "could not write a summary" in text.lower()


def test_absence_is_bound_to_the_executed_zero_scope_and_step():
    zero = {"step": 1, "tool": "papers", "status": "empty", "population_papers": 0, "rows": [],
            "args": {"filters": {"dataset_all": ["dataset:a", "dataset:b"]}},
            "note": "No papers match all of Dataset A, Dataset B."}
    any_match = {
        **zero, "step": 2, "status": "ok", "population_papers": 4,
        "args": {"filters": {"dataset_id": ["dataset:a", "dataset:b"]}},
        "note": "4 papers match dataset any of 2 datasets.", "rows": [{"name": "One paper"}],
    }
    claim = "No papers match all of Dataset A, Dataset B [step 1]."
    assert check_absence_claims(claim, [zero, any_match]) == []
    assert check_absence_claims(claim, [any_match])
    assert check_absence_claims(claim.replace("Dataset B", "Dataset C"), [zero])
    assert check_absence_claims("None of the papers use both [step 2].", [any_match])
    assert check_absence_claims("The search cannot establish whether any papers use both.", [any_match]) == []
    assert check_paper_scope("The results list papers using both datasets.", [any_match])
    assert check_paper_scope("The search cannot establish whether any papers use both.", [any_match]) == []
    assert check_paper_scope("The results list papers using both datasets.", [zero]) == []


def test_hybrid_expands_ties_up_to_cap_then_counts_remaining_rows():
    step = {"step": 1, "metric": "paper_count", "columns": [metric_column("paper_count")],
            "rows": [{"name": f"Org {i}", "paper_count": 10 - min(i, 4)} for i in range(13)]}
    lines = render_step_items(step, "en")
    assert len(lines) == 11
    assert lines[9] == "- Org 9 — 6 papers [step 1]"
    assert lines[10] == "And 3 more returned entries tied at 6 papers [step 1]."
    assert len(render_step_items({**step, "rows": step["rows"][:7]}, "en")) == 7


def test_hybrid_appends_scope_and_deduplicates_tool_caveats():
    caveat = "Counts are lower bounds."
    scope = "Citation counts include only citing papers in the AAAI and IJCAI collection (2021–2025)."
    first = {"step": 1, "tool": "aggregate", "metric": "citations", "caveats": [caveat],
             "columns": [column("name", "Organization"), metric_column("citations")],
             "rows": [{"name": "West Institute", "citations": 4}]}
    reply = f"West Institute received 4 citations [step 1]. {scope} {caveat}"
    llm = SimpleNamespace(complete=lambda **kwargs: SimpleNamespace(content=reply))
    written = write_answer("How many citations?", [first, {**first, "step": 2}], llm, final_numbers={1, 2})
    assert written["source"] == "model"
    assert written["answer"].count(scope) == written["answer"].count(caveat) == 1


def test_growth_column_meanings_distinguish_subject_counts_from_denominators():
    assert "matching subject papers out of all" in column("post_papers", "After")["meaning"]
    assert "without the subject filter" in column("post_total_papers", "After")["meaning"]
    assert "divided by all" in column("post_share", "After")["meaning"]
    assert "through the split year" in column("pre_share", "Before")["meaning"]
    assert "percentage points" in metric_column("share_delta")["meaning"]


def test_compact_trace_does_not_present_numbers_from_column_definitions_as_values():
    step = {"step": 1, "tool": "trend", "metric": "total_papers",
            "columns": [column("class", "Trend"), metric_column("total_papers")],
            "rows": [{"class": "rising", "total_papers": 23}]}
    compact = compact_trace(writer_trace([step], {1}))["steps"][0]
    assert compact["columns"] == ["Trend", "total matching papers over the period"]
    assert compact["rows"] == ["rising | 23"]
