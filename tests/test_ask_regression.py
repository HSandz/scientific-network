from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "apps/research-explorer/scripts"
CLEAR_LAYOUT = {"sameColumn": 0, "edgeThroughNode": 0, "overlappingNodes": 0}


@pytest.fixture
def checks(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import ask_regression_score
    return ask_regression_score


def test_a_lookup_cannot_satisfy_an_answer_expectation(checks):
    case = {"id": "fixture", "expect": {
        "outcome_in": ["answered"], "row_kind": "Organization", "entities": ["organization:example"],
    }}
    recording = {
        "run": 1,
        "final": {"outcome": "answered", "steps": [
            {"step": 1, "tool": "find", "rows": [{"type": "Organization", "id": "organization:example"}]},
            {"step": 2, "tool": "aggregate", "args": {"by": "researcher"}, "rows": [{"type": "Researcher"}]},
        ]},
        "render": {"answerSteps": [2], "edgeCount": 0, "intraColumn": 0, "visual": [CLEAR_LAYOUT, CLEAR_LAYOUT]},
    }
    result = checks.score(case, recording)
    assert not result["structural_pass"]
    assert not result["assertions"]["row_kind"]
    assert not result["assertions"]["entities"]


def test_replay_checks_what_the_selected_answer_actually_measured(checks):
    case = {"id": "fixture", "expect": {
        "outcome_in": ["answered"], "row_kind": "Organization",
        "measure": "paper_count", "filters": {"venue": ["AAAI"]},
    }}
    step = {
        "step": 2, "tool": "aggregate", "args": {"by": "organization", "filters": {"venue": "AAAI"}},
        "rows": [{"type": "Organization", "paper_count": 5}], "metric": "paper_count",
        "chart": {"value": "share"},
    }
    recording = {
        "run": 1,
        "final": {"outcome": "answered", "answer_steps": [2], "steps": [step]},
        "render": {"answerSteps": [2], "chartSteps": [2], "tableSteps": [1, 2],
                   "edgeCount": 4, "intraColumn": 2,
                   "visual": [dict(CLEAR_LAYOUT, sameColumn=1), CLEAR_LAYOUT]},
    }
    result = checks.score(case, recording)
    assert result["structural_pass"]
    assert not result["render_pass"]
    assert result["chart_measure_mismatch"]
    assert result["non_answer_view"]
    graph_edges = checks.aggregate([result])["graph_edges"]
    assert graph_edges["same_column_rate"] == 0.25
    assert graph_edges["legacy_under_1px_rate"] == 0.5


def test_full_collection_period_is_equivalent_to_omitting_bounds(checks):
    first, last = checks.CORPUS_YEARS
    full = {"year_min": first, "year_max": last}
    assert checks.has_filters({"args": {"filters": {"venue": "AAAI"}}}, {**full, "venue": ["AAAI"]})
    assert checks.has_filters({"args": {"period": [first, last]}}, full)
    assert not checks.has_filters({"args": {"filters": {"year_min": first + 1}}}, full)


@pytest.mark.parametrize("variant", ["full", "partial", "share", "several", "not_selected", "limited_kind", "corpus_total"])
def test_year_rows_can_be_a_selected_single_subject_count_series(checks, variant):
    first, last = checks.CORPUS_YEARS
    subject = "method:fixture"
    series = {str(year): 2 for year in range(first, last + 1)}
    if variant == "partial":
        series.pop(str(last))
    rows = [{"id": subject, "type": "Method", "papers_by_year": series}]
    if variant == "several":
        rows.append({**rows[0], "id": "method:another"})
    chart = {"points": "papers_by_year", "measure": "share" if variant == "share" else "paper_count"}
    step = {"step": 1, "tool": "trend", "result_kind": "trend", "metric": "total_papers",
            "args": {"subject_or_kind": "Method" if variant == "limited_kind" else subject},
            "rows": rows, "view": {"chart": chart}}
    case = {"id": "fixture", "expect": {"outcome_in": ["answered"], "row_kind": "Year", "dims": ["year"],
                                        "measure": "paper_count", "entities": [subject]}}
    if variant == "corpus_total":
        del case["expect"]["entities"]
    final = {"outcome": "answered", "steps": [step], "answer_steps": [] if variant == "not_selected" else [1]}
    render = {"edgeCount": 0, "intraColumn": 0, "visual": [CLEAR_LAYOUT, CLEAR_LAYOUT]}
    outcome = checks.score(case, {"run": 1, "final": final, "render": render})
    assert outcome["structural_pass"] == (variant == "full")


def test_legacy_edge_count_cannot_fail_the_visual_check(checks):
    case = {"id": "fixture", "expect": {"outcome_in": ["answered"]}}
    render = {"edgeCount": 1, "intraColumn": 1, "visual": [CLEAR_LAYOUT, CLEAR_LAYOUT]}
    record = {"run": 1, "final": {"outcome": "answered"}, "render": render}
    assert checks.score(case, record)["render_pass"]
    render["visual"][1] = dict(CLEAR_LAYOUT, edgeThroughNode=1)
    assert not checks.score(case, record)["render_pass"]


def test_scorability_reports_only_unsupported_and_planned_keys(checks, monkeypatch):
    monkeypatch.setitem(checks.PENDING_VOCABULARY, "dims", {"planned"})
    cases = [{"expect": {"row_kind": ["Method", "sector", "missing"], "dims": ["year", "sector", "planned"],
                         "result_kind": "profile", "filters": {
                             "is_core": True, "year_min": 2022, "sector": ["academic"],
                             "dataset_all": ["dataset:example"],
                         }}}]
    assert checks.scorability(cases) == {
        "cases": 1,
        "unsupported": {"filters.is_core": 1, "row_kind.missing": 1},
        "pending": {"dims.planned": 1},
    }


def test_unanswered_questions_stay_in_the_stability_denominator(checks):
    case = {"id": "fixture", "expect": {"outcome_in": ["answered"]}}
    render = {"edgeCount": 0, "intraColumn": 0, "visual": [CLEAR_LAYOUT, CLEAR_LAYOUT]}
    first = checks.score(case, {"run": 1, "final": {"outcome": "answered"}, "render": render})
    second = checks.score(case, {"run": 2, "final": {"error": "connection closed"}, "render": render})
    summary = checks.aggregate([first, second])
    assert summary["same_plan"] == {"stable": 0, "questions": 1, "rate": 0.0}
    assert summary["structural_pass"] == 1


def test_sse_replay_keeps_event_order_and_decodes_multi_line_data(checks, monkeypatch):
    from io import BytesIO
    import json
    import ask_regression

    def fake_response(request, timeout):
        assert json.loads(request.data) == {"question": "Example", "stream": True}
        assert timeout > 0
        return BytesIO(
            b": comment\r\nevent: token\r\ndata: {\"text\": \"Example\"}\r\n\r\n"
            b"event: final\ndata: {\"outcome\":\ndata: \"answered\"}"
        )

    monkeypatch.setattr(ask_regression, "urlopen", fake_response)
    assert list(ask_regression.sse_events("http://127.0.0.1:8010/api/ask", {"question": "Example"})) == [
        {"type": "token", "data": {"text": "Example"}},
        {"type": "final", "data": {"outcome": "answered"}},
    ]
