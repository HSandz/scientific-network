"""What a conversation carries from one question to the next, and what it may cost (D044, D047).

The browser keeps up to three earlier research turns. For each it holds the context the
server built from the result: the question, the tool calls that answered it, the entities
it listed (with IDs, order and values), what it was about and its restrictions. Never
answer text or result rows. The model reads this and resolves references itself; no
phrase in a message is treated specially.

The context comes from the browser, so only IDs the graph holds are used, with the names
the graph gives them.

Every model call of one question goes through ``MeteredLLM``, so a conversation's tokens
can be counted against ``TOKEN_LIMIT``.
"""

from __future__ import annotations

import json
from typing import Any

from scientific_network.rag.llm import InvalidJSONError

TOKEN_LIMIT = 50_000
# A new question is accepted only while this much is left. It is a margin above the largest
# question measured (WORK-2026-11-30-001), not a proven upper bound.
TOKEN_RESERVE = 20_000

HISTORY_MAX_TURNS = 3
HISTORY_MAX_RESULTS = 10
HISTORY_MAX_SUBJECTS = 6
HISTORY_MAX_CALLS = 4
HISTORY_QUESTION_CHARS = 300
HISTORY_NAME_CHARS = 80
HISTORY_CALL_CHARS = 220
#: How many listed entities of a turn older than the latest one are shown.
_OLDER_RESULTS = 3
_ENTITY_KINDS = ("organization", "researcher", "method", "task", "dataset", "topic", "paper")
_FILTER_KEYS = ("venue", "year_min", "year_max")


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


def _one_line(text: Any, limit: int) -> str:
    return " ".join(str(text).split())[:limit]


def _call_text(call: dict[str, Any]) -> str:
    return _one_line(
        f"{call.get('tool')} {json.dumps(call.get('args') or {}, ensure_ascii=False, separators=(',', ':'))}",
        HISTORY_CALL_CHARS,
    )


def _restrictions(filters: dict[str, Any]) -> str:
    return ", ".join(f"{k} {str(filters[k]).removeprefix('venue:')}" for k in _FILTER_KEYS if filters.get(k) is not None)


def known_entities(history: list[dict[str, Any]], toolset: Any) -> dict[str, dict[str, str]]:
    """Entities earlier turns identified that the graph really holds: ID -> {name, type}."""
    ids: list[str] = []
    for turn in reversed(history or []):
        ids += [str(e.get("id")) for e in [*(turn.get("subjects") or []), *(turn.get("entities") or [])] if e.get("id")]
    ids = [i for i in dict.fromkeys(ids) if i.split(":", 1)[0] in _ENTITY_KINDS]
    if not ids:
        return {}
    return {n["id"]: {"name": n["name"], "type": n["label"]} for n in toolset.backend.get_nodes_by_ids(ids[:40])}


def history_text(history: list[dict[str, Any]], known: dict[str, dict[str, str]]) -> str:
    """Earlier turns as the model reads them, oldest first. The latest is given in full."""
    turns = list(history or [])[-HISTORY_MAX_TURNS:]
    lines: list[str] = []
    for number, turn in enumerate(turns, 1):
        latest = number == len(turns)
        lines.append(f"Turn {number}{' (latest)' if latest else ''}: {_one_line(turn.get('question', ''), HISTORY_QUESTION_CHARS)}")
        calls = list(turn.get("calls") or [])[-HISTORY_MAX_CALLS:]
        for call in calls if latest else calls[-1:]:
            lines.append(f"  ran: {_call_text(call)}")

        def named(entity: dict[str, Any]) -> str | None:
            found = known.get(str(entity.get("id")))
            return f"{_one_line(found['name'], HISTORY_NAME_CHARS)} ({found['type']}, {entity['id']})" if found else None

        subjects = [t for t in (named(e) for e in (turn.get("subjects") or [])[:HISTORY_MAX_SUBJECTS]) if t]
        if subjects and latest:
            lines.append(f"  about: {'; '.join(subjects)}")
        restrictions = _restrictions(turn.get("filters") or {})
        if restrictions:
            lines.append(f"  restricted to: {restrictions}")
        listed = [e for e in (turn.get("entities") or [])[:HISTORY_MAX_RESULTS]]
        shown = [(e, named(e)) for e in listed]
        shown = [(e, t) for e, t in shown if t]
        if not latest:
            shown = shown[:_OLDER_RESULTS]
        if shown:
            by = f" by {_one_line(turn['metric'], 60)}" if turn.get("metric") else ""
            lines.append(f"  listed{by}, in this order:")
            for position, (entity, text) in enumerate(shown, 1):
                extra = " (shown after the answer)" if entity.get("next") else ""
                # No values: a new answer has to come from a new query, not from what was said before.
                lines.append(f"    {entity.get('rank') or position}. {text}{extra}")
        elif turn.get("results"):
            names = [_one_line(r, HISTORY_NAME_CHARS) for r in turn["results"][:HISTORY_MAX_RESULTS]]
            lines.append(f"  listed: {'; '.join(names)}")
    return "\n".join(lines)


def final_steps(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The successful steps an answer is about: those no later successful step builds on."""
    worked = [s for s in steps or [] if s.get("status", "ok") == "ok" and not s.get("empty")]
    searched = [s for s in worked if s.get("tool") != "find"] or worked
    used = {n for s in searched for n in s.get("depends_on") or []}
    return [s for s in searched if s.get("step") not in used] or searched


def _row_entities(row: dict[str, Any]) -> list[tuple[str, str]]:
    """(ID, name) of the entities a result row names."""
    if "source_name" in row and "target_name" in row:  # one hop of a path
        return [(str(row.get("source")), str(row.get("source_name"))), (str(row.get("target")), str(row.get("target_name")))]
    if row.get("id") and isinstance(row.get("name"), str) and row["name"]:
        return [(str(row["id"]), row["name"])]
    return []


def result_context(result: dict[str, Any]) -> dict[str, Any] | None:
    """What a follow-up may refer to. None when the result gives it nothing to refer to."""
    if result.get("status") != "ok" or result.get("mode") in ("chat", "fallback"):
        return None
    steps = list(result.get("steps") or [])
    finals = final_steps(steps)
    if not finals:
        return None
    last = finals[-1]
    metric = last.get("metric")
    entities: dict[str, dict[str, Any]] = {}

    def collect(rows: list[Any], following: bool) -> None:
        for row in rows or []:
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
                if following:
                    entry["next"] = True
                entities[entity_id] = entry

    collect(last.get("rows"), False)
    # A short ranking is shown with the entries that follow it, so a follow-up can point there.
    if entities and last.get("result_kind") == "ranking":
        collect(last.get("context_rows"), True)

    subjects = {
        str(item["id"]): {"id": str(item["id"]), "name": str(item["name"])[:120], "type": str(item["entity_type"])}
        for item in result.get("linked") or []
        if item.get("id") and item.get("entity_type") != "Venue"
    }
    filters = (last.get("args") or {}).get("filters") or {}
    return {
        "entities": list(entities.values()),
        "subjects": list(subjects.values())[:HISTORY_MAX_SUBJECTS],
        "metric": last.get("metric_label") or None,
        "filters": {k: filters[k] for k in _FILTER_KEYS if isinstance(filters.get(k), (str, int))},
        "calls": [
            {"tool": s["tool"], "args": {k: v for k, v in (s.get("args") or {}).items() if v not in (None, "", [], {})}}
            for s in steps if s.get("status", "ok") == "ok" and s.get("tool") != "find"
        ][-HISTORY_MAX_CALLS:],
    }
