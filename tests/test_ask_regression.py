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


def test_year_dimensions_require_the_selected_period_for_each_entity(checks):
    def years(entity, first, last):
        return [{"id": entity, "year": year, "type": "Organization"} for year in range(first, last + 1)]

    case = {"expect": {"dims": ["year"], "entities_per_series": ["organization:a", "organization:b"]}}
    first = {"step": 1, "tool": "series", "rows": years("organization:a", 2021, 2025) + years("organization:b", 2022, 2025)}
    full = {**first, "step": 2, "rows": first["rows"] + years("organization:b", 2021, 2021)}
    final = {"steps": [first, full], "answer_steps": [1]}
    assert not checks.expected_steps(case, final, {})[0]["dims"]
    assert checks.expected_steps(case, {**final, "answer_steps": [2]}, {})[0]["dims"]
    case["expect"]["filters"] = {"year_min": 2022, "year_max": 2025}
    assert checks.expected_steps(case, final, {})[0]["dims"]


def test_hops_require_consumption_of_the_upstream_result(checks):
    source = {"step": 1, "tool": "neighbors", "args": {"node_id": ["organization:anchor"], "limit": 2},
              "rows": [{"id": "organization:one"}, {"id": "organization:two"}], "row_count": 2, "total_count": 2}
    step = {"step": 2, "tool": "aggregate", "depends_on": [1]}
    case = {"expect": {"min_hops": 2}}
    for args, expected in (
        ({"entity_ids": ["organization:anchor"]}, False),
        ({"entity_ids": ["$step1.ids[0]"]}, False),
        ({"entity_ids": ["$step1.ids"]}, True),
        ({"entity_ids": ["organization:one", "organization:two"]}, True),
        ({"filters": {"organization_id": ["organization:one", "organization:two"]}}, True),
    ):
        final = {"steps": [source, {**step, "args": args}], "answer_steps": [2]}
        assert checks.expected_steps(case, final, {})[0]["hops"] == expected
    copied_rows = {**step, "args": {"entity_ids": ["organization:one", "organization:two"]}}
    assert not checks.consumes_entity_set(copied_rows, {**source, "row_count": 3})
    assert not checks.consumes_entity_set(copied_rows, {**source, "total_count": 8})
    assert checks.consumes_entity_set(copied_rows, {**source, "total_count": 8, "tool": "aggregate"})
    assert checks.consumes_entity_set({**copied_rows, "input_sets": [{"step": 1, "count": 8}]},
                                      {**source, "total_count": 8})


def test_dev_population_total_can_come_from_a_list_without_treating_filtered_totals_as_global(checks):
    case = {"expect": {"collection_total": True, "measure": "paper_count", "row_kind": "Total"}}
    step = {"step": 1, "tool": "papers", "result_kind": "paper_list", "metric": "in_citations",
            "population_papers": 80, "args": {"limit": 1}, "rows": [{"id": "paper:one"}]}
    final = {"steps": [step], "answer_steps": [1]}
    assert all(checks.expected_steps(case, final, {})[0].values())
    step["args"]["filters"] = {"venue": ["AAAI"]}
    assert not any(checks.expected_steps(case, final, {})[0].values())


def test_other_papers_follow_up_requires_verified_prior_authors(checks):
    previous = {"answer_steps": [1], "steps": [{"step": 1, "tool": "neighbors", "args": {
        "predicates": ["AUTHORED"], "node_id": ["paper:first"]},
        "rows": [{"id": "researcher:a"}, {"id": "researcher:b"}]}]}
    papers = {"tool": "papers", "rows": [{"id": "paper:second"}], "args": {"filters": {
        "researcher_id": ["researcher:a", "researcher:b"]}}}
    assert checks.other_papers_by_prior_authors(papers, previous)
    assert not checks.other_papers_by_prior_authors({**papers, "args": {"filters": {"method_id": ["method:a"]}}}, previous)
    assert not checks.other_papers_by_prior_authors({**papers, "rows": [{"id": "paper:first"}]}, previous)
    assert not checks.other_papers_by_prior_authors(papers, {**previous, "answer_steps": []})


def test_dev_version_changes_only_approved_expectations(checks):
    from ask_regression import SETS, jsonl

    original = jsonl(SETS / "dev-v1.jsonl")
    revised = jsonl(SETS / "dev-v1.1.jsonl")
    assert len(original) == len(revised) == 67
    assert [{k: v for k, v in case.items() if k != "expect"} for case in original] == [
        {k: v for k, v in case.items() if k != "expect"} for case in revised]
    assert {a["id"] for a, b in zip(original, revised) if a != b} == {"count-1", "entity-2", "sector-1", "conv-C-3"}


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


def test_regression_provider_is_local_by_default(checks):
    from ask_regression import MODEL, parse_args

    assert parse_args(["--in-process", "--suite", "dev", "--slots", "1"])[1].provider == "local"
    approved = ["--provider", "openrouter", "--remote-model", MODEL]
    _, remote = parse_args(["--in-process", "--suite", "dev", "--runs", "1", *approved])
    assert remote.remote_model == MODEL
    for invalid in (
        ["--in-process", "--suite", "holdout", *approved],
        ["--in-process", "--suite", "holdout", "--dev-prefix", "1"],
        ["--in-process", "--suite", "dev", "--suite-version", "1", *approved],
        ["--in-process", "--suite", "dev", "--runs", "2", *approved],
        ["--api", "http://localhost:8000", "--suite", "dev", *approved],
        ["--api", "https://openrouter.ai", "--suite", "dev"],
        ["--in-process", "--suite", "dev", "--resume"],
    ):
        with pytest.raises(SystemExit) as error:
            parse_args(invalid)
        assert error.value.code == 2


def test_openrouter_records_repair_and_redacts_provider_echoes(checks, monkeypatch):
    from io import StringIO
    import json

    import httpx
    from ask_regression_openrouter import BASE_URL, KEY_ENV, MODEL, OpenRouterRecorder, RecordingStopped
    from scientific_network.rag.llm import LLMConfig

    key = "unit-test-provider-secret"
    monkeypatch.setenv(KEY_ENV, key)
    calls = []

    def reply(request):
        assert request.headers["Authorization"] == f"Bearer {key}"
        assert request.url.host == "openrouter.ai"
        body = json.loads(request.content)
        calls.append(body)
        assert body["provider"] == {"order": ["primeintellect/flex"], "allow_fallbacks": False}
        assert body["service_tier"] == "flex"
        if len(calls) == 3:
            return httpx.Response(503, json={"error": {"message": key}})
        raw = f"invalid JSON with {key}" if len(calls) == 1 else json.dumps({"answer": key})
        return httpx.Response(200, json={
            "provider": "PrimeIntellect", "model": MODEL,
            "usage": {"cost": 0.125, "prompt_tokens": 13, "completion_tokens": 2},
            "choices": [{"message": {"content": raw}, "finish_reason": "stop"}],
        })

    ledger = StringIO()
    args = {"prompt_version": "test", "system": "System", "user": "Question", "schema": {"type": "object"}}
    with OpenRouterRecorder(LLMConfig(BASE_URL, MODEL, api_key_env=KEY_ENV), key=key, ledger=ledger,
                            transport=httpx.MockTransport(reply)) as client:
        result = client.complete(**args)
        assert result.parsed == {"answer": "[REDACTED]"}
        assert result.attempts == 2
        assert str(client.cost) == "0.250"
        assert client.tokens == 30
        assert all(call["response_format"]["json_schema"]["strict"] for call in calls)
        assert key not in json.dumps(calls)
        assert "[REDACTED]" in calls[1]["messages"][2]["content"]
        with pytest.raises(RecordingStopped, match="HTTP 503") as failure:
            client.complete(**args)
        assert failure.value.resumable
        assert key not in str(failure.value)
        assert key not in client.safe_json({"error": key})
        responses = [row for row in client.receipts if row["event"] == "response"]
        assert [r["parse_failure"] for r in responses] == [True, False, None]
        assert [r["local_schema_valid"] for r in responses] == [False, True, None]
        assert [r["repair_retry"] for r in responses] == [False, True, False]
    assert key not in ledger.getvalue()


def test_openrouter_stops_after_billed_cap_without_another_request(checks, monkeypatch):
    from io import StringIO

    import httpx
    from ask_regression_openrouter import BASE_URL, KEY_ENV, MODEL, OpenRouterRecorder, RecordingStopped
    from scientific_network.rag.llm import LLMConfig

    key = "test-only-key"
    monkeypatch.setenv(KEY_ENV, key)
    requests = []

    def paid(request):
        requests.append(request)
        return httpx.Response(200, json={"usage": {"cost": 0.02}})

    with OpenRouterRecorder(LLMConfig(BASE_URL, MODEL, api_key_env=KEY_ENV), key=key, ledger=StringIO(),
                            previous=[{"cost_usd": "4.99"}], transport=httpx.MockTransport(paid)) as client:
        for _ in range(2):
            with pytest.raises(RecordingStopped, match="exceeded the US\\$5 cap") as failure:
                client.complete(prompt_version="test", system="System", user="Question")
            assert not failure.value.resumable
        assert len(requests) == 1
        assert str(client.cost) == "5.01"


def test_openrouter_reserves_the_next_request_before_crossing_token_cap(checks, monkeypatch):
    from io import StringIO

    import httpx
    from ask_regression_openrouter import BASE_URL, KEY_ENV, MODEL, TOKEN_CAP, OpenRouterRecorder, RecordingStopped
    from scientific_network.rag.llm import LLMConfig

    key = "test-only-key"
    monkeypatch.setenv(KEY_ENV, key)
    previous = [{"event": "response", "attempt": 1, "prompt_tokens": TOKEN_CAP - 5, "completion_tokens": 1}]
    with OpenRouterRecorder(
        LLMConfig(BASE_URL, MODEL, api_key_env=KEY_ENV), key=key, ledger=StringIO(), previous=previous,
        transport=httpx.MockTransport(lambda request: pytest.fail("a capped request reached the provider")),
    ) as client:
        with pytest.raises(RecordingStopped, match="350,000-token cap"):
            client.complete(prompt_version="test", system="System", user="Question")
        assert len(client.receipts) == 1


def test_openrouter_stops_on_a_mismatched_provider(checks, monkeypatch):
    from io import StringIO

    import httpx
    from ask_regression_openrouter import BASE_URL, KEY_ENV, MODEL, OpenRouterRecorder, RecordingStopped
    from scientific_network.rag.llm import LLMConfig

    key = "test-only-key"
    monkeypatch.setenv(KEY_ENV, key)
    response = {"provider": "Other", "model": MODEL, "service_tier": "flex",
                "usage": {"cost": 0.001, "prompt_tokens": 20, "completion_tokens": 4}}
    with OpenRouterRecorder(
        LLMConfig(BASE_URL, MODEL, api_key_env=KEY_ENV), key=key, ledger=StringIO(),
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=response)),
    ) as client:
        with pytest.raises(RecordingStopped, match="outside the approved route"):
            client.complete(prompt_version="test", system="System", user="Question")
        assert client.tokens == 24
