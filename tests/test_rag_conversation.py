"""D044/D047: what a conversation carries and what it may cost. No server."""

import json

import httpx
import pytest

from scientific_network.rag import conversation
from scientific_network.rag.llm import InvalidJSONError, LLMClient, LLMConfig


def ask(llm):
    return llm.complete(prompt_version="t", system="s", user="u", schema={"type": "object"})


KNOWN = {f"organization:I{i}": {"name": f"name{i} " + "n" * 200, "type": "Organization"} for i in range(40)}


def turn(i: int) -> dict:
    listed = [{"id": f"organization:I{i * 5 + j}", "name": "forged", "rank": j + 1, "value": 99} for j in range(30)]
    return {"question": f"question {i}\nsecond line " + "q" * 400, "entities": listed,
            "subjects": listed[:20], "filters": {"year_min": 2024},
            "calls": [{"tool": "aggregate", "args": {"limit": n, "note": "x" * 900}} for n in range(9)]}


def test_history_cannot_grow_with_the_conversation():
    text = conversation.history_text([turn(i) for i in range(7)], KNOWN)
    assert "question 6 second line" in text, "a question is one line"
    assert "question 3 " not in text, f"only {conversation.HISTORY_MAX_TURNS} turns"
    assert len(text) < 6000
    assert len(conversation.history_text([turn(i) for i in range(4, 7)], KNOWN)) == len(text)
    assert "forged" not in text, "names come from the graph"
    assert "99" not in text.replace("I99", ""), "values are not carried, so a new answer needs a new query"


def test_a_name_only_turn_is_still_listed():
    text = conversation.history_text([{"question": "How many papers use BERT?", "results": ["BERT"]}], {})
    assert text == "Turn 1 (latest): How many papers use BERT?\n  listed: BERT"


def test_the_token_limit_and_reserve():
    assert conversation.TOKEN_LIMIT == 50_000
    # The largest question measured with the course model (WORK-2026-11-30-001).
    assert 14_500 < conversation.TOKEN_RESERVE < conversation.TOKEN_LIMIT


def test_meter_adds_every_call_including_rejected_json():
    replies = iter(['{"category": "small_talk"}', "not json", "still not json"])

    def handler(_request):
        return httpx.Response(200, json={"choices": [{"message": {"content": next(replies)}}], "usage": {"prompt_tokens": 100, "completion_tokens": 5}})

    client = LLMClient(LLMConfig(base_url="http://model", model="m"), transport=httpx.MockTransport(handler))
    meter = conversation.MeteredLLM(client)
    assert ask(meter).parsed == {"category": "small_talk"}
    assert meter.tokens == 105
    # Both attempts of the failed call count, although the call raises.
    with pytest.raises(InvalidJSONError):
        ask(meter)
    assert meter.tokens == 315
    assert meter.config.model == "m"


def test_answer_steps_preserve_an_explicit_valid_selection():
    steps = [_answer_step(1, {"year": 2021}), _answer_step(2, {"year": 2025})]
    assert conversation.select_answer_steps(steps, [1]) == [steps[0]]
    assert conversation.select_answer_steps(steps, [2, 1, 2]) == steps[::-1]


def _answer_step(number, filters=None, **args):
    return {
        "step": number, "tool": "neighbors", "status": "ok", "rows": [{"id": "organization:other"}],
        "args": {"node_id": "organization:example", "filters": filters or {}, **args},
    }


def test_answer_step_fallback_keeps_refinement_and_other_period():
    steps = [
        _answer_step(1),
        _answer_step(2, {"year": 2021}),
        _answer_step(3, {"year_min": 2021, "year_max": 2021, "venue": "AAAI"}),
        _answer_step(4, {"year": 2025}),
    ]
    assert conversation.select_answer_steps(steps) == steps[2:]
    steps[2]["metric"] = "share"
    assert conversation.select_answer_steps(steps) == steps[1:]


def test_invalid_answer_declaration_reports_numbers_and_falls_back():
    selected = _answer_step(1)
    lookup = {**_answer_step(2), "tool": "find"}
    empty = {**_answer_step(3), "rows": []}
    invalid = []
    assert conversation.select_answer_steps([selected, lookup, empty], [1, 2, 3, 9], invalid=invalid) == [selected]
    assert invalid == [2, 3, 9]


def test_single_ranked_entity_with_context_has_a_count_chart():
    step = {
        "result_kind": "ranking", "metric": "citations",
        "columns": [{"key": "citations", "label": "Citations", "format": "int"}],
    }
    view = conversation.evidence_view(step)
    assert view["primary"] == "chart"
    assert view["chart"] == {
        "type": "bars", "value": "citations", "label": "Citations", "format": "int", "measure": "citations",
    }


def test_a_paper_list_charts_citations_only_when_sorted_by_citations():
    step = {
        "result_kind": "paper_list", "metric": "in_citations", "args": {"sort": "citations"},
        "columns": [{"key": "in_citations", "label": "Citations", "format": "int"}],
    }
    assert conversation.evidence_view(step)["primary"] == "papers"
    assert conversation.evidence_view(step)["chart"]["value"] == "in_citations"
    step["args"]["sort"] = "recent"
    assert conversation.evidence_view(step)["chart"] == {}
