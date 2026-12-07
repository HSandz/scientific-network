"""Unit tests for W4 writer: column meanings, reference-filled ask-answer-v2, and fallback."""
from __future__ import annotations

import json
import pytest

from scientific_network.rag.answer import (
    answer_v2_schema,
    check_shown_claims,
    render_referenced_answer,
    render_results,
    unsupported_names,
    write_answer,
    writer_trace,
    writer_trace_v2,
)
from scientific_network.rag.llm import LLMResult
from scientific_network.rag.tools import column, metric_column


def _ranking_step(*, total_count: int = 10, population_papers: int | None = 1578):
    cols = [column("rank", "Rank", "int"), column("name", "Organization"), metric_column("paper_count")]
    return {
        "step": 2,
        "tool": "aggregate",
        "result_kind": "ranking",
        "title": "Papers by organization",
        "columns": cols,
        "rows": [
            {"id": "organization:1", "rank": 1, "name": "Alpha University", "paper_count": 60},
            {"id": "organization:2", "rank": 2, "name": "Beta Institute", "paper_count": 40},
        ],
        "row_count": 2,
        "total_count": total_count,
        "population_papers": population_papers,
    }


def test_columns_carry_meaning_and_trace_uses_actual_table_counts():
    cols = [column("rank", "Rank", "int"), column("name", "Organization"), metric_column("paper_count")]
    assert all(c.get("meaning") for c in cols)
    step1 = {"step": 1, "tool": "find", "result_kind": "entity", "columns": [column("name", "Name")],
             "rows": [{"name": "Alpha"}], "row_count": 1, "total_count": 1}
    step2 = _ranking_step(total_count=635, population_papers=1578)
    trace = writer_trace_v2([step1, step2], {2}, assumptions=["Read 'AAAI 2023' as venue AAAI in 2023."])
    assert [s["step"] for s in trace["steps"]] == [2]
    s2 = trace["steps"][0]
    assert s2["rows_shown"] == 2
    assert s2["rows_total"] == 635
    assert s2["step_fields"]["population_papers"] == "1578"
    assert all("meaning" in c and c["meaning"] for c in s2["columns"])
    assert trace["assumptions"] == ["Read 'AAAI 2023' as venue AAAI in 2023."]


def test_text_trace_table_counts_match_full_rows_not_prompt_cap():
    rows = [{"id": f"paper:aaai:2024:{i}", "type": "Paper", "name": f"Paper {i}", "excerpt": "Text " * 30}
            for i in range(17)]
    step = {
        "step": 1,
        "tool": "search_text",
        "result_kind": "context",
        "columns": [column("name", "Match"), column("type", "Type"), column("excerpt", "Excerpt")],
        "rows": rows,
        "row_count": 17,
        "total_count": None,
    }
    trace = writer_trace([step], {1})
    assert trace["steps"][0]["rows_shown"] == 17
    assert trace["steps"][0]["rows_total"] == 17


def test_referenced_answer_fills_values_attaches_step_refs_and_n_of_m():
    step = _ranking_step(total_count=635, population_papers=1578)
    parsed = {
        "lead": "{org} leads with {n} papers out of {pop} total in 2023.",
        "refs": {"org": [2, 0, "name"], "n": [2, 0, "paper_count"], "pop": [2, None, "population_papers"]},
        "items": [
            {"text": "{a}: {va} papers", "refs": {"a": [2, 0, "name"], "va": [2, 0, "paper_count"]}},
            {"text": "{b}: {vb} papers", "refs": {"b": [2, 1, "name"], "vb": [2, 1, "paper_count"]}},
        ],
        "notes": [],
        "papers": [],
    }
    text, errors = render_referenced_answer(parsed, [step], "Who leads in 2023?")
    assert errors == []
    assert "Alpha University leads with 60 papers out of 1578 total in 2023 [step 2]." in text
    assert "- Alpha University: 60 papers [step 2]" in text
    assert "- Beta Institute: 40 papers [step 2]" in text
    assert "2 of 635 shown [step 2]." in text

    # Placeholder keys with spaces/parens (as 4B sometimes writes) also resolve cleanly.
    spaced = {
        "lead": "{Alpha University (Top)} leads with {n} papers.",
        "refs": {"Alpha University (Top)": [2, 0, "name"], "n": [2, 0, "paper_count"]},
        "items": [],
        "notes": [],
        "papers": [],
    }
    spaced_text, spaced_errs = render_referenced_answer(spaced, [step], "Who leads?")
    assert spaced_errs == []
    assert "Alpha University leads with 60 papers [step 2]." in spaced_text

    # No "N of M shown" when rows_total == rows_shown
    step_exact = _ranking_step(total_count=2, population_papers=1578)
    text_exact, errors_exact = render_referenced_answer(parsed, [step_exact], "Who leads in 2023?")
    assert errors_exact == []
    assert "shown" not in text_exact


def test_referenced_answer_supports_format_value_and_yearly_dot_keys():
    step = {
        "step": 1,
        "tool": "trend",
        "result_kind": "trend",
        "columns": [
            column("name", "Subject"),
            column("papers_by_year", "Papers by year"),
            metric_column("share_change"),
        ],
        "rows": [{
            "id": "method:Q1",
            "name": "graph neural networks",
            "papers_by_year": {"2021": 61, "2025": 76},
            "share_change": 0.0222,
        }],
        "row_count": 1,
        "total_count": 1,
    }
    trace = writer_trace_v2([step], {1})
    schema = answer_v2_schema([step], trace)
    field_enum = schema["properties"]["refs"]["additionalProperties"]["prefixItems"][2]["enum"]
    assert "papers_by_year.2021" in field_enum
    parsed = {
        "lead": "{s} grew from {y1} in 2021 to {y5} in 2025 ({sc}).",
        "refs": {
            "s": [1, 0, "name"],
            "y1": [1, 0, "papers_by_year.2021"],
            "y5": [1, 0, "papers_by_year.2025"],
            "sc": [1, 0, "share_change"],
        },
        "items": [],
        "notes": [],
        "papers": [],
    }
    text, errors = render_referenced_answer(parsed, [step], "Trend?")
    assert errors == []
    assert "graph neural networks grew from 61 in 2021 to 76 in 2025 (+2.2 points) [step 1]." == text


def test_referenced_answer_rejects_bad_refs_literal_numbers_and_bad_papers():
    step = _ranking_step(total_count=2)
    base = {
        "lead": "{org} leads with {n} papers.",
        "refs": {"org": [2, 0, "name"], "n": [2, 0, "paper_count"]},
        "items": [],
        "notes": [],
        "papers": [],
    }
    # Bad ref
    bad_ref = {**base, "refs": {"org": [2, 99, "name"], "n": [2, 0, "paper_count"]}}
    assert render_referenced_answer(bad_ref, [step], "Who leads?")[1]

    # Literal number not in question or years
    bad_lit = {**base, "lead": "{org} leads with {n} papers and 99 citations."}
    assert render_referenced_answer(bad_lit, [step], "Who leads?")[1]

    # Corpus year and question number are allowed outside placeholders
    ok_year_q = {**base, "lead": "{org} leads top 10 with {n} papers in 2023."}
    assert render_referenced_answer(ok_year_q, [step], "Top 10 in 2023?")[1] == []

    # Paper outside answer-step rows rejected
    bad_paper = {**base, "papers": ["paper:aaai:2024:99999"]}
    assert render_referenced_answer(bad_paper, [step], "Who leads?")[1]


def test_connectors_fix_and_unreferenced_name_check():
    assert unsupported_names(
        "Papers by Tsinghua University in AAAI and Peking University at IJCAI and Stanford University on ImageNet.",
        "Tsinghua University; Peking University; Stanford University; AAAI; IJCAI; ImageNet",
    ) == []
    step = _ranking_step(total_count=2)
    step["rows"][0]["name"] = "Omega Laboratory"
    # Placeholder names are not flagged; unreferenced fake names ARE flagged.
    ok_parsed = {
        "lead": "{org} in AAAI leads with {n} papers.",
        "refs": {"org": [2, 0, "name"], "n": [2, 0, "paper_count"]},
        "items": [],
        "notes": [],
        "papers": [],
    }
    assert render_referenced_answer(ok_parsed, [step], "Who leads in AAAI?")[1] == []
    bad_parsed = {**ok_parsed, "lead": "{org} and Fake Research Institute lead with {n} papers."}
    assert render_referenced_answer(bad_parsed, [step], "Who leads?")[1]


def test_referenced_answer_rejects_cross_row_item_mixing():
    step1 = _ranking_step(total_count=2)
    step2 = {
        "step": 3,
        "tool": "aggregate",
        "result_kind": "ranking",
        "columns": [column("name", "Organization"), metric_column("citations")],
        "rows": [
            {"id": "organization:2", "name": "Beta Institute", "citations": 99},
            {"id": "organization:1", "name": "Alpha University", "citations": 12},
        ],
        "row_count": 2,
        "total_count": 2,
    }
    mixed_same_step = {
        "lead": "{a} leads.",
        "refs": {"a": [2, 0, "name"]},
        "items": [{"text": "{a}: {n}", "refs": {"a": [2, 0, "name"], "n": [2, 1, "paper_count"]}}],
        "notes": [],
        "papers": [],
    }
    assert render_referenced_answer(mixed_same_step, [step1], "Who leads?")[1]

    mixed_cross_step = {
        "lead": "{a} leads.",
        "refs": {"a": [2, 0, "name"]},
        "items": [{"text": "{a}: {c} citations", "refs": {"a": [2, 0, "name"], "c": [3, 0, "citations"]}}],
        "notes": [],
        "papers": [],
    }
    assert render_referenced_answer(mixed_cross_step, [step1, step2], "Who leads?")[1]


def test_referenced_answer_rejects_population_papers_in_row_bullet_and_collapses_units():
    step = _ranking_step(total_count=635, population_papers=1300)
    bad = {
        "lead": "{a} leads with {n} papers.",
        "refs": {"a": [2, 0, "name"], "n": [2, 0, "paper_count"]},
        "items": [{"text": "{a}: {p} papers", "refs": {"a": [2, 0, "name"], "p": [2, None, "population_papers"]}}],
        "notes": [],
        "papers": [],
    }
    assert render_referenced_answer(bad, [step], "Who leads?")[1]
    bad_lead = {
        "lead": "{a} leads with {p} papers.",
        "refs": {"a": [2, 0, "name"], "p": [2, None, "population_papers"]},
        "items": [],
        "notes": [],
        "papers": [],
    }
    assert render_referenced_answer(bad_lead, [step], "Who leads?")[1]

    trend_step = {
        "step": 1,
        "tool": "trend",
        "result_kind": "trend",
        "columns": [column("name", "Subject"), metric_column("share_change")],
        "rows": [{"id": "m1", "name": "LLMs", "share_change": 0.0222}],
        "row_count": 1,
        "total_count": 1,
    }
    duped = {
        "lead": "{s} gained {sc} points.",
        "refs": {"s": [1, 0, "name"], "sc": [1, 0, "share_change"]},
        "items": [],
        "notes": [],
        "papers": [],
    }
    text, errs = render_referenced_answer(duped, [trend_step], "How did LLMs change?")
    assert errs == []
    assert "points points" not in text
    assert "+2.2 points [step 1]." in text


def test_text_search_keeps_prose_mode():
    class _ProseLLM:
        def __init__(self):
            self.calls = []

        def complete(self, **kwargs):
            self.calls.append(kwargs)
            return LLMResult(
                "Contrastive learning addresses feature aggregation [paper:aaai:2024:1] [step 1].",
                None, 10, 10, "stop", False, 1, "in", "out",
            )

    step = {
        "step": 1,
        "tool": "search_text",
        "result_kind": "context",
        "columns": [column("name", "Match"), column("type", "Type"), column("excerpt", "Excerpt")],
        "rows": [{"id": "paper:aaai:2024:1", "type": "Paper", "name": "Study 1", "excerpt": "Feature aggregation."}],
        "row_count": 1,
        "paper_ids": ["paper:aaai:2024:1"],
    }
    llm = _ProseLLM()
    res = write_answer("Why contrastive learning?", [step], llm, final_numbers={1})
    assert res["source"] == "model"
    assert res["prompt_version"] == "ask-answer-v2-text"
    assert llm.calls[0].get("schema") is None


def test_shown_claims_rejects_false_rest_and_invalid_n_of_m():
    trace = {"steps": [{"step": 1, "rows_shown": 2, "rows_total": 2, "rows": [{"a": 1}, {"a": 2}],
                        "caveats": ["Only 13,181 of 13,617 papers have affiliations."]}]}
    assert check_shown_claims("Alpha leads. The table has the rest.", trace)
    assert check_shown_claims("Showing 2 of 2 results.", trace)
    assert check_shown_claims("Only 13,181 of 13,617 papers have affiliations.", trace) == []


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
