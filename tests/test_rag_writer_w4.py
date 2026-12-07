"""Unit tests for W4 Step G1: column meanings, honest counts, fallback, count-2."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from scientific_network.rag.answer import (
    check_results_used,
    check_table_size_claims,
    lead_v2_schema,
    render_lead_v2,
    render_results,
    render_step_items,
    truncation_footer,
    verify_answer,
    write_answer,
    writer_trace,
    writer_trace_v2,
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
        def __init__(self, reply: dict) -> None:
            self.reply = reply
            self.tokens = 100

        def complete(self, **kwargs):
            self.tokens += 180
            return SimpleNamespace(content="", parsed=self.reply, cache_hit=False, prompt_tokens=140, completion_tokens=40)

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
    llm = StubLLM({"lead": "{org} leads with {n} papers.", "refs": {"org": [1, 0, "name"], "n": [1, 0, "paper_count"]}, "notes": []})
    res = write_answer("Top orgs?", [step], llm, final_numbers={1})
    assert res["source"] == "model"
    assert res["prompt_version"] == "ask-answer-v2"
    assert res["writer_tokens"] == 180
    assert "- Org 0: 20 papers [step 1]" in res["answer"]
    assert "- Org 4: 16 papers [step 1]" in res["answer"]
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
        if kind not in ("context", "findings", "report"):
            assert "\n- " in text
        if extra.get("total_count", 1) > 1:
            assert "1 of" in text or "1 trên" in text
        else:
            assert "1 of" not in text and "1 trên" not in text


def test_g2_render_series_with_missing_year_and_several_series():
    cols = [column("name", "Year"), metric_column("paper_count")]
    single = {
        "step": 1,
        "tool": "aggregate",
        "result_kind": "series",
        "metric": "paper_count",
        "status": "ok",
        "columns": cols,
        "rows": [
            {"id": "2023", "name": "2023", "type": "Year", "year": 2023, "paper_count": 9},
            {"id": "2025", "name": "2025", "type": "Year", "year": 2025, "paper_count": 92},
        ],
        "row_count": 2,
        "total_count": 2,
    }
    single_lines = render_step_items([single], {1}, "en")
    assert single_lines == [
        "- 2023: 9 papers [step 1]",
        "- 2024: missing [step 1]",
        "- 2025: 92 papers [step 1]",
    ]

    s1 = {
        "step": 1,
        "tool": "aggregate",
        "result_kind": "series",
        "metric": "paper_count",
        "title": "Papers by year: method Transformer, years 2021 to 2025",
        "status": "ok",
        "columns": cols,
        "rows": [
            {"id": str(y), "name": str(y), "type": "Year", "year": y, "paper_count": 20 + idx}
            for idx, y in enumerate((2021, 2022, 2023, 2024, 2025))
        ],
        "row_count": 5,
        "total_count": 5,
    }
    s2 = {
        "step": 2,
        "tool": "aggregate",
        "result_kind": "series",
        "metric": "paper_count",
        "title": "Papers by year: method diffusion models, years 2021 to 2025",
        "status": "ok",
        "columns": cols,
        "rows": [
            {"id": "2023", "name": "2023", "type": "Year", "year": 2023, "paper_count": 9},
            {"id": "2024", "name": "2024", "type": "Year", "year": 2024, "paper_count": 48},
            {"id": "2025", "name": "2025", "type": "Year", "year": 2025, "paper_count": 92},
        ],
        "row_count": 3,
        "total_count": 3,
    }
    multi_lines = render_step_items([s1, s2], {1, 2}, "en")
    assert multi_lines == [
        "- method Transformer: 2021: 20 papers, 2022: 21 papers, 2023: 22 papers, 2024: 23 papers, 2025: 24 papers [step 1]",
        "- method diffusion models: 2021: missing, 2022: missing, 2023: 9 papers, 2024: 48 papers, 2025: 92 papers [step 2]",
    ]


def test_g2_render_comparison_trend_with_null_cagr_and_ranking_truncation():
    cmp1 = {
        "step": 1,
        "tool": "aggregate",
        "result_kind": "comparison",
        "metric": "citations",
        "status": "ok",
        "columns": [column("name", "Organization"), metric_column("citations"), metric_column("paper_count")],
        "rows": [
            {"id": "o1", "name": "Tsinghua University", "citations": 1, "paper_count": 10},
            {"id": "o2", "name": "Peking University", "citations": 1, "paper_count": 6},
        ],
        "row_count": 2,
        "total_count": 2,
    }
    assert render_step_items([cmp1], {1}, "en") == [
        "- Tsinghua University: 1 citation inside the corpus, 10 papers [step 1]",
        "- Peking University: 1 citation inside the corpus, 6 papers [step 1]",
    ]

    trend = {
        "step": 2,
        "tool": "trend",
        "result_kind": "trend",
        "metric": "total_papers",
        "status": "ok",
        "columns": [
            column("name", "Subject"),
            metric_column("total_papers"),
            metric_column("first_share"),
            metric_column("last_share"),
            metric_column("share_change"),
            metric_column("count_change"),
            metric_column("cagr_of_share"),
        ],
        "rows": [
            {
                "id": "m1",
                "name": "diffusion models",
                "total_papers": 149,
                "first_share": 0.0,
                "last_share": 0.022761,
                "share_change": 0.022761,
                "count_change": 92,
                "cagr_of_share": None,
                "class": "emerging",
            }
        ],
        "row_count": 1,
        "total_count": 1,
    }
    assert render_step_items([trend], {2}, "en") == [
        "- diffusion models: 149 papers, share 0.0% to 2.3%, +2.3 points of share, +92 paper change, emerging [step 2]"
    ]

    ranking = {
        "step": 1,
        "tool": "aggregate",
        "result_kind": "ranking",
        "metric": "paper_count",
        "status": "ok",
        "columns": [column("name", "Organization"), metric_column("paper_count")],
        "rows": [{"id": f"o{i}", "type": "Organization", "name": f"Org {i}", "paper_count": 100 - i} for i in range(1, 8)],
        "row_count": 7,
        "total_count": 200,
    }
    items = render_step_items([ranking], {1}, "en")
    assert len(items) == 5
    assert items[0] == "- Org 1: 99 papers [step 1]"
    assert truncation_footer([ranking], {1}, "en") == ["7 of 200 organizations shown [step 1]."]


def test_g2_lead_checks_and_text_turn_routing():
    step = {
        "step": 1,
        "tool": "aggregate",
        "result_kind": "ranking",
        "metric": "paper_count",
        "status": "ok",
        "columns": [column("name", "Organization"), metric_column("paper_count")],
        "rows": [
            {"id": "o1", "type": "Organization", "name": "Tsinghua University", "paper_count": 90},
            {"id": "o2", "type": "Organization", "name": "Peking University", "paper_count": 80},
            {"id": "o3", "type": "Organization", "name": "Zhejiang University", "paper_count": 70},
        ],
        "row_count": 3,
        "total_count": 50,
        "population_papers": 1578,
    }
    trace = writer_trace_v2([step], {1})
    schema = lead_v2_schema(trace)
    assert set(schema["required"]) == {"lead", "refs", "notes"}
    assert "items" not in schema["properties"]

    good_clean = {
        "lead": "{org} at AAAI in 2023 published {n} papers across {pop} matching papers.",
        "refs": {"org": [1, 0, "name"], "n": [1, 0, "paper_count"], "pop": [1, None, "population_papers"]},
        "notes": [],
    }
    rendered, errs = render_lead_v2(good_clean, [step], {1}, "Top orgs at AAAI in 2023?", "en")
    assert errs == []
    assert "Tsinghua University at AAAI in 2023 published 90 papers across 1578 matching papers [step 1]." in rendered
    assert "3 of 50 organizations shown [step 1]." in rendered

    bad_num, num_errs = render_lead_v2(
        {"lead": "{org} leads with 99 papers.", "refs": {"org": [1, 0, "name"]}, "notes": []},
        [step], {1}, "Top orgs?", "en",
    )
    assert any("literal number 99" in e for e in num_errs)

    bad_name, name_errs = render_lead_v2(
        {"lead": "Top group Stanford University leads with {n} papers.", "refs": {"n": [1, 0, "paper_count"]}, "notes": []},
        [step], {1}, "Top orgs?", "en",
    )
    assert any("Stanford University" in e for e in name_errs)

    bad_size, size_errs = render_lead_v2(
        {"lead": "{org} leads with {n} papers; only 3 of 50 shown.", "refs": {"org": [1, 0, "name"], "n": [1, 0, "paper_count"]}, "notes": []},
        [step], {1}, "Top orgs?", "en",
    )
    assert any("3 of 50" in e for e in size_errs)

    bad_ref, ref_errs = render_lead_v2(
        {"lead": "{org} leads.", "refs": {"org": [1, 9, "name"]}, "notes": []},
        [step], {1}, "Top orgs?", "en",
    )
    assert ref_errs

    class TextStubLLM:
        def __init__(self) -> None:
            self.tokens = 0
            self.calls: list[dict] = []

        def complete(self, **kwargs):
            self.calls.append(kwargs)
            self.tokens += 50
            return SimpleNamespace(content="G2LDetect studies hallucinations in language models [step 1].", cache_hit=False, prompt_tokens=30, completion_tokens=20)

    text_step = {
        "step": 1,
        "tool": "search_text",
        "result_kind": "context",
        "status": "ok",
        "columns": [column("name", "Match"), column("excerpt", "Excerpt")],
        "rows": [{"id": "paper:aaai:2025:31985", "type": "Paper", "name": "G2LDetect", "excerpt": "Hallucinations"}],
        "row_count": 1,
        "total_count": 1,
    }
    t_llm = TextStubLLM()
    t_res = write_answer("What do papers say about hallucinations?", [text_step], t_llm, final_numbers={1})
    assert t_res["source"] == "model"
    assert t_res["prompt_version"] == "ask-answer-v1.1"
    assert t_llm.calls[0].get("schema") is None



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
