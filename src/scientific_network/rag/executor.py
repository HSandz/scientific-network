"""Step-by-step plan executor: variable binding, dependency-aware failure handling and a hop-tagged union subgraph (spec §6.3).

A step that fails or finds nothing does not stop the plan. Steps that use its result are skipped,
independent steps still run, and what was found is kept. Each trace entry says which of these
happened in ``status``: ok, empty, unsupported, error or skipped.
"""

from __future__ import annotations

import inspect
import logging
import re
from typing import Any

from scientific_network.rag.tools import (
    GROUPINGS,
    GROWTH_OPTION_KEYS,
    PAPER_FILTER_KEYS,
    RAGToolset,
    ToolResult,
    UnsupportedRequest,
)

logger = logging.getLogger(__name__)

# "$step1.ids[1]" is the second entry of the first step's result (positions start at 0).
_REF_RE = re.compile(r"^\$step(\d+)(?:\.(\w+))?(?:\[(\d+)\])?$")
_REF_ATTRS = ("ids", "first_id", "paper_ids", "rows")
#: Keys a planner adds that change nothing about what is asked.
_HARMLESS_ARGS = frozenset({"purpose", "reason", "description", "explanation", "note", "rationale", "comment"})
_FILTER_ALIASES = frozenset({"year", "before_year", "venue_id", "cutoff_year"})
#: How many IDs, rows and evidence entries one trace entry carries.
TRACE_ROWS = 50
TRACE_IDS = 50
TRACE_EVIDENCE = 30


def referenced_steps(value: Any) -> set[int]:
    """The step numbers whose results ``value`` uses."""
    if isinstance(value, str):
        found = _REF_RE.match(value)
        return {int(found.group(1))} if found else set()
    if isinstance(value, (list, tuple)):
        return set().union(*(referenced_steps(v) for v in value)) if value else set()
    if isinstance(value, dict):
        return referenced_steps(list(value.values()))
    return set()


def _resolve_refs(value: Any, step_results: list[ToolResult | None]) -> Any:
    """Resolve '$stepK.ids', '$stepK.first_id', '$stepK.paper_ids' recursively inside step args."""
    if isinstance(value, str):
        found = _REF_RE.match(value)
        if not found:
            return value
        index, attr = int(found.group(1)) - 1, found.group(2) or "ids"
        if not 0 <= index < len(step_results) or step_results[index] is None or attr not in _REF_ATTRS:
            raise UnsupportedRequest(f"The plan refers to {value!r}, which is not an earlier result.")
        previous = step_results[index]
        position = None if found.group(3) is None else int(found.group(3))
        if attr == "first_id":
            return previous.ids[0] if previous.ids else ""
        values = list(getattr(previous, attr))
        if position is None:
            return values
        if position >= len(values):
            raise UnsupportedRequest(f"Step {index + 1} returned {len(values)} result(s), so there is no number {position + 1}.")
        return values[position]
    if isinstance(value, list):
        resolved: list[Any] = []
        for item in value:
            inner = _resolve_refs(item, step_results)
            # ["$step1.first_id", "organization:x"] and ["$step1.ids"] both mean a flat list of IDs.
            resolved.extend(inner) if isinstance(inner, list) and isinstance(item, str) else resolved.append(inner)
        return resolved
    if isinstance(value, dict):
        return {k: _resolve_refs(v, step_results) for k, v in value.items()}
    return value


def _is_found_set(raw: Any, results: list[ToolResult | None]) -> bool:
    """Whether ``raw`` is the whole result of a relationship search, such as all collaborators."""
    values = raw if isinstance(raw, list) else [raw]
    if len(values) != 1 or not isinstance(values[0], str):
        return False
    found = _REF_RE.match(values[0])
    if not found or found.group(3) is not None or found.group(2) not in (None, "ids"):
        return False
    index = int(found.group(1)) - 1
    return 0 <= index < len(results) and results[index] is not None and results[index].result_kind == "neighborhood"


def _extract_id(val: Any) -> Any:
    if isinstance(val, dict) and "id" in val:
        return val["id"]
    if isinstance(val, list):
        return [_extract_id(x) for x in val]
    return val


def _rename(args: dict[str, Any], target: str, *aliases: str) -> None:
    for alias in aliases:
        if alias in args and target not in args:
            args[target] = args.pop(alias)


def _gather_filters(args: dict[str, Any], keys: frozenset[str]) -> dict[str, Any]:
    """Move filter keys written beside ``filters`` into it."""
    filters = args.pop("filters", None) or {}
    if not isinstance(filters, dict):
        raise UnsupportedRequest("filters must be an object.")
    filters = dict(filters)
    for key in list(args):
        if key in keys and key not in filters:
            filters[key] = args.pop(key)
    _rename(filters, "after_year", "cutoff_year")
    return {k: v for k, v in filters.items() if v is not None and v != ""}


def _coerce_tool_args(tool_name: str, raw_args: dict[str, Any]) -> dict[str, Any]:
    """Map the planner's argument names onto the tool signature.

    An argument the tool cannot honour is an error: dropping it would answer a different question.
    """
    if tool_name not in RAGToolset.TOOL_NAMES:
        raise UnsupportedRequest(f"Unknown tool {tool_name!r}.")
    fn = getattr(RAGToolset, tool_name)
    params = set(inspect.signature(fn).parameters) - {"self"}
    args = {k: v for k, v in raw_args.items() if v is not None and v != "" and k not in _HARMLESS_ARGS}
    filter_keys = frozenset(PAPER_FILTER_KEYS | _FILTER_ALIASES)

    if tool_name == "find":
        _rename(args, "entity_type", "type", "label")
        _rename(args, "text", "query", "name", "term", "mention", "entity")
        args.setdefault("entity_type", None)
        args.setdefault("text", "")

    elif tool_name == "neighbors":
        _rename(args, "node_id", "id", "entity_id", "ids", "node_ids", "source_id")
        if "node_id" in args:
            args["node_id"] = _extract_id(args["node_id"])
        neighbor_keys = frozenset(filter_keys | {"target_labels", "direction", "min_support", "include_cooccurrence",
                                                 "min_cooccurrence_papers"})
        filters = _gather_filters(args, neighbor_keys)
        _rename(filters, "target_labels", "target_label")
        if isinstance(filters.get("target_labels"), str):
            filters["target_labels"] = [filters["target_labels"]]
        if "predicates" in filters and "predicates" not in args:
            args["predicates"] = filters.pop("predicates")
        if isinstance(args.get("predicates"), str):
            args["predicates"] = [args["predicates"]]
        if "Dataset" in set(filters.get("target_labels") or []) and args.get("predicates") == ["APPLIED_TO"]:
            args.pop("predicates")
        if filters:
            args["filters"] = filters

    elif tool_name == "path":
        _rename(args, "source_id", "a", "source", "from")
        _rename(args, "target_id", "b", "target", "to")
        for key in ("source_id", "target_id"):
            value = _extract_id(args.get(key))
            if isinstance(value, list):
                value = value[0] if value else ""
            args[key] = value or ""
        args.pop("limit", None)

    elif tool_name == "papers":
        filters = _gather_filters(args, filter_keys | {"after_year"})
        _rename(args, "sort", "sort_by", "order", "order_by")
        args["filters"] = filters

    elif tool_name == "aggregate":
        _rename(args, "entity_ids", "entity_set", "ids", "entity_id")
        ids = args.get("entity_ids")
        args["entity_ids"] = _extract_id([ids] if isinstance(ids, str) else list(ids or []))
        _rename(args, "by", "group_by", "grouping")
        if "by" in args and str(args["by"]).endswith("s") and str(args["by"])[:-1] in GROUPINGS:
            args["by"] = str(args["by"])[:-1]
        filters = _gather_filters(args, filter_keys | set(GROWTH_OPTION_KEYS))
        if filters:
            args["filters"] = filters

    elif tool_name == "rank":
        _rename(args, "scope", "subject", "subject_id", "topic", "topic_id", "method_id", "task_id", "dataset_id")
        _rename(args, "measure", "metric", "sort_by")
        _rename(args, "entity_type", "target", "label", "target_label")

    elif tool_name == "community":
        _rename(args, "node_or_community_id", "id", "community_id", "cid", "entity_id", "topic_id")
        args.setdefault("node_or_community_id", "")

    elif tool_name == "community_report":
        _rename(args, "cid", "community_id", "id")

    elif tool_name == "trend":
        _rename(args, "subject_or_kind", "subject", "subject_id", "entity_type", "kind", "topic")
        _rename(args, "sort_by", "metric", "order_by", "measure")
        args.setdefault("subject_or_kind", "Method")

    # A row limit on a tool without one changes nothing that was asked.
    if "limit" not in params:
        args.pop("limit", None)
    unknown = sorted(set(args) - params)
    if unknown:
        raise UnsupportedRequest(f"{tool_name} cannot apply {', '.join(unknown)}.")
    return args


_FLT_KEY_TO_LABEL = {
    "method_id": "Method",
    "task_id": "Task",
    "dataset_id": "Dataset",
    "topic_id": "Topic",
    "organization_id": "Organization",
    "researcher_id": "Researcher",
}
_LABEL_TO_FLT_KEY = {v: k for k, v in _FLT_KEY_TO_LABEL.items()}


class AmbiguousEntity(UnsupportedRequest):
    def __init__(self, mention: str, candidates: list[dict[str, Any]]) -> None:
        super().__init__(f"Several researchers match {mention!r}; choose one.")
        self.mention = mention
        self.candidates = candidates


def _resolve_one_id(raw: str, expected_label: str | None, toolset: RAGToolset) -> tuple[str, str]:
    """A name the planner wrote instead of an ID, resolved to an ID and its label. Never a guess."""
    found = toolset.find(expected_label, raw, limit=8)
    if found.empty and expected_label is not None:
        found = toolset.find(None, raw, limit=8)
    if found.ambiguous:
        raise AmbiguousEntity(raw, found.rows)
    if found.empty:
        raise UnsupportedRequest(f"Nothing in the graph is named {raw!r}.")
    best = found.rows[0]
    return str(best["id"]), str(best.get("label") or "")


def _is_name(value: Any) -> bool:
    return isinstance(value, str) and bool(value) and ":" not in value and not value.startswith("$step")


def _resolve_unlinked_ids(tool_name: str, call_args: dict[str, Any], toolset: RAGToolset) -> dict[str, Any]:
    """Resolve raw text strings emitted by the planner when an entity wasn't linked upfront."""
    args = dict(call_args)
    for key in ("node_id", "source_id", "target_id"):
        if _is_name(args.get(key)):
            args[key] = _resolve_one_id(args[key], None, toolset)[0]
    for key in ("node_id", "entity_ids"):
        if isinstance(args.get(key), list):
            args[key] = [_resolve_one_id(v, None, toolset)[0] if _is_name(v) else v for v in args[key]]
    if isinstance(args.get("filters"), dict):
        filters: dict[str, Any] = {}
        for key, value in args["filters"].items():
            expected = _FLT_KEY_TO_LABEL.get(key)
            if expected and _is_name(value):
                node_id, label = _resolve_one_id(value, expected, toolset)
                filters[_LABEL_TO_FLT_KEY.get(label, key)] = node_id
            elif expected and isinstance(value, list):
                filters[key] = [_resolve_one_id(v, expected, toolset)[0] if _is_name(v) else v for v in value]
            else:
                filters[key] = value
        args["filters"] = filters
    return args


def _norm_name(value: Any) -> str:
    words = re.sub(r"[-_]+", " ", str(value or "").lower()).split()
    return " ".join(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in words)


def _build_alt_lookup(linked: list[dict[str, Any]] | None) -> dict[str, list[dict[str, Any]]]:
    """For each linked entity, the other graph nodes that carry the same name.

    A retry may switch to the same word filed under another kind ("clustering" the method for
    "clustering" the task). It never switches to something with a different name, which would
    answer a different question.
    """
    alternatives: dict[str, list[dict[str, Any]]] = {}
    for item in linked or []:
        chosen = item.get("id")
        wanted = {_norm_name(item.get("name")), _norm_name(item.get("text"))} - {""}
        same_name = [
            a for a in (item.get("alternatives") or [])
            if isinstance(a, dict) and a.get("id") and a.get("id") != chosen
            and a.get("label") in ("Method", "Task", "Dataset", "Topic")
            and _norm_name(a.get("name")) in wanted
        ]
        if chosen and same_name:
            alternatives[str(chosen)] = same_name
    return alternatives


def _substitute_alt_in_args(
    call_args: dict[str, Any],
    alt_lookup: dict[str, list[dict[str, Any]]],
    tried_ids: set[str],
) -> tuple[dict[str, Any], str, dict[str, Any]] | None:
    """Replace one entity ID in ``call_args`` with its next untried same-name candidate."""
    new_args = dict(call_args)

    def _pick(old_id: str) -> dict[str, Any] | None:
        return next((a for a in alt_lookup.get(old_id, []) if str(a["id"]) not in tried_ids), None)

    for key in ("node_id", "scope", "source_id", "target_id"):
        val = new_args.get(key)
        if isinstance(val, str) and val in alt_lookup:
            alt = _pick(val)
            if alt is not None:
                new_args[key] = str(alt["id"])
                return new_args, val, alt

    if isinstance(new_args.get("entity_ids"), list):
        for idx, val in enumerate(new_args["entity_ids"]):
            if isinstance(val, str) and val in alt_lookup:
                alt = _pick(val)
                if alt is not None:
                    updated = list(new_args["entity_ids"])
                    updated[idx] = str(alt["id"])
                    new_args["entity_ids"] = updated
                    return new_args, val, alt

    if isinstance(new_args.get("filters"), dict):
        flt = dict(new_args["filters"])
        for fk, fv in list(flt.items()):
            if fk in _FLT_KEY_TO_LABEL and isinstance(fv, str) and fv in alt_lookup:
                alt = _pick(fv)
                if alt is not None:
                    del flt[fk]
                    flt[_LABEL_TO_FLT_KEY.get(str(alt.get("label") or ""), fk)] = str(alt["id"])
                    new_args["filters"] = flt
                    return new_args, fv, alt
    return None


def _display_args(args: dict[str, Any]) -> dict[str, Any]:
    """Arguments as the trace shows them: long ID lists from earlier steps are summarised."""
    def shorten(value: Any) -> Any:
        if isinstance(value, list) and len(value) > TRACE_IDS:
            return value[:TRACE_IDS]
        if isinstance(value, dict):
            return {k: shorten(v) for k, v in value.items()}
        return value
    shown = {k: shorten(v) for k, v in args.items()}
    for key, value in args.items():
        if isinstance(value, list) and len(value) > TRACE_IDS:
            shown[f"{key}_count"] = len(value)
    return shown


def _failed_entry(step_idx: int, step: dict[str, Any], args: dict[str, Any], status: str, note: str) -> dict[str, Any]:
    return {
        "step": step_idx,
        "tool": step.get("tool"),
        "purpose": step.get("purpose", ""),
        "args": _display_args(args),
        "status": status,
        "empty": True,
        "row_count": 0,
        "rows": [],
        "source_kind": "error" if status == "error" else status,
        "note": note,
        "paper_ids": [],
        "evidence_ids": [],
        "result_kind": "",
        "depends_on": sorted(referenced_steps(step.get("args") or {})),
    }


def _step_entry(step_idx: int, step: dict[str, Any], args: dict[str, Any], res: ToolResult, note: str) -> dict[str, Any]:
    return {
        "step": step_idx,
        "tool": step.get("tool"),
        "purpose": step.get("purpose", ""),
        "args": _display_args(args),
        "status": "empty" if res.empty else "ok",
        "empty": res.empty,
        "row_count": len(res.rows),
        "rows": res.rows[:TRACE_ROWS],
        "source_kind": res.source_kind,
        "note": note,
        "paper_ids": res.paper_ids[:TRACE_EVIDENCE],
        "evidence_ids": res.evidence_ids[:TRACE_EVIDENCE],
        "result_kind": res.result_kind,
        "metric": res.metric,
        "metric_label": res.metric_label,
        "total_count": res.total_count,
        "population_papers": res.population_papers,
        "basis": res.basis,
        "caveats": res.caveats,
        "context_rows": res.context_rows,
        "depends_on": sorted(referenced_steps(step.get("args") or {})),
    }


_SUPPORTING_ROLES = frozenset({"connector", "evidence"})


def _merge_node(union: dict[str, dict[str, Any]], node: dict[str, Any], step: int) -> None:
    """One node per ID, in the role it plays for the latest result.

    A later step's role replaces an earlier one (a leading organization becomes the anchor of
    the paper search that follows), except that a supporting appearance does not demote it.
    """
    known = union.get(node["id"])
    if known is None:
        union[node["id"]] = {**node, "hop": step, **({"role_step": step} if node.get("role") else {})}
        return
    role = node.get("role")
    if role is None or (role in _SUPPORTING_ROLES and known.get("role") not in (None, *_SUPPORTING_ROLES)):
        return
    kept = {k: v for k, v in known.items() if k not in ("role", "rank", "value")}
    union[node["id"]] = {**kept, **node, "hop": known["hop"], "role_step": step}


def iter_execute_plan(
    steps: list[str] | list[dict[str, Any]],
    toolset: RAGToolset,
    *,
    linked: list[dict[str, Any]] | None = None,
):
    """Run 1-4 steps in order, yielding the trace after each one."""
    results: list[ToolResult | None] = []
    trace_steps: list[dict[str, Any]] = []
    union_nodes: dict[str, dict[str, Any]] = {}
    union_edges: dict[str, dict[str, Any]] = {}
    paper_ids: list[str] = []
    evidence_ids: list[str] = []
    ambiguity: dict[str, Any] | None = None
    alt_lookup = _build_alt_lookup(linked)
    tried_ids: set[str] = set()

    for step_idx, step in enumerate(steps, start=1):
        tool_name = step["tool"]
        raw_args = step.get("args") or {}
        needed = referenced_steps(raw_args)
        broken = sorted(k for k in needed if 0 < k < step_idx and (results[k - 1] is None or results[k - 1].empty))
        res: ToolResult | None = None
        call_args: dict[str, Any] = dict(raw_args)
        entry: dict[str, Any] | None = None

        if broken:
            entry = _failed_entry(
                step_idx, step, call_args, "skipped",
                f"Not run: it uses the result of step {', '.join(map(str, broken))}, which found nothing.",
            )
        else:
            # A name two researchers share must be chosen before anything uses it.
            unresolved = next(
                (results[k - 1] for k in sorted(needed) if 0 < k < step_idx and results[k - 1].ambiguous), None
            )
            try:
                if unresolved is not None:
                    raise AmbiguousEntity(str(unresolved.args.get("text") or ""), unresolved.rows)
                call_args = _coerce_tool_args(tool_name, _resolve_refs(raw_args, results))
                if tool_name == "aggregate" and _is_found_set(raw_args.get("entity_ids"), results):
                    call_args["found_set"] = True
                call_args = _resolve_unlinked_ids(tool_name, call_args, toolset)
                res = toolset.call(tool_name, **call_args)
            except AmbiguousEntity as exc:
                ambiguity = ambiguity or {"mention": exc.mention, "entity_type": "Researcher", "candidates": exc.candidates}
                entry = _failed_entry(step_idx, step, call_args, "skipped", str(exc))
            except UnsupportedRequest as exc:
                entry = _failed_entry(step_idx, step, call_args, "unsupported", str(exc))
            except Exception:
                # The detail goes to the server log only; it may hold queries, paths or hosts.
                logger.exception("Tool %s failed at step %d", tool_name, step_idx)
                entry = _failed_entry(step_idx, step, call_args, "error", "This query failed to run.")

        retry_info: dict[str, Any] | None = None
        if res is not None and res.empty and alt_lookup:
            substitute = _substitute_alt_in_args(call_args, alt_lookup, tried_ids)
            if substitute is not None:
                retry_args, old_id, alt = substitute
                tried_ids.update({old_id, str(alt["id"])})
                try:
                    retried = toolset.call(tool_name, **retry_args)
                except Exception:
                    logger.exception("Retry of tool %s failed at step %d", tool_name, step_idx)
                    retried = None
                succeeded = retried is not None and not retried.empty
                retry_info = {
                    "from_id": old_id, "to_id": str(alt["id"]), "to_label": alt.get("label"),
                    "to_name": alt.get("name"), "succeeded": succeeded,
                }
                if succeeded:
                    call_args, res = retry_args, retried
                    res.caveats = [
                        *res.caveats,
                        f"Nothing matched the first reading, so this uses the {alt.get('label')} named {alt.get('name')!r}.",
                    ]

        results.append(res)
        if res is not None:
            for node in res.subgraph_nodes:
                _merge_node(union_nodes, node, step_idx)
            for edge in res.subgraph_edges:
                union_edges.setdefault(edge["edge_id"], {**edge, "hop": step_idx})
            paper_ids.extend(res.paper_ids)
            evidence_ids.extend(res.evidence_ids)
            note = res.note
            if retry_info is not None:
                outcome = "matched" if retry_info["succeeded"] else "still empty"
                note = (
                    f"{note} (Initial candidate {retry_info['from_id']} returned empty; retried once with "
                    f"{retry_info['to_label']} {retry_info['to_name']!r} [{retry_info['to_id']}] -> {outcome}.)"
                ).strip()
            entry = _step_entry(step_idx, step, call_args, res, note)
        if retry_info is not None:
            entry["retry"] = retry_info
        trace_steps.append(entry)

        done = step_idx == len(steps)
        stopped_reason, stopped_at = _outcome(trace_steps) if done else (None, None)
        yield {
            "step": entry,
            "steps": list(trace_steps),
            "stopped_reason": stopped_reason,
            "stopped_at_step": stopped_at,
            "ambiguity": ambiguity,
            "subgraph_nodes": list(union_nodes.values()),
            "subgraph_edges": list(union_edges.values()),
            "paper_ids": list(dict.fromkeys(paper_ids))[:60],
            "evidence_ids": list(dict.fromkeys(evidence_ids))[:60],
        }


def _outcome(trace_steps: list[dict[str, Any]]) -> tuple[str | None, int | None]:
    """Why the plan as a whole fell short, and the first step that did."""
    first_failed = next((s for s in trace_steps if s["status"] != "ok"), None)
    if first_failed is None:
        return None, None
    if any(s["status"] == "ok" and s.get("result_kind") != "entity" for s in trace_steps):
        return "partial", first_failed["step"]
    status = first_failed["status"]
    return {"empty": "empty_step", "unsupported": "unsupported", "error": "tool_error"}.get(status, "empty_step"), first_failed["step"]


def execute_plan(
    steps: list[str] | list[dict[str, Any]],
    toolset: RAGToolset,
    *,
    linked: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Execute 1-4 steps, keeping every result that could be computed."""
    final_state: dict[str, Any] = {
        "steps": [], "stopped_reason": None, "stopped_at_step": None, "ambiguity": None,
        "subgraph_nodes": [], "subgraph_edges": [], "paper_ids": [], "evidence_ids": [],
    }
    for state in iter_execute_plan(steps, toolset, linked=linked):
        final_state = {k: v for k, v in state.items() if k != "step"}
    return final_state
