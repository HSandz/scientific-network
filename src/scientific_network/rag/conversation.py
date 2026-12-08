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
import re
import threading
from typing import Any, Iterator

from scientific_network.rag.catalog import TOOLS, id_arguments, prepare_args
from scientific_network.rag.llm import InvalidJSONError
from scientific_network.rag.tools import UnsupportedRequest, normalize_filters, split_entity_ids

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
HISTORY_CALL_CHARS = 320
#: How many listed entities of a turn older than the latest one are shown.
_OLDER_RESULTS = 3
_ENTITY_KINDS = ("organization", "researcher", "method", "task", "dataset", "topic", "paper")
_FILTER_KEYS = ("venue", "year_min", "year_max")
PAGE_TOOLS = {"aggregate": 500, "rank": 50, "papers": 200, "neighbors": 250, "trend": 100}
PAGE_KINDS = {"ranking", "paper_list", "neighborhood", "trend"}
PAGE_MAX = 200
_SCOPE_IDS = ("method", "task", "dataset", "topic", "organization")
_SCOPE_DIMENSIONS = ("venue", "year", "subject", "sector", "organization")
_ORDINAL_WORDS = "first second third fourth fifth sixth seventh eighth ninth tenth".split()
_ORDINAL_RE = re.compile(
    r"\b(?:the\s+(" + "|".join(_ORDINAL_WORDS) + r"|[0-9]+(?:st|nd|rd|th))|thứ\s+([0-9]+))\b", re.I,
)



class MeteredLLM:
    """Adds up the tokens of every call made for one question, failed JSON replies included."""

    def __init__(self, llm: Any) -> None:
        self._llm = llm
        self._lock = threading.Lock()
        self.tokens = 0

    def __getattr__(self, name: str) -> Any:
        return getattr(self._llm, name)

    def complete(self, **kwargs: Any) -> Any:
        try:
            result = self._llm.complete(**kwargs)
        except InvalidJSONError as exc:
            with self._lock:
                self.tokens += exc.prompt_tokens + exc.completion_tokens
            raise
        if not result.cache_hit:
            with self._lock:
                self.tokens += result.prompt_tokens + result.completion_tokens
        return result


def _one_line(text: Any, limit: int) -> str:
    return " ".join(str(text).split())[:limit]


def _history_calls(turn: dict[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
    """Read the existing call records with the same shapes the tools accept."""
    for call in (turn.get("calls") or [])[-HISTORY_MAX_CALLS:]:
        tool = call.get("tool")
        if tool not in TOOLS or tool == "find":
            continue
        raw = call.get("args") or {}
        try:
            args = prepare_args(tool, {k: v for k, v in raw.items() if k not in ("entity_ids_count", "node_id_count", "page", "offset")})
        except UnsupportedRequest:
            continue
        # A trace can show a prefix of a large set. It cannot be reused as the full set.
        for key in ("entity_ids", "node_id"):
            if type(raw.get(f"{key}_count")) is int:
                args[f"{key}_count"] = raw[f"{key}_count"]
                args.pop(key, None)
        yield tool, args


def displayed_position(question: str) -> int | None:
    """Read a single grammatical ordinal. Its interpretation stays with the planner."""
    positions = set()
    for match in _ORDINAL_RE.finditer(question.casefold()):
        value = match[1] or match[2]
        positions.add(_ORDINAL_WORDS.index(value) + 1 if value in _ORDINAL_WORDS else int(re.match(r"\d+", value)[0]))
    return next(iter(positions)) if len(positions) == 1 else None


def rewritten_year_scope(question: str, standalone: str) -> dict[str, int]:
    """Use an exact year explicitly named in the question and resolved as such by the planner."""
    mentioned = re.findall(r"\b(?:19|20)\d{2}\b", question)
    if len(mentioned) != 1:
        return {}
    year = mentioned[0]
    if re.search(rf"\b(?:in|during|for|năm)\s+(?:the year\s+)?{year}\s*[?.!]*$", standalone, re.I):
        return {"year_min": int(year), "year_max": int(year)}
    return {}


def scope_dimension(key: str) -> str:
    if key in ("year_min", "year_max"):
        return "year"
    kind = key.removesuffix("_id").removesuffix("_all")
    if kind in _SCOPE_IDS[:-1]:
        return "subject"
    return "organization" if key == "organization_id" else key


def selected_scope(step: dict[str, Any]) -> dict[str, Any]:
    """Read applied paper restrictions from an answer call, including its subject anchors."""
    args = step.get("args") or {}
    filters = normalize_filters({**(step.get("filters") or {}), **(args.get("filters") or {})})
    if step.get("tool") == "aggregate":
        grouped = str(args.get("by") or "").removesuffix("_year")
        for kind, ids in split_entity_ids(args.get("entity_ids") or []).items():
            if kind != grouped and kind in _SCOPE_IDS and f"{kind}_all" not in filters:
                filters.setdefault(f"{kind}_id", ids)
    if step.get("tool") == "trend":
        subject = args.get("subject_or_kind", "")
        kind = subject.split(":", 1)[0]
        if kind in _SCOPE_IDS[:-1]:
            filters[f"{kind}_id"] = [subject]
        if len(period := (args.get("period") or [])) == 2:
            filters.update(year_min=period[0], year_max=period[1])
    return {key: value for key, value in filters.items() if scope_dimension(key) in _SCOPE_DIMENSIONS}


def merge_scope(
    tool: str, args: dict[str, Any], previous: dict[str, Any], linked: dict[str, Any], *, followup: bool,
) -> dict[str, Any]:
    """Carry applied restrictions, preserving explicit planner replacements within each dimension."""
    if not followup or "filters" not in TOOLS[tool].params:
        return args
    explicit = args.get("filters") or {}
    if not isinstance(explicit, dict):
        return args
    anchors = split_entity_ids(args.get("entity_ids") or []) if tool == "aggregate" else {}
    anchors.pop(str(args.get("by") or "").removesuffix("_year"), None)
    anchored = {f"{kind}_id": ids for kind, ids in anchors.items() if kind in _SCOPE_IDS}
    effective = selected_scope({"tool": tool, "args": args})
    replaced = {scope_dimension(key) for key in explicit.keys() | anchored.keys()}
    # An explicit repeat leaves room for restrictions omitted by the planner, such as a second subject kind.
    replaced = {dim for dim in replaced if dim in ("year", "venue", "organization", "sector") or (
        {k: v for k, v in effective.items() if scope_dimension(k) == dim}
        != {k: v for k, v in previous.items() if scope_dimension(k) == dim}
    )}
    changes = {scope_dimension(key) for key, value in linked.items() if previous.get(key) != value}
    carried = {key: value for key, value in previous.items()
               if scope_dimension(key) not in replaced | changes and key not in anchored}
    found = {key: value for key, value in linked.items()
             if scope_dimension(key) in changes - replaced}
    filters = {**carried, **found, **explicit}
    for key, value in list(filters.items()):
        if key.endswith("_all") and isinstance(value, list) and len(value) == 1:
            base = f"{key[:-4]}_id"
            if base not in filters or filters[base] == value:
                filters[base] = filters.pop(key)
    return {**args, "filters": filters} if filters else args


def ranking_page(history: list[dict[str, Any]]) -> tuple[str, dict[str, Any], int, int] | None:
    """Resume an earlier selected ordered result within the underlying tool's limit."""
    if not history or not history[-1].get("calls"):
        return None
    call = history[-1]["calls"][-1]
    tool = call.get("tool")
    raw = call.get("args") or {}
    page = raw.get("page")
    if tool not in PAGE_TOOLS or not isinstance(page, dict):
        return None
    if {"entity_ids_count", "node_id_count"} & raw.keys():
        return None
    end, total = page.get("end"), page.get("total")
    if type(end) is not int or type(total) is not int or not 0 < end < total or end > PAGE_TOOLS[tool]:
        return None
    return next(((tool, args, end, total) for tool, args in _history_calls({"calls": [call]})), None)


def tied_position(history: list[dict[str, Any]], position: int, known: dict[str, dict[str, str]]) -> tuple[str, list[str]] | None:
    """Identify the requested displayed item and the other displayed entries at its rank."""
    if not history:
        return None
    entries = [item for item in history[-1].get("entities") or [] if not item.get("next")]
    if not 1 <= position <= len(entries):
        return None
    item = entries[position - 1]
    rank = item.get("rank")
    tied = [known[e["id"]]["name"] for e in entries if rank and e.get("rank") == rank and e["id"] in known]
    return item["id"], tied


def _call_text(tool: str, args: dict[str, Any], known: dict[str, dict[str, str]]) -> str:
    """Keep the record valid JSON even when an argument would exceed the prompt budget."""
    shown: dict[str, Any] = {}
    ids = id_arguments(tool, args)

    def render() -> str:
        return json.dumps({"tool": tool, "args": shown}, ensure_ascii=False, separators=(",", ":"))

    ordered = sorted(args, key=lambda key: key != "filters")
    for key in ordered:
        value = args[key]
        if key == "filters":
            filters = {}
            shown[key] = filters
            for name in sorted(value, key=lambda name: name not in _FILTER_KEYS):
                if any(param == name and entity not in known for param, entity in ids):
                    continue
                filters[name] = value[name]
                if len(render()) > HISTORY_CALL_CHARS:
                    del filters[name]
            if not filters:
                del shown[key]
        elif not any(param == key and entity not in known for param, entity in ids):
            shown[key] = value
            if len(render()) > HISTORY_CALL_CHARS:
                del shown[key]
    return render()


def _restrictions(filters: dict[str, Any]) -> str:
    return ", ".join(f"{k} {str(filters[k]).removeprefix('venue:')}" for k in _FILTER_KEYS if filters.get(k) is not None)


def known_entities(history: list[dict[str, Any]], toolset: Any) -> dict[str, dict[str, str]]:
    """Entities earlier turns identified that the graph really holds: ID -> {name, type}."""
    ids: list[str] = []
    for turn in reversed(history or []):
        ids += [str(e.get("id")) for e in [*(turn.get("subjects") or []), *(turn.get("entities") or [])] if e.get("id")]
        ids += [ref for key, values in (turn.get("scope") or {}).items()
                if key.endswith(("_id", "_all")) and isinstance(values, list) for ref in values]
        for tool, args in _history_calls(turn):
            ids.extend(entity for _, entity in id_arguments(tool, args))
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
        calls = list(_history_calls(turn))
        for tool, args in calls if latest else calls[-1:]:
            lines.append(f"  ran: {_call_text(tool, args, known)}")

        def named(entity: dict[str, Any]) -> str | None:
            found = known.get(str(entity.get("id")))
            return f"{_one_line(found['name'], HISTORY_NAME_CHARS)} ({found['type']}, {entity['id']})" if found else None

        subjects = [t for t in (named(e) for e in (turn.get("subjects") or [])[:HISTORY_MAX_SUBJECTS]) if t]
        if subjects and latest:
            lines.append(f"  about: {'; '.join(subjects)}")
        restrictions = _restrictions(turn.get("filters") or {}) if not calls else ""
        if restrictions:
            lines.append(f"  restricted to: {restrictions}")
        listed = [e for e in (turn.get("entities") or [])[:HISTORY_MAX_RESULTS]]
        shown = [(position, e, named(e)) for position, e in enumerate(listed, 1)]
        shown = [(position, e, t) for position, e, t in shown if t]
        if not latest:
            shown = shown[:_OLDER_RESULTS]
        if shown:
            by = f" by {_one_line(turn['metric'], 60)}" if turn.get("metric") else ""
            lines.append(f"  listed{by}, in this order:")
            for position, entity, text in shown:
                extra = " (shown after the answer)" if entity.get("next") else ""
                if entity.get("rank") and entity["rank"] != position:
                    extra += f" (rank {entity['rank']})"
                # No values: a new answer has to come from a new query, not from what was said before.
                lines.append(f"    {position}. {text}{extra}")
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


def select_answer_steps(
    steps: list[dict[str, Any]], declared: list[int] | None = None, *,
    invalid: list[int] | None = None,
) -> list[dict[str, Any]]:
    """Keep a valid selection. Otherwise discard only retries that refine the same result."""
    worked = [
        s for s in steps if s.get("status", "ok") == "ok" and not s.get("empty")
        and s.get("rows") and s["tool"] != "find"
    ]
    by_step = {s["step"]: s for s in worked}
    if declared:
        missing = [n for n in declared if type(n) is not int or n not in by_step]
        if not missing:
            return [by_step[n] for n in dict.fromkeys(declared)]
        if invalid is not None:
            invalid.extend(missing)

    anchor_keys = (
        "node_id", "source_id", "target_id", "node_or_community_id", "community_id",
        "entity_id", "entity_ids", "subject_or_kind", "scope", "query", "relation",
    )

    def shape(step: dict[str, Any]) -> tuple:
        args = step.get("args") or {}
        anchor = tuple(
            (key, tuple(sorted(map(str, value))) if isinstance(value, list) else str(value))
            for key in anchor_keys if (value := args.get(key)) is not None
        )
        return step["tool"], anchor, args.get("by"), step.get("metric")

    def restrictions(step: dict[str, Any]) -> dict[str, Any]:
        args = step.get("args") or {}
        filters = normalize_filters({**(args.get("filters") or {}), **(step.get("filters") or {})})
        if args.get("period"):
            filters["period"] = tuple(args["period"])
        return {k: frozenset(v) if isinstance(v, list) else v for k, v in filters.items()}

    survivors = []
    later: dict[tuple, list[dict[str, Any]]] = {}
    for step in sorted(worked, key=lambda item: item["step"], reverse=True):
        args = step.get("args") or {}
        # A trace truncated for display cannot establish that two anchors match.
        if "entity_ids_count" in args or "node_id_count" in args:
            survivors.append(step)
            continue
        scopes = later.setdefault(shape(step), [])
        scope = restrictions(step)
        if not any(scope.items() <= newer.items() for newer in scopes):
            survivors.append(step)
            scopes.append(scope)
    return final_steps(survivors[::-1])


def evidence_view(step: dict[str, Any]) -> dict[str, Any]:
    """Declare the initial view and what to plot using the result contract."""
    kind = step.get("result_kind")
    chart = dict(step.get("chart") or {})
    metric = step.get("metric")
    citation_list = kind == "paper_list" and (step.get("args") or {}).get("sort") == "citations"
    if not chart and (kind in {"ranking", "comparison"} or citation_list) and metric:
        column = next((c for c in step.get("columns") or [] if c["key"] == metric), None)
        if column:
            chart = {"type": "bars", "value": metric, "label": column["label"], "format": column["format"]}
    if kind == "trend" and step.get("metric") in {"total_papers", "paper_count", "count_change"} and chart.get("points"):
        chart.update(points="papers_by_year", measure="paper_count", format="int", label="Papers per year")
    if chart and not chart.get("measure"):
        chart["measure"] = chart.get("value") or chart.get("points") or step.get("metric")
    primary = {
        "ranking": "chart", "comparison": "chart", "series": "chart", "trend": "chart", "growth": "chart",
        "neighborhood": "graph", "path": "graph", "paper_list": "papers", "context": "excerpts",
        "findings": "excerpts", "report": "excerpts", "profile": "card",
    }.get(kind, "table")
    layout = {"neighborhood": "radial", "profile": "radial", "path": "path"}.get(kind, "layered")
    return {"primary": primary, "chart": chart, "graph_layout": layout}


def _row_entities(row: dict[str, Any]) -> list[tuple[str, str]]:
    """(ID, name) of the entities a result row names."""
    if "source_name" in row and "target_name" in row:  # one hop of a path
        return [(str(row.get("source")), str(row.get("source_name"))), (str(row.get("target")), str(row.get("target_name")))]
    name = row.get("name") or row.get("title")
    if row.get("id") and isinstance(name, str) and name:
        return [(str(row["id"]), name)]
    return []


def result_context(result: dict[str, Any]) -> dict[str, Any] | None:
    """What a follow-up may refer to. None when the result gives it nothing to refer to."""
    if result.get("status") != "ok" or result.get("mode") in ("chat", "fallback"):
        return None
    steps = list(result.get("steps") or [])
    declared = result.get("answer_steps")
    finals = select_answer_steps(steps, declared) if declared is not None else final_steps(steps)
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
    last_args = last.get("args") or {}
    filters = last_args.get("filters") or {}
    scope = {key: value for key, value in selected_scope(last).items()
             if not isinstance(value, list) or len(value) <= 40}
    calls = []
    for step in (finals if declared is not None else steps):
        if step.get("status", "ok") != "ok" or step["tool"] == "find":
            continue
        args = {k: v for k, v in (step.get("args") or {}).items() if v not in (None, "", [], {})}
        total = step.get("total_count")
        end = (step.get("details") or {}).get("page_end", len(step.get("rows") or []))
        maximum = PAGE_TOOLS.get(step["tool"])
        if (step is last and step.get("result_kind") in PAGE_KINDS and maximum
                and type(total) is int and end < total and end <= maximum):
            args["page"] = {"end": end, "total": total}
        calls.append({"tool": step["tool"], "args": args})
    return {
        "entities": list(entities.values()),
        "subjects": list(subjects.values())[:HISTORY_MAX_SUBJECTS],
        "metric": last.get("metric_label") or None,
        "scope": scope,
        "filters": {k: filters[k] for k in _FILTER_KEYS if isinstance(filters.get(k), (list, str, int))},
        "intent": {
            "kind": last.get("result_kind") or "",
            "by": last_args.get("by"),
            "measure": last.get("metric"),
        },
        "calls": calls[-HISTORY_MAX_CALLS:],
    }
