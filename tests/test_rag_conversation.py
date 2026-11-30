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
