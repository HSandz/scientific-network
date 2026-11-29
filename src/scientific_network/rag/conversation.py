"""What the app does with a chat message before the graph pipeline sees it (D044).

Only the application calls this module. The benchmark path calls ``answer.stream_ask``
directly, so its prompts, calls and results are unchanged.

1. A scope call reads the message alone: research question, small talk or out of scope.
2. For a research follow-up, a second call rewrites it as a complete question from a small
   history: earlier questions with the names, ranks and restrictions of their results, never
   answer text or rows. Entities those results identified keep their graph IDs.
3. Anything else gets a short reply and no graph search.

Every call of one question goes through ``MeteredLLM``, so a conversation's tokens can be
counted against ``TOKEN_LIMIT``.
"""

import re
from typing import Any

from scientific_network.rag.answer_format import answer_steps
from scientific_network.rag.llm import InvalidJSONError, LLMError

TOKEN_LIMIT = 50_000
# A new question is accepted only while this much is left. The largest measured question, a global
# follow-up, used 10,814 tokens (WORK-2026-11-29-002). It is a margin, not a proven upper bound.
TOKEN_RESERVE = 12_000

# The browser keeps up to three successful turns. The model reads only the latest one unless the
# message points back further: given two or three at once, it often picked the wrong one
# (WORK-2026-11-29-002), and a rewritten question already carries its own context forward.
HISTORY_MAX_TURNS = 3
HISTORY_MAX_RESULTS = 10
HISTORY_MAX_SUBJECTS = 6
HISTORY_QUESTION_CHARS = 300
HISTORY_RESULT_CHARS = 80
_OLDER_RESULTS = 5
_ENTITY_KINDS = ("organization", "researcher", "method", "task", "dataset", "topic", "paper")
_BACK_REFERENCE = re.compile(
    r"\b(?:go(?:ing)? back|back to|earlier|previously|before that|the original|(?:first|initial) (?:question|answer|ranking|list)"
    r"|at the (?:start|beginning))\b|quay lại|trước đó|ban đầu|câu (?:hỏi )?đầu",
    re.I,
)
_SHOW_MORE = re.compile(
    r"^\s*(?:please\s+|can you\s+)?(?:(?:show|list|give)(?:\s+me)?\s+)?(?:some\s+)?(?:more|the rest)(?:\s+(?:results|of them))?"
    r"(?:\s+please)?\s*[.!?]*\s*$|^\s*(?:(?:cho\s+)?(?:xem|hiển thị|liệt kê)\s+)thêm(?:\s+nữa)?\s*[.!?]*\s*$",
    re.I,
)
_MAX_SHOWN = 50

RESEARCH = "research_question"
CATEGORIES = (RESEARCH, "small_talk", "out_of_scope")

SCOPE_PROMPT_VERSION = "ask-scope-v1"
REWRITE_PROMPT_VERSION = "ask-follow-up-v2"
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
    "'The first one', 'the second' refer to the numbered results of the latest question. For several of them "
    "('those organizations', 'the first and fourth') write their names. Keep the earlier year, venue and subject "
    "restrictions unless the message replaces or removes them. If the message is already complete, copy it "
    "unchanged and take nothing from the history. Never add names or years that are in neither. "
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


def _turn_names(turn: dict[str, Any], *, following: bool = False) -> list[str]:
    """The names the answer listed, in order; with ``following``, the ones shown after them."""
    names = [str(e.get("name") or "") for e in turn.get("entities") or [] if bool(e.get("next")) == following]
    if not turn.get("entities") and not following:
        names = [str(r) for r in turn.get("results") or []]
    return [_one_line(n, HISTORY_RESULT_CHARS) for n in names if n.strip()]


def _numbered(names: list[str], start: int = 1) -> str:
    return " ".join(f"({number}) {name}" for number, name in enumerate(names, start))


def _restrictions(filters: dict[str, Any]) -> str:
    parts = []
    if filters.get("venue"):
        parts.append(f"venue {str(filters['venue']).removeprefix('venue:').upper()}")
    low, high = filters.get("year_min"), filters.get("year_max")
    if low is not None and high is not None:
        parts.append(f"year {low}" if low == high else f"years {low} to {high}")
    elif low is not None:
        parts.append(f"from {low}")
    elif high is not None:
        parts.append(f"up to {high}")
    return "; ".join(parts)


def history_text(history: list[dict[str, Any]], message: str = "") -> str:
    """The history as the model sees it: the latest research question with what its result was
    about, restricted to and listed, in order. Older turns appear only when the message points
    back to them."""
    turn = history[-1]
    lines = [f"- Earlier question: {_one_line(turn['question'], HISTORY_QUESTION_CHARS)}"]
    subjects = [
        f"{_one_line(e.get('name', ''), HISTORY_RESULT_CHARS)} ({e.get('type')})"
        for e in (turn.get("subjects") or [])[:HISTORY_MAX_SUBJECTS] if e.get("name")
    ]
    if subjects:
        lines.append(f"  It was about: {', '.join(subjects)}")
    restrictions = _restrictions(turn.get("filters") or {})
    if restrictions:
        lines.append(f"  It was restricted to: {restrictions}")
    names = _turn_names(turn)[:HISTORY_MAX_RESULTS]
    if names:
        ranked = f" ranked by {_one_line(turn['metric'], 60)}" if turn.get("metric") else ""
        lines.append(f"  Its answer listed{ranked}, for 'the first one' and the like: {_numbered(names)}")
        following = _turn_names(turn, following=True)[:HISTORY_MAX_RESULTS - len(names)]
        if following:
            lines.append(
                "  The same ranking went on, shown after the answer. These are only for a message that names "
                f"the place: {_numbered(following, len(names) + 1)}"
            )
    if _BACK_REFERENCE.search(message):
        for older in reversed(history[:-1][-(HISTORY_MAX_TURNS - 1):]):
            lines.append(f"- A question before that, for a message that points back: {_one_line(older['question'], HISTORY_QUESTION_CHARS)}")
            listed = _turn_names(older)[:_OLDER_RESULTS]
            if listed:
                lines.append(f"  It listed: {_numbered(listed)}")
    return "\n".join(lines)


def _more_of(turn: dict[str, Any]) -> str:
    """The previous question again, asking for a longer list."""
    shown = len(_turn_names(turn))
    wanted = min(_MAX_SHOWN, max(20, shown * 2))
    question = re.sub(r"^\s*Top \d+:\s*", "", str(turn["question"]))
    previous = re.match(r"^\s*Top (\d+):", str(turn["question"]))
    if previous:
        wanted = min(_MAX_SHOWN, int(previous.group(1)) * 2)
    return f"Top {wanted}: {_one_line(question, HISTORY_QUESTION_CHARS)}"


_PLACES = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth")
_PLACE_NOUNS = {
    "organization": "Organization", "organisation": "Organization", "institution": "Organization",
    "university": "Organization", "lab": "Organization", "researcher": "Researcher", "author": "Researcher",
    "method": "Method", "task": "Task", "dataset": "Dataset", "topic": "Topic", "paper": "Paper", "one": None,
}
# "the second one", "the fourth university", "the second one's". Not "the first paper to use X".
_PLACE_REFERENCE = re.compile(
    rf"\bthe\s+({'|'.join(_PLACES)})\s+({'|'.join(_PLACE_NOUNS)})\b(?!\s+(?:to|that|which|who)\b)", re.I
)


def name_the_places(message: str, history: list[dict[str, Any]]) -> str:
    """The message with "the second one" replaced by the name at that place in the latest answer.

    Counting down a list is not left to the model. A place the latest answer does not have, or one
    that holds another kind of thing than the message says, is left for the model to read.
    """
    if not history:
        return message
    listed = history[-1].get("entities") or []

    def name(match: re.Match[str]) -> str:
        place = _PLACES.index(match.group(1).lower()) + 1
        kind = _PLACE_NOUNS[match.group(2).lower()]
        for position, entity in enumerate(listed, 1):
            if (entity.get("rank") or position) == place and (kind is None or entity.get("type") == kind) and entity.get("name"):
                return _one_line(entity["name"], HISTORY_RESULT_CHARS)
        return match.group(0)

    return _PLACE_REFERENCE.sub(name, message)


def rewrite_follow_up(message: str, history: list[dict[str, Any]], llm: Any) -> str:
    """The message as a complete question; the message itself when it needs no history.

    A rewrite that brings in a number found in neither the message nor the history is dropped,
    because the answer checker trusts numbers that appear in the question.
    """
    if not history:
        return message
    if _SHOW_MORE.match(message):
        return _more_of(history[-1])
    typed, message = message, name_the_places(message, history)
    context = history_text(history, message)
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
            max_tokens=320,
        )
    except LLMError:
        return message
    if not result.parsed["needs_history"]:
        return message
    rewritten = " ".join(result.parsed["standalone"].split())
    # The list numbers in the context are not facts the history states.
    said = [message]
    for turn in history:
        said += [turn["question"], *_turn_names(turn), *_turn_names(turn, following=True), _restrictions(turn.get("filters") or {})]
    known = set(_NUMBER.findall("\n".join(said))) | _CORPUS_YEARS
    if len(rewritten) < 2 or len(rewritten) > 1500 or set(_NUMBER.findall(rewritten)) - known:
        return message
    # Adding an article or a full stop is not a different question to show the person.
    if _same_wording(rewritten, message):
        return message
    return rewritten


def _same_wording(a: str, b: str) -> bool:
    def words(text: str) -> list[str]:
        return [w for w in re.findall(r"\w+", text.casefold()) if w not in ("the", "a", "an")]

    return words(a) == words(b)


def _row_entities(row: dict[str, Any]) -> list[tuple[str, str]]:
    """(ID, name) of the entities a result row names."""
    if "relation" in row and "source_name" in row:  # one hop of a path
        return [(str(row.get("source")), str(row.get("source_name"))), (str(row.get("target")), str(row.get("target_name")))]
    for id_key, name_keys in (
        ("group_key", ("label",)),
        ("neighbor_id", ("neighbor_name",)),
        ("entity_id", ("entity_name",)),
        ("id", ("name", "title")),
    ):
        if row.get(id_key):
            name = next((row[k] for k in name_keys if isinstance(row.get(k), str) and row[k]), None)
            if name:
                return [(str(row[id_key]), str(name))]
    return []


def result_context(result: dict[str, Any]) -> dict[str, Any] | None:
    """What a follow-up may refer to: the entities a successful answer listed, in order, what
    the question was about, and its restrictions. None when there is nothing to refer to."""
    if result.get("status") != "ok" or result.get("mode") in ("chat", "fallback"):
        return None
    steps = list(result.get("steps") or [])
    worked = [s for s in steps if s.get("status", "ok") == "ok" and not s.get("empty")]
    if not worked:
        return None
    finals = answer_steps(steps)
    last = finals[-1]
    entities: dict[str, dict[str, Any]] = {}
    metric = last.get("metric")
    for row in last.get("rows") or []:
        if not isinstance(row, dict):
            continue
        for entity_id, name in _row_entities(row):
            kind = entity_id.split(":", 1)[0]
            if kind not in _ENTITY_KINDS or entity_id in entities or len(entities) >= HISTORY_MAX_RESULTS:
                continue
            entry: dict[str, Any] = {"id": entity_id, "name": name[:120], "type": kind.capitalize()}
            if isinstance(row.get("rank"), int):
                entry["rank"] = row["rank"]
            if metric and isinstance(row.get(metric), (int, float)):
                entry["value"] = row[metric]
            entities[entity_id] = entry
    # A short ranking is shown with the entries that follow it ("Next: ..."), so "the second one"
    # can point there. They are marked: they are not part of the result that "they" refers to.
    if entities and last.get("result_kind") == "ranking":
        for row in last.get("context_rows") or []:
            for entity_id, name in _row_entities(row)[:1]:
                kind = entity_id.split(":", 1)[0]
                if kind not in _ENTITY_KINDS or entity_id in entities or len(entities) >= HISTORY_MAX_RESULTS:
                    continue
                entry = {"id": entity_id, "name": name[:120], "type": kind.capitalize(), "next": True}
                if isinstance(row.get("rank"), int):
                    entry["rank"] = row["rank"]
                if metric and isinstance(row.get(metric), (int, float)):
                    entry["value"] = row[metric]
                entities[entity_id] = entry

    subjects: dict[str, dict[str, Any]] = {}
    for item in result.get("linked") or []:
        if item.get("id") and item.get("entity_type") != "Venue":
            subjects[str(item["id"])] = {
                "id": str(item["id"]), "name": str(item.get("name") or item.get("text"))[:120],
                "type": str(item.get("entity_type")),
            }
    # A leader found along the way ("the top organization's papers") is what the answer was about.
    used = {number for s in finals for number in s.get("depends_on") or []}
    for step in worked:
        if step.get("step") in used and step.get("result_kind") == "ranking" and len(step.get("rows") or []) == 1:
            for entity_id, name in _row_entities(step["rows"][0]):
                subjects.setdefault(entity_id, {"id": entity_id, "name": name[:120], "type": entity_id.split(":", 1)[0].capitalize()})

    filters = (last.get("args") or {}).get("filters") or {}
    kept = {k: filters[k] for k in ("venue", "year_min", "year_max") if isinstance(filters.get(k), (str, int))}
    return {
        "entities": list(entities.values()),
        "subjects": list(subjects.values())[:HISTORY_MAX_SUBJECTS],
        "metric": last.get("metric_label") or None,
        "filters": kept,
    }


def known_entities(history: list[dict[str, Any]], toolset: Any) -> list[dict[str, Any]]:
    """The entities earlier answers identified, checked against the graph.

    The history comes from the browser, so only IDs the graph holds are used, with the names
    the graph gives them.
    """
    ids: list[str] = []
    for turn in reversed(history or []):
        ids += [str(e.get("id")) for e in [*(turn.get("subjects") or []), *(turn.get("entities") or [])] if e.get("id")]
    ids = [i for i in dict.fromkeys(ids) if i.split(":", 1)[0] in _ENTITY_KINDS and not i.startswith("paper:")]
    if not ids:
        return []
    return [{"id": n["id"], "name": n["name"], "type": n["label"]} for n in toolset.backend.get_nodes_by_ids(ids[:40])]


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
