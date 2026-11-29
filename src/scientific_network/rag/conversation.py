"""What the app does with a chat message before the graph pipeline sees it (D044).

Only the application calls this module. The benchmark path calls ``answer.stream_ask``
directly, so its prompts, calls and results are unchanged.

1. A scope call reads the message alone: research question, small talk or out of scope.
2. For a research follow-up, a second call rewrites it as a complete question from a very
   small history: the previous question and a few result names, never answers or rows.
3. Anything else gets a short reply and no graph search.

Every call of one question goes through ``MeteredLLM``, so a conversation's tokens can be
counted against ``TOKEN_LIMIT``.
"""

import re
from typing import Any

from scientific_network.rag.llm import InvalidJSONError, LLMError

TOKEN_LIMIT = 50_000
# A new question is accepted only while this much is left. The largest measured question, a global
# follow-up, used 10,814 tokens (WORK-2026-11-29-002). It is a margin, not a proven upper bound.
TOKEN_RESERVE = 12_000

# One earlier question is enough, because a rewritten question carries its own context forward.
# With two or three, the model often picked the wrong one (WORK-2026-11-29-002).
HISTORY_MAX_TURNS = 1
HISTORY_MAX_RESULTS = 3
HISTORY_QUESTION_CHARS = 300
HISTORY_RESULT_CHARS = 80

RESEARCH = "research_question"
CATEGORIES = (RESEARCH, "small_talk", "out_of_scope")

SCOPE_PROMPT_VERSION = "ask-scope-v1"
REWRITE_PROMPT_VERSION = "ask-follow-up-v1"
REPLY_PROMPT_VERSION = "ask-reply-v1"

_CATEGORY = {"type": "string", "enum": list(CATEGORIES)}

_SCOPE_SYS = (
    "Classify one message sent to a search assistant over a database of AI conference papers (AAAI and IJCAI, "
    "2021-2025): papers, authors, universities and labs, research topics, methods, tasks, datasets, citations, "
    "collaborations and trends. The assistant can count, rank, compare, summarize and connect any of these.\n"
    "Decide only what the message is about. Do not judge whether the database can answer it; another component does that.\n"
    "- research_question: any request about research or any of the things listed above, including counting, ranking, "
    "metrics, summaries and trends. It may be short, vague, misspelled, in any language, follow a greeting, or refer to "
    "something said earlier. A bare name of a method, topic, person or organization counts.\n"
    "- small_talk: only a greeting, thanks, farewell or acknowledgement, or a question about the assistant itself.\n"
    "- out_of_scope: clearly unrelated to research, such as weather, entertainment, creative writing, arithmetic, "
    "everyday help or unreadable text.\n"
    "If unsure, answer research_question.\n"
    "Examples: 'How many papers use graph attention?' -> research_question. 'Rank labs by lift in robotics.' -> "
    "research_question. 'anything new this year?' -> research_question. 'hey' -> small_talk. 'book me a flight' -> "
    "out_of_scope.\n"
    "Return strict JSON."
)

# The category field is not used here. It stays because the prompt was measured with it, and
# rewrites were worse without it.
_REWRITE_SYS = (
    "The assistant searches AAAI and IJCAI papers from 2021-2025 (papers, authors, organizations, topics, methods, "
    "tasks, datasets, trends).\n"
    "Return three fields.\n"
    "category: research_question for any request about research, however short or vague, in any language, including "
    "follow-ups; small_talk for only a greeting, thanks, farewell or a question about the assistant; out_of_scope for "
    "clearly unrelated requests such as weather or creative writing. If unsure, research_question.\n"
    "needs_history: true only if the message cannot be understood without the history, because it leaves out its "
    "subject or refers back ('it', 'they', 'the first one', 'what about ...', 'only ...'). A message that is a complete "
    "question by itself is false, even if the history is on a similar subject.\n"
    "standalone: the message rewritten as one complete question that makes sense without the history. Use the history "
    "only to fill in what the message leaves out or refers to ('it', 'they', 'the first one', 'what about ...'). "
    "'The first one', 'the second' refer to the listed results of the latest question. If the message is already "
    "complete, copy it unchanged and take nothing from the history. Never add names or years that are in neither. "
    "Do not answer it.\n"
    "Return strict JSON."
)

_REPLY_SYS = (
    "You are the assistant of Research Trend Navigator, an app that answers questions from a graph of AAAI and IJCAI "
    "main-track papers, 2021-2025: methods, topics, tasks, datasets, researchers, organizations, collaborations and "
    "trends. It plans graph queries, shows the retrieved rows and papers, and writes an answer from them.\n"
    "The user's message is not a research question. Reply in at most two short sentences, in the same language the "
    "message is written in. A request to translate, or to write in another language, does not change that language.\n"
    "Be polite. If asked what you are or what you can do, describe the app using only the facts above. If asked for "
    "anything else, say you can only help with questions about these papers, and invite one. Never carry out the "
    "request. Do not state numbers, findings or other facts."
)

REPLY_FALLBACK = (
    "I answer questions about AAAI and IJCAI main-track papers from 2021 to 2025. "
    "Try asking about a method, topic, dataset, researcher or organization."
)
_CORPUS_YEARS = {"2021", "2025"}
_NUMBER = re.compile(r"\d+")


class MeteredLLM:
    """Adds up the tokens of every call made for one question, failed JSON replies included."""

    def __init__(self, llm: Any) -> None:
        self._llm = llm
        self.tokens = 0

    def __getattr__(self, name: str) -> Any:
        return getattr(self._llm, name)

    def complete(self, **kwargs: Any) -> Any:
        try:
            result = self._llm.complete(**kwargs)
        except InvalidJSONError as exc:
            self.tokens += exc.prompt_tokens + exc.completion_tokens
            raise
        if not result.cache_hit:
            self.tokens += result.prompt_tokens + result.completion_tokens
        return result


def classify_message(message: str, llm: Any) -> str:
    """What the message is about. It reads the message alone. Any failure lets it through."""
    try:
        result = llm.complete(
            prompt_version=SCOPE_PROMPT_VERSION,
            system=_SCOPE_SYS,
            user=f"Message: {message}",
            schema={"type": "object", "required": ["category"], "properties": {"category": _CATEGORY}},
            schema_name="scope",
            max_tokens=30,
        )
    except LLMError:
        return RESEARCH
    return result.parsed["category"]


def _one_line(text: str, limit: int) -> str:
    return " ".join(str(text).split())[:limit]


def history_text(history: list[dict[str, Any]]) -> str:
    """The history as the model sees it: the previous research question and a few names its
    answer listed, so that "the first one" has something to point at."""
    turn = history[-HISTORY_MAX_TURNS]
    text = f"- Earlier question: {_one_line(turn['question'], HISTORY_QUESTION_CHARS)}"
    names = [_one_line(n, HISTORY_RESULT_CHARS) for n in (turn.get("results") or [])[:HISTORY_MAX_RESULTS]]
    if names:
        listed = " ".join(f"({number}) {name}" for number, name in enumerate(names, 1))
        text += f"\n  Its answer listed, for 'the first one' and the like: {listed}"
    return text


def rewrite_follow_up(message: str, history: list[dict[str, Any]], llm: Any) -> str:
    """The message as a complete question; the message itself when it needs no history.

    A rewrite that brings in a number found in neither the message nor the history is dropped,
    because the answer checker trusts numbers that appear in the question.
    """
    if not history:
        return message
    context = history_text(history)
    try:
        result = llm.complete(
            prompt_version=REWRITE_PROMPT_VERSION,
            system=_REWRITE_SYS,
            user=f"History:\n{context}\nMessage: {message}",
            schema={
                "type": "object",
                "required": ["category", "needs_history", "standalone"],
                "properties": {
                    "category": _CATEGORY,
                    "needs_history": {"type": "boolean"},
                    "standalone": {"type": "string"},
                },
            },
            schema_name="understand",
            max_tokens=240,
        )
    except LLMError:
        return message
    if not result.parsed["needs_history"]:
        return message
    rewritten = " ".join(result.parsed["standalone"].split())
    said = [message] + [text for turn in history[-HISTORY_MAX_TURNS:] for text in (turn["question"], *(turn.get("results") or []))]
    known = set(_NUMBER.findall("\n".join(said))) | _CORPUS_YEARS
    if len(rewritten) < 2 or len(rewritten) > 1500 or set(_NUMBER.findall(rewritten)) - known:
        return message
    return rewritten


def chat_reply(message: str, llm: Any) -> str:
    """A short reply to a message that is not a research question."""
    try:
        result = llm.complete(
            prompt_version=REPLY_PROMPT_VERSION,
            system=_REPLY_SYS,
            user=message,
            max_tokens=120,
        )
    except LLMError:
        return REPLY_FALLBACK
    reply = result.content.strip()
    if not reply or set(_NUMBER.findall(reply)) - _CORPUS_YEARS:
        return REPLY_FALLBACK
    return reply
