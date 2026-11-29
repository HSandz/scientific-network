"""D044: scope check, minimal history, chat replies and token counting. Fake model, no server."""

import json

import httpx
import pytest

from scientific_network.rag import conversation
from scientific_network.rag.llm import InvalidJSONError, LLMClient, LLMConfig, LLMError, LLMResult


class FakeLLM:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls: list[dict] = []

    def complete(self, **kwargs):
        self.calls.append(kwargs)
        value = self.replies.pop(0)
        if isinstance(value, Exception):
            raise value
        raw = json.dumps(value) if isinstance(value, dict) else value
        return LLMResult(raw, value if isinstance(value, dict) else None, 100, 10, "stop", False, 1, "in", "out")


def _rewrite(standalone: str, needs_history: bool = True) -> dict:
    return {"category": "research_question", "needs_history": needs_history, "standalone": standalone}


HISTORY = [{"question": "Which organizations published the most papers on federated learning in 2024?", "results": ["Zhejiang University"]}]


def test_scope_call_reads_the_message_alone_and_lets_failures_through():
    llm = FakeLLM({"category": "small_talk"}, LLMError("request failed"), InvalidJSONError("invalid JSON", "x"))
    assert conversation.classify_message("hello", llm) == "small_talk"
    assert llm.calls[0]["user"] == "Message: hello"
    assert conversation.classify_message("hello", llm) == conversation.RESEARCH
    assert conversation.classify_message("hello", llm) == conversation.RESEARCH


def test_no_history_means_no_rewrite_call():
    llm = FakeLLM()
    assert conversation.rewrite_follow_up("what about 2023?", [], llm) == "what about 2023?"
    assert llm.calls == []


def test_follow_up_is_rewritten_and_a_complete_question_is_left_alone():
    llm = FakeLLM(
        _rewrite("Which organizations published the most papers on federated learning in 2023?"),
        _rewrite("Who is Bo An among those organizations?", needs_history=False),
    )
    assert conversation.rewrite_follow_up("what about 2023?", HISTORY, llm).endswith("federated learning in 2023?")
    assert conversation.rewrite_follow_up("Who is Bo An?", HISTORY, llm) == "Who is Bo An?"


@pytest.mark.parametrize(
    "reply",
    [
        _rewrite("Which organizations published more than 40 papers on federated learning in 2023?"),
        _rewrite("   "),
        _rewrite("x" * 1501),
        LLMError("request failed"),
    ],
)
def test_unusable_rewrite_keeps_the_message(reply):
    assert conversation.rewrite_follow_up("what about 2023?", HISTORY, FakeLLM(reply)) == "what about 2023?"


def test_history_is_the_previous_question_and_a_few_short_names():
    turns = [{"question": f"question {i}\nsecond line " + "q" * 400, "results": [f"name{i}-{j} " + "n" * 200 for j in range(5)]} for i in range(5)]
    text = conversation.history_text(turns)
    first, names = text.splitlines()
    assert "question 4 second line" in first
    assert names.count("name4-") == conversation.HISTORY_MAX_RESULTS and "name4-3" not in names
    assert not any(f"question {i}" in text or f"name{i}-" in text for i in range(4))
    # At the caps, so the history cannot grow with the conversation.
    cap = conversation.HISTORY_QUESTION_CHARS + conversation.HISTORY_MAX_RESULTS * (conversation.HISTORY_RESULT_CHARS + 5) + 100
    assert len(text) < cap
    assert conversation.history_text([{"question": "How many papers use BERT?", "results": []}]) == "- Earlier question: How many papers use BERT?"


@pytest.mark.parametrize("reply", ["There are 13,617 papers here.", "", LLMError("request failed")])
def test_reply_with_numbers_or_no_reply_falls_back(reply):
    assert conversation.chat_reply("hello", FakeLLM(reply)) == conversation.REPLY_FALLBACK


def test_reply_may_name_the_corpus_years():
    text = "Hello! Ask me about AAAI and IJCAI papers from 2021-2025."
    assert conversation.chat_reply("hello", FakeLLM(text)) == text


def test_meter_adds_every_call_including_rejected_json():
    replies = iter(['{"category": "small_talk"}', "not json", "still not json"])

    def handler(_request):
        return httpx.Response(200, json={"choices": [{"message": {"content": next(replies)}}], "usage": {"prompt_tokens": 100, "completion_tokens": 5}})

    client = LLMClient(LLMConfig(base_url="http://model", model="m"), transport=httpx.MockTransport(handler))
    meter = conversation.MeteredLLM(client)
    assert conversation.classify_message("hi", meter) == "small_talk"
    assert meter.tokens == 105
    # Both attempts of the failed call count, although the call raises.
    assert conversation.classify_message("hi", meter) == conversation.RESEARCH
    assert meter.tokens == 315
    assert meter.config.model == "m"


def test_the_reserve_covers_the_largest_measured_question():
    assert conversation.TOKEN_LIMIT == 50_000
    assert 10_814 < conversation.TOKEN_RESERVE


def test_list_numbers_do_not_let_a_new_number_into_a_rewrite():
    history = [{"question": "Which methods grew fastest?", "results": ["Method A", "Method B", "Method C"]}]
    llm = FakeLLM(_rewrite("Which 3 methods grew fastest?"))
    assert conversation.rewrite_follow_up("only a few", history, llm) == "only a few"
