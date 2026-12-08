"""The tools the Ask agent may call: one description, one parameter schema, one handler each.

The description and parameters are all the model is told about a tool, and the parameters
are all that is checked before it runs. Checking is generic: unknown or missing parameters
and wrong types are reported back with what the tool does accept, so the model can correct
the call. Only lossless conversions are made (one value to a list of one, "5" to 5, an
enum in another letter case). Nothing is renamed, guessed or dropped.

GraphRAG retrieval is two of these tools, so it is chosen and combined like any other.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import Any, Callable

from scientific_network.rag.llm import LLMError, detect_local_slots
from scientific_network.rag.graph_evidence import papers_and_subjects_graph
from scientific_network.rag.linking import linked_subject_ids
from scientific_network.rag.retrieval import local_search, map_community_findings
from scientific_network.rag.tools import (
    ALLOWED_RELATIONS,
    GROUPINGS,
    GROWTH_OPTION_KEYS,
    ALL_PARTY_FILTERS,
    ALL_SUBJECT_FILTERS,
    SECTORS,
    TREND_CLASSES,
    TREND_SORTS,
    RAGToolset,
    ToolResult,
    UnsupportedRequest,
    column,
)

ENTITY_TYPES = ("Method", "Task", "Dataset", "Organization", "Topic", "Researcher", "Venue", "Paper")
_ID_KINDS = "|".join([*(kind.lower() for kind in ENTITY_TYPES), "research"])
_ID_RE = re.compile(rf"^(?:{_ID_KINDS}):\S+$")
#: Excerpts returned by one text search, and how much of each is kept.
_MAX_EXCERPTS = 10
_EXCERPT_CHARS = 420
#: Papers listed when the planner gives no limit: enough to show a small matching set whole.
PAPERS_DEFAULT_LIMIT = 50


@dataclass
class ToolContext:
    """What a handler may use. The graph is only ever read."""

    toolset: RAGToolset
    llm: Any
    vector_store: Any = None
    embed_fn: Callable[[str], Any] | None = None
    reports_path: Path = Path("reports/final-exam/rag-v1/community-reports.json")
    #: Names the person already chose among several people: lower-cased name -> ID.
    chosen: dict[str, str] = field(default_factory=dict)
    text_subjects: tuple[str, ...] = ()
    found_subjects: tuple[str, ...] = ()
    question: str = ""


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    #: name -> {"type": ..., "enum": ..., "items": ..., "id": True}; "id" values must be graph IDs.
    params: dict[str, dict[str, Any]]
    required: tuple[str, ...]
    run: Callable[[ToolContext, dict[str, Any]], ToolResult]


def _s(**extra: Any) -> dict[str, Any]:
    return {"type": "string", **extra}


def _i() -> dict[str, Any]:
    return {"type": "integer"}


def _list(items: dict[str, Any], **extra: Any) -> dict[str, Any]:
    return {"type": "array", "items": items, **extra}


_FILTER_PROPERTIES: dict[str, dict[str, Any]] = {
    "organization_id": _list(_s(), id=True),
    "researcher_id": _list(_s(), id=True),
    "method_id": _list(_s(), id=True),
    "task_id": _list(_s(), id=True),
    "dataset_id": _list(_s(), id=True),
    "topic_id": _list(_s(), id=True),
    # Both venues together are the whole collection, so naming both restricts nothing.
    "venue": _list(_s(enum=["AAAI", "IJCAI"])),
    "year_min": _i(),
    "year_max": _i(),
    "query_text": _s(),
    "country": _list(_s()),
    "sector": _list(_s(enum=list(SECTORS))),
    "author_position": _s(enum=["first", "last"]),
    "team_size": _i(),
    "team_size_min": _i(),
    "team_size_max": _i(),
    "citing_direction": _s(enum=["incoming"]),
    "multi_country": {"type": "boolean"},
    "co_sector": _list(_s(enum=list(SECTORS))),
    "venue_compare": {"type": "boolean"},
    **{key: _list(_s(), id=True) for key in (*ALL_SUBJECT_FILTERS, *ALL_PARTY_FILTERS)},
}
_FILTERS: dict[str, Any] = {"type": "object", "properties": _FILTER_PROPERTIES}


def _coerce(value: Any, spec: dict[str, Any], where: str) -> Any:
    kind = spec["type"]
    if kind == "array":
        values = value if isinstance(value, (list, tuple)) else [value]
        out: list[Any] = []
        for item in values:
            # A reference to a whole earlier result inside a list is already a list.
            if isinstance(item, (list, tuple)):
                out.extend(_coerce(v, spec["items"], where) for v in item)
            else:
                out.append(_coerce(item, spec["items"], where))
        return out
    if isinstance(value, (list, tuple)):
        if len(value) != 1:
            raise UnsupportedRequest(f"{where} takes one value, not {len(value)}.")
        value = value[0]
    if kind == "integer":
        if isinstance(value, str) and re.fullmatch(r"\s*-?\d+\s*", value):
            return int(value)
        if isinstance(value, bool) or not isinstance(value, int):
            raise UnsupportedRequest(f"{where} must be a whole number, not {value!r}.")
        return value
    if kind == "boolean":
        if isinstance(value, str) and value.lower() in ("true", "false"):
            return value.lower() == "true"
        if not isinstance(value, bool):
            raise UnsupportedRequest(f"{where} must be true or false.")
        return value
    if kind == "object":
        if not isinstance(value, dict):
            raise UnsupportedRequest(f"{where} must be an object.")
        return _check_object(value, spec["properties"], (), where)
    if not isinstance(value, str):
        raise UnsupportedRequest(f"{where} must be text, not {value!r}.")
    if "enum" in spec:
        for allowed in spec["enum"]:
            if allowed.lower() == value.strip().lower():
                return allowed
        raise UnsupportedRequest(f"{where} must be one of {', '.join(spec['enum'])}; got {value!r}.")
    return value.strip()


def _check_object(
    value: dict[str, Any], properties: dict[str, dict[str, Any]], required: tuple[str, ...], where: str,
) -> dict[str, Any]:
    given = {k: v for k, v in value.items() if v is not None and v != "" and v != [] and v != {}}
    unknown = sorted(set(given) - set(properties))
    if unknown:
        raise UnsupportedRequest(
            f"{where} has no {', '.join(unknown)}. It accepts: {', '.join(properties)}."
        )
    missing = [k for k in required if k not in given]
    if missing:
        raise UnsupportedRequest(f"{where} needs {', '.join(missing)}.")
    out = {}
    for key, item in given.items():
        out[key] = _coerce(item, properties[key], f"{where} {key}")
    return {k: v for k, v in out.items() if v != {}}


def prepare_args(name: str, raw: Any) -> dict[str, Any]:
    """The arguments of a call, checked against the tool's parameters."""
    spec = TOOLS.get(name)
    if spec is None:
        raise UnsupportedRequest(f"There is no tool {name!r}. Tools: {', '.join(TOOLS)}.")
    if not isinstance(raw, dict):
        raise UnsupportedRequest(f"{name} needs its arguments as an object.")
    return _check_object(_put_in_place(raw, spec.params), spec.params, spec.required, name)


def _put_in_place(raw: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    """Move an argument written one level off: a tool parameter inside ``filters``, or a filter
    beside it. A name means one thing, so where it belongs is never in doubt."""
    if "filters" not in params or not isinstance(raw.get("filters") or {}, dict):
        return raw
    known = params["filters"]["properties"]
    out = {k: v for k, v in raw.items() if k != "filters"}
    filters = dict(raw.get("filters") or {})
    for key in [k for k in filters if k not in known and k in params and k not in out]:
        out[key] = filters.pop(key)
    for key in [k for k in out if k not in params and k in known and k not in filters]:
        filters[key] = out.pop(key)
    return {**out, "filters": filters} if filters else out


def filed_by_kind(args: dict[str, Any]) -> dict[str, Any]:
    """``args`` with each filter ID under the key of its own kind."""
    return {**args, "filters": _filed_by_kind(args["filters"])} if "filters" in args else args


def _filed_by_kind(filters: dict[str, Any]) -> dict[str, Any]:
    """Each filter ID under the key of its own kind: an ID says what it is, whatever key it came in."""
    out = {k: v for k, v in filters.items() if k.endswith("_all") or not _FILTER_PROPERTIES[k].get("id")}
    for key, values in filters.items():
        if key.endswith("_all") or not _FILTER_PROPERTIES[key].get("id"):
            continue
        for value in values:
            own = f"{value.split(':', 1)[0]}_id"
            target = own if looks_like_id(value) and _FILTER_PROPERTIES.get(own, {}).get("id") else key
            out.setdefault(target, [])
            if value not in out[target]:
                out[target].append(value)
    return out


def id_arguments(name: str, args: dict[str, Any]) -> list[tuple[str, str]]:
    """(parameter, value) of every argument that must be a graph ID."""
    found: list[tuple[str, str]] = []

    def walk(values: dict[str, Any], properties: dict[str, dict[str, Any]]) -> None:
        for key, value in values.items():
            spec = properties.get(key) or {}
            if spec.get("type") == "object":
                walk(value, spec["properties"])
            elif spec.get("id"):
                found.extend((key, v) for v in (value if isinstance(value, list) else [value]))

    walk(args, TOOLS[name].params)
    return found


def rewrite_ids(name: str, args: dict[str, Any], rewrite: Callable[[str], str]) -> dict[str, Any]:
    """``args`` with ``rewrite`` applied to every value that must be a graph ID."""

    def walk(values: dict[str, Any], properties: dict[str, dict[str, Any]]) -> dict[str, Any]:
        out = {}
        for key, value in values.items():
            spec = properties.get(key) or {}
            if spec.get("type") == "object":
                value = walk(value, spec["properties"])
            elif spec.get("id"):
                value = [rewrite(v) for v in value] if isinstance(value, list) else rewrite(value)
            out[key] = value
        return out

    return walk(args, TOOLS[name].params)


def looks_like_id(value: str) -> bool:
    return bool(_ID_RE.match(value))


# ── handlers ────────────────────────────────────────────────────────────────

def _find(context: ToolContext, args: dict[str, Any]) -> ToolResult:
    chosen = context.chosen.get(args["text"].strip().lower())
    asked = args.get("entity_type")
    result = context.toolset.find(asked, args["text"], limit=8)
    if result.empty and asked:
        anywhere = context.toolset.find(None, args["text"], limit=8)
        if not anywhere.empty:
            result = anywhere.model_copy(update={
                "note": f"No {asked} is named {args['text']!r}; the rows are matches of other kinds. {anywhere.note}",
            })
    if chosen:
        rows = [r for r in result.rows if r["id"] == chosen] or [
            {**n, "type": n["label"]} for n in context.toolset.backend.get_nodes_by_ids([chosen])
        ]
        if rows:
            return result.model_copy(update={
                "rows": rows, "ids": [chosen], "ambiguous": False, "empty": False,
                "note": "The user chose this one among several with the name.",
            })
    return result


def _neighbors(context: ToolContext, args: dict[str, Any]) -> ToolResult:
    filters = dict(args.get("filters") or {})
    for key in ("target_labels", "direction", "include_cooccurrence"):
        if key in args:
            filters[key] = args[key]
    node_id = args["node_id"]
    return context.toolset.neighbors(
        node_id[0] if len(node_id) == 1 else node_id, predicates=args.get("predicates"), filters=filters,
        limit=args.get("limit", 20),
    )


def _path(context: ToolContext, args: dict[str, Any]) -> ToolResult:
    return context.toolset.path(args["source_id"], args["target_id"], max_len=args.get("max_len", 4))


def _papers(context: ToolContext, args: dict[str, Any]) -> ToolResult:
    return context.toolset.papers(args.get("filters"), limit=args.get("limit", PAPERS_DEFAULT_LIMIT),
                                  sort=args.get("sort", "citations"))


def _aggregate(context: ToolContext, args: dict[str, Any], *, found_set: bool = False) -> ToolResult:
    filters = dict(args.get("filters") or {})
    for key in GROWTH_OPTION_KEYS:
        if key in args:
            filters[key] = args[key]
    return context.toolset.aggregate(
        args.get("entity_ids"), by=args["by"], metric=args.get("metric", "paper_count"), filters=filters,
        limit=args.get("limit", 10), found_set=found_set, restrict_sector_rows=args.get("restrict_sector_rows", False),
    )


def _profile(context: ToolContext, args: dict[str, Any]) -> ToolResult:
    return context.toolset.profile(args["entity_id"])


def _series(context: ToolContext, args: dict[str, Any]) -> ToolResult:
    return context.toolset.series(args["entity_ids"], args.get("measure", "paper_count"),
                                  None, args.get("filters"))


def _rank(context: ToolContext, args: dict[str, Any]) -> ToolResult:
    return context.toolset.rank(
        args.get("network", "N2"), scope=args.get("scope"), measure=args.get("measure"),
        limit=args.get("limit", 10), entity_type=args.get("entity_type"),
    )


def _trend(context: ToolContext, args: dict[str, Any]) -> ToolResult:
    return context.toolset.trend(
        args["subject_or_kind"], period=args.get("period"), trend_class=args.get("trend_class"),
        limit=args.get("limit", 10), sort_by=args.get("sort_by"), measure=args.get("measure"),
    )


def _community(context: ToolContext, args: dict[str, Any]) -> ToolResult:
    return context.toolset.community(args["node_or_community_id"], network=args.get("network"))


def _community_report(context: ToolContext, args: dict[str, Any]) -> ToolResult:
    return context.toolset.community_report(args["community_id"])


def _one_line(text: str, limit: int) -> str:
    return " ".join(str(text).split())[:limit]


def _search_text(context: ToolContext, args: dict[str, Any]) -> ToolResult:
    """Entity-centric GraphRAG retrieval: matching entities, their neighbours and abstract sentences."""
    if context.vector_store is None or context.embed_fn is None:
        raise UnsupportedRequest("Text search is not available: its index is missing.")
    found = local_search(
        args["query"], toolset=context.toolset, vector_store=context.vector_store, embed_fn=context.embed_fn,
    )
    chunks = found["chunks"][:_MAX_EXCERPTS]
    paper_ids = list(dict.fromkeys(c["metadata"]["paper_id"] for c in chunks if c.get("metadata", {}).get("paper_id")))
    titles = {p["id"]: p for p in context.toolset.backend.paper_rows(paper_ids, limit=len(paper_ids) or 1)}
    rows: list[dict[str, Any]] = []
    for chunk in chunks:
        paper = titles.get(chunk.get("metadata", {}).get("paper_id"))
        if paper:
            rows.append({"id": paper["id"], "name": paper["title"], "type": "Paper", "year": paper.get("year"),
                         "excerpt": _one_line(chunk["text"], _EXCERPT_CHARS)})
    entity_names = {n["id"]: n for n in context.toolset.backend.get_nodes_by_ids([e["id"] for e in found["entities"][:4]])}
    for entity in found["entities"][:4]:
        node = entity_names.get(entity["id"])
        if node:
            rows.append({"id": node["id"], "name": node["name"], "type": node["label"],
                         "excerpt": _one_line(entity["text"], _EXCERPT_CHARS)})
    for report in found["reports"][:3]:
        rows.append({"id": report["id"], "name": report["id"], "type": "Community",
                     "excerpt": _one_line(report["text"], _EXCERPT_CHARS)})
    nodes, edges = found["subgraph_nodes"], found["subgraph_edges"]
    if not edges:
        nodes, edges = papers_and_subjects_graph(context.toolset.backend, paper_ids)
    return ToolResult(
        tool="search_text", args=args, title=f"Text search: {_one_line(args['query'], 80)}",
        columns=[column("name", "Match"), column("type", "Type"), column("excerpt", "Excerpt")],
        rows=rows, ids=[r["id"] for r in rows], paper_ids=found["paper_ids"],
        subgraph_nodes=nodes, subgraph_edges=edges, source_kind="local_search", empty=not rows,
        note=(
            "Closest abstract sentences, entity descriptions and community reports by meaning. "
            "They are examples, not a complete set, so they support no count or ranking."
        ),
        result_kind="context",
    )


def _context_slots(llm: Any) -> int:
    raw = getattr(llm, "_llm", llm)
    base_url = getattr(getattr(raw, "config", None), "base_url", None)
    if isinstance(base_url, str) and base_url:
        return detect_local_slots(base_url)
    return 1


def _search_communities(context: ToolContext, args: dict[str, Any]) -> ToolResult:
    """Hierarchical GraphRAG retrieval: 16 L1 (whole-corpus), <=12 L0 (subject), or 6+6 L0 (comparison), parallelized."""
    compare_with = str(args.get("compare_with") or "").strip() or None
    query_for_cmp = args["query"]
    subjects = (
        linked_subject_ids(context.toolset.find_mentions(args["query"]))
        or context.found_subjects
        or context.text_subjects
    )
    workers = _context_slots(context.llm)
    mapped = map_community_findings(
        query_for_cmp,
        llm=context.llm,
        reports_path=context.reports_path,
        vector_store=context.vector_store,
        embed_fn=context.embed_fn,
        subject_ids=subjects,
        compare_with=compare_with,
        max_workers=workers,
    )
    stats = mapped["map_stats"]
    if stats["batches"] and not stats["succeeded"]:
        raise LLMError("request failed: no part of the community summary could be generated")
    rows = [
        {
            "community_id": p.get("community_id", ""),
            "title": p.get("title", ""),
            "level": p.get("level"),
            "side": p.get("side", ""),
            "scope": p.get("scope", ""),
            "claim": p["claim"],
            "numbers": p.get("numbers") or [],
            "paper_ids": p["paper_ids"],
            "sub_entities": p.get("sub_entities") or [],
        }
        for p in mapped["points"]
    ]
    paper_ids = list(dict.fromkeys(pid for r in rows for pid in r["paper_ids"]))[:40]
    nodes, edges = papers_and_subjects_graph(context.toolset.backend, paper_ids)
    mode = mapped.get("selection_mode") or "all_l1"
    total_candidates = int(mapped.get("total_candidates") or len(mapped["reports_used"]) or len(rows))
    unresolved = mapped.get("unresolved_sides") or []
    resolved_sides = mapped.get("resolved_sides") or []
    level_noun = "Level-1" if mode in ("all_l1", "subject_l1", "fallback_l1") else "Level-0"

    caveats = [
        "These claims were summarized from AI-generated community reports.",
        "Each number applies only to the named community and its typed meaning, never to a separate topic or sub-entity.",
    ]
    if total_candidates and rows:
        verb = "Covers" if len(rows) == total_candidates else "Showing"
        caveats.append(f"{verb} {len(rows)} of {total_candidates} {level_noun} communities.")
    if stats["failed"]:
        caveats.append(f"{stats['failed']} of {stats['batches']} groups of reports could not be read.")
    if unresolved:
        caveats.append(f"Unresolved comparison theme(s): {', '.join(unresolved)}.")

    if mode == "comparison_l0":
        if not rows:
            note = f"COMPLETE: No Level-1 research community matched comparison side(s): {', '.join(unresolved)}. Answer now using this step."
        else:
            side_desc = "; ".join(f"{s['title']} ({s['community_id']})" for s in resolved_sides)
            note = (
                f"COMPLETE: Summarized {len(rows)} of {total_candidates} Level-0 child communities for {side_desc}. "
                "Do not call community_report or search_communities again; choose action='answer' with this step."
            )
            if unresolved:
                note += f" Unresolved side(s): {', '.join(unresolved)}."
    elif mode == "all_l1":
        note = (
            f"COMPLETE: Summarized all {len(rows)} of {total_candidates} Level-1 research community reports. "
            "Do not call community_report or search_communities again; choose action='answer' with this step."
        )
    elif mode == "subject_l0":
        note = (
            f"COMPLETE: Summarized {len(rows)} of {total_candidates} Level-0 child community reports under the matching Level-1 communities. "
            "Do not call community_report or search_communities again; choose action='answer' with this step."
        )
    else:
        note = (
            f"COMPLETE: Summarized {len(rows)} community reports. "
            "Do not call community_report or search_communities again; choose action='answer' with this step."
        )

    title_q = f"{args['query']} vs {compare_with}" if compare_with else args["query"]
    return ToolResult(
        tool="search_communities",
        args=args,
        title=f"Community findings: {_one_line(title_q, 80)}",
        columns=[
            column("title", "Community"),
            column("scope", "Community scope", meaning="community level and ID the finding applies to"),
            column("claim", "Finding (AI-generated)"),
            column("numbers", "Typed numbers", meaning="numbers grounded in the community report with their typed meaning and scope"),
        ],
        rows=rows,
        ids=mapped["reports_used"],
        total_count=total_candidates,
        paper_ids=paper_ids,
        subgraph_nodes=nodes,
        subgraph_edges=edges,
        source_kind="global_search",
        empty=not rows,
        note=note,
        result_kind="findings",
        caveats=caveats,
        details={
            "reports_used": mapped["reports_used"],
            "selection_mode": mode,
            "matched_l1_ids": mapped.get("matched_l1_ids") or [],
            "l1_coverage": mapped.get("l1_coverage"),
            "total_candidates": total_candidates,
            "resolved_sides": resolved_sides,
            "unresolved_sides": unresolved,
            "side_counts": mapped.get("side_counts") or {},
            "side_totals": mapped.get("side_totals") or {},
            "linked_subject_ids": list(subjects),
            "workers": mapped.get("workers", 1),
            "parallel": mapped.get("parallel", False),
            "map_batches_s": mapped.get("map_batches_s", 0.0),
            "batch_durations_s": mapped.get("batch_durations_s") or [],
            "map_stats": stats,
        },
    )


_PREDICATES = _list(_s(enum=sorted(ALLOWED_RELATIONS)))

TOOLS: dict[str, ToolSpec] = {spec.name: spec for spec in (
    ToolSpec(
        "find",
        "Look up ONE named entity to get its ID. text is a proper name, translated to English if needed; never a "
        "kind of thing such as 'university', 'researcher' or 'paper' (to rank all of a kind, use aggregate by "
        "that kind with no entity_ids). Set entity_type only when sure: a research idea may be a Method, Task, Dataset or Topic. "
        "Rows are the best matches, best first. Several researchers can share a name.",
        {"text": _s(), "entity_type": _s(enum=list(ENTITY_TYPES))}, ("text",), _find,
    ),
    ToolSpec(
        "aggregate",
        "Count papers over the COMPLETE matching set, grouped by 'by', ordered largest first: most/top, "
        "comparisons and breakdowns. metric: paper_count (publications), citations "
        "(received from papers in this corpus), share (each group's papers divided by: all papers of that year or "
        "venue for by=year/venue; the group's own papers for by=organization/researcher with a subject filter; "
        "otherwise all matching papers), share_growth or count_growth (change between up to after_year "
        "and after it, for by=organization with a subject filter; the split year goes in after_year, never in "
        "year filters; only_increased keeps rises only). Use year filters for ordinary date restrictions. entity_ids "
        "of the same kind as 'by' are the groups whose own papers are counted. A single organization ID here "
        "counts that organization's output. For partners by shared papers, use neighbors. "
        "IDs of other kinds restrict the papers. by=organization_year only for a year-by-year series. Without a venue filter both venues "
        "are counted together. by=sector or sector_year groups by affiliation sector (academia, industry, government, "
        "nonprofit), optionally by year. by=country_pair counts papers co-authored across each pair of countries. "
        "limit: how many top groups.",
        {"by": _s(enum=list(GROUPINGS)),
         "metric": _s(enum=["paper_count", "citations", "share", "share_growth", "count_growth"]),
         "entity_ids": _list(_s(), id=True), "filters": _FILTERS, "limit": _i(),
         "after_year": _i(), "only_increased": {"type": "boolean"},
         "min_post_total_papers": _i(), "min_post_subject_papers": _i()},
        ("by",), _aggregate,
    ),
    ToolSpec(
        "papers",
        "List papers matching all filters, with the total count of every match (its ids are every match). "
        "limit: how many to list, only when the question asks for a number of papers (default 50). "
        "sort: citations (inside the corpus) or recent.",
        {"sort": _s(enum=["citations", "recent"]), "limit": _i(), "filters": _FILTERS}, (), _papers,
    ),
    ToolSpec(
        "neighbors",
        "What is directly linked to an entity (or each of several). COLLABORATED_WITH ranks an organization's partners "
        "by shared papers. COAUTHORED_WITH does the same for researchers. Other predicates include AFFILIATED_WITH, "
        "APPLIED_TO (method to task), EVALUATED_ON (to dataset). limit caps displayed rows; ids keep the full returned set. "
        "target_labels limits the kind of neighbour. For a method, task or dataset, include_cooccurrence adds "
        "those appearing in the same papers. filters keep links whose papers match.",
        {"node_id": _list(_s(), id=True), "predicates": _PREDICATES,
         "target_labels": _list(_s(enum=list(ENTITY_TYPES))), "include_cooccurrence": {"type": "boolean"},
         "direction": _s(enum=["both", "outgoing", "incoming"]), "filters": _FILTERS, "limit": _i()},
        ("node_id",), _neighbors,
    ),
    ToolSpec(
        "path",
        "How two entities of any kinds are connected or related: one shortest chain of stored links, at most 4 "
        "steps, through papers and people.",
        {"source_id": _s(id=True), "target_id": _s(id=True), "max_len": _i()},
        ("source_id", "target_id"), _path,
    ),
    ToolSpec(
        "trend",
        "Yearly paper counts and shares, both venues together. subject_or_kind is a subject ID, or Method, Task, "
        "Topic or Dataset to list that kind. period [first, last] limits the years. trend_class: rising, "
        f"declining, emerging. sort_by: {', '.join(TREND_SORTS)}. measure chooses share or paper_count for the chart.",
        {"subject_or_kind": _s(), "period": _list(_i()), "trend_class": _s(enum=list(TREND_CLASSES)),
         "sort_by": _s(enum=list(TREND_SORTS)), "limit": _i(), "measure": _s(enum=["paper_count", "share"])},
        ("subject_or_kind",), _trend,
    ),
    ToolSpec(
        "profile",
        "Overview of one named entity: papers per year, topics, partners, cited papers and community.",
        {"entity_id": _s(id=True)}, ("entity_id",), _profile,
    ),
    ToolSpec(
        "series",
        "One row per entity per year, every year 2021-2025, for all the entities in ONE call. Share divides by all matching papers in that year. To limit the years use filters.year_min/year_max.",
        {"entity_ids": _list(_s(), id=True), "measure": _s(enum=["paper_count", "share"]),
         "filters": _FILTERS},
        ("entity_ids",), _series,
    ),
    ToolSpec(
        "rank",
        "Network measures, not publication counts. network: N1 researcher co-authorship, N2 organization "
        "collaboration, N3 paper citations, N4 all kinds together. measure: pagerank, betweenness, eigenvector, "
        "degree, strength. For whole-network centrality omit scope. With scope (a subject ID) "
        "measure lift or rca ranks who specializes in it.",
        {"network": _s(enum=["N1", "N2", "N3", "N4"]), "measure": _s(), "scope": _s(id=True),
         "entity_type": _s(enum=["Researcher", "Organization", "Paper", "Mixed"]), "limit": _i()},
        (), _rank,
    ),
    ToolSpec(
        "search_text",
        "Search abstracts and descriptions by meaning: what papers say about an idea that has no entity, or "
        "why/how questions about one subject. Returns example excerpts; it cannot count or rank.",
        {"query": _s()}, ("query",), _search_text,
    ),
    ToolSpec(
        "search_communities",
        "Findings from research community reports: themes across the collection, or for one subject. To compare two "
        "themes, put one in query and the other in compare_with (one call). Cannot count or rank. query is English.",
        {"query": _s(), "compare_with": _s()}, ("query",), _search_communities,
    ),
    ToolSpec(
        "community",
        "The research community an entity belongs to, or a community ID: its members.",
        {"node_or_community_id": _s(id=False), "network": _s(enum=["N1", "N2"])}, ("node_or_community_id",), _community,
    ),
    ToolSpec(
        "community_report",
        "The stored AI-written report of one community ID (from search_communities or community).",
        {"community_id": _s()}, ("community_id",), _community_report,
    ),
)}


def tool_call_schema() -> dict[str, Any]:
    """Compile the same tool vocabulary the executor validates into a llama.cpp grammar."""
    def closed(spec: dict[str, Any]) -> dict[str, Any]:
        out = {key: value for key, value in spec.items() if key != "id"}
        if spec.get("id") and out["type"] == "string":
            # With an open-ended prefix the decoder can keep generating prose without reaching the colon.
            out["pattern"] = (
                r"^(\$step[0-9]+(\.(ids|first_id|paper_ids))?(\[[0-9]+\])?|"
                rf"({_ID_KINDS}):[A-Za-z0-9_:.-]+)$"
            )
        if "items" in out:
            item = {**out["items"], **({"id": True} if spec.get("id") else {})}
            out["items"] = closed(item)
        if "anyOf" in out:
            out["anyOf"] = [closed(branch) for branch in out["anyOf"]]
        if "properties" in out:
            out["properties"] = {name: closed(value) for name, value in out["properties"].items()}
            out["additionalProperties"] = False
        return out

    def arguments(tool: ToolSpec) -> dict[str, Any]:
        schema = {"type": "object", "properties": tool.params, "required": list(tool.required)}
        if tool.name != "aggregate":
            return schema

        growth = {"share_growth", "count_growth"}
        ordinary = {name: spec for name, spec in tool.params.items() if name not in GROWTH_OPTION_KEYS}
        ordinary["metric"] = _s(enum=[metric for metric in tool.params["metric"]["enum"] if metric not in growth])
        return {"anyOf": [
            {**schema, "properties": ordinary},
            {
                **schema,
                "properties": {**tool.params, "metric": _s(enum=sorted(growth))},
                "required": [*tool.required, "metric", "after_year"],
            },
        ]}

    return {"anyOf": [
        closed({
            "type": "object",
            "properties": {"tool": {"type": "string", "const": tool.name}, "args": arguments(tool)},
            "required": ["tool", "args"],
        }) for tool in TOOLS.values()
    ]}


def _type_text(spec: dict[str, Any]) -> str:
    if spec["type"] == "array":
        return f"[{_type_text(spec['items'])}]"
    if spec["type"] == "object":
        return "filters"
    if "enum" in spec and len(spec["enum"]) <= 4:
        return "|".join(spec["enum"])
    if spec.get("id"):
        return "ID"
    return {"integer": "int", "boolean": "bool", "string": "text"}[spec["type"]]


def catalog_text() -> str:
    """The tools as the model reads them."""
    lines = []
    for spec in TOOLS.values():
        params = ", ".join(
            f"{name}{'*' if name in spec.required else ''}: {_type_text(item)}" for name, item in spec.params.items()
        )
        lines.append(f"- {spec.name}({params})\n  {spec.description}")
    filters = ", ".join(
        f"{k}: {_type_text(v)}" if k != "venue" else 'venue: ["AAAI" or "IJCAI"]'
        for k, v in _FILTER_PROPERTIES.items()
    )
    lines.append(
        f"filters is {{{filters}}}. Every filter given must hold; several IDs under one key mean any of them.\n"
        "- venue: AAAI or IJCAI. Without venue both are included; never find() a venue.\n"
        "- year_min/year_max: inclusive bounds. A single year needs BOTH set to it (IJCAI 2023 → year_min 2023, year_max 2023).\n"
        "- country: ISO 3166 two-letter codes of author affiliations (GB for the United Kingdom, US, CN, DE, JP); never find() a country.\n"
        "- sector: kind of affiliation: industry (companies, industry labs), academia (universities), government, "
        "nonprofit. Never find() a kind of organization.\n"
        "- organization_id/researcher_id: IDs from find. author_position first|last applies to them "
        "(e.g. papers whose first author is from that organization).\n"
        "- team_size: exact number of authors; team_size_min/team_size_max: at least/at most.\n"
        "- citing_direction='incoming': the result becomes the papers that cite the papers matched by the other filters "
        "(e.g. organization_id + incoming = papers citing that organization's work).\n"
        "- multi_country=true: authors' affiliations span 2 or more countries. co_sector: the paper has affiliations in "
        "every listed sector (e.g. academia and industry).\n"
        "- venue_compare=true with aggregate(by='venue'): counts and shares for both venues side by side.\n"
        "- *_id lists match any; *_all lists require all in the same paper (organization_all/researcher_all: papers "
        "they wrote together; list one ID per party, the main record when a name has several). query_text matches "
        "literal title text."
    )
    return "\n".join(lines)
