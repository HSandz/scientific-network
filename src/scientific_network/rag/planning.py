"""The planner's requested shape and the fields a selected result actually covers."""
from __future__ import annotations

from typing import Any

from scientific_network.rag.catalog import ENTITY_TYPES, ID_ARGUMENT_PATTERN, looks_like_id
from scientific_network.rag.tools import METRIC_LABELS, SECTORS

DIMENSIONS = ("year", "venue", "sector")
_KIND_BY_RESULT = {"paper_list": "paper", "context": "excerpt", "findings": "finding",
                   "community": "community", "report": "report", "path": "path"}
_METRIC_ALIASES = {"total_papers": "paper_count", "in_citations": "citations",
                   "in_corpus_citations": "citations", "papers_by_year": "paper_count", "share_by_year": "share"}


def _enum(*values: str) -> dict[str, Any]:
    return {"type": "string", "enum": list(values)}


def _array(items: dict[str, Any], maximum: int) -> dict[str, Any]:
    return {"type": "array", "items": items, "maxItems": maximum}


INTENT_SCHEMA = {
    "type": "object",
    "properties": {
        "rows": _enum("none", "total", "year", "sector", *(kind.lower() for kind in ENTITY_TYPES),
                      "excerpt", "finding", "community", "report", "path"),
        "measure": _enum("none", *(key for key in METRIC_LABELS if key not in _METRIC_ALIASES)),
        "group_by": _enum("none", *DIMENSIONS, "year_venue", "year_sector", "venue_sector", "year_venue_sector"),
        "entities": _array({"type": "string", "pattern": ID_ARGUMENT_PATTERN}, 6),
        "filters": {"type": "object", "additionalProperties": False, "properties": {
            "venue": _array(_enum("AAAI", "IJCAI"), 2),
            "year_min": {"type": "integer"}, "year_max": {"type": "integer"},
            "sector": _array(_enum(*SECTORS), len(SECTORS)),
        }},
    },
    "required": ["rows", "measure", "group_by"],
    "additionalProperties": False,
}


def _row_kinds(step: dict[str, Any]) -> set[str]:
    by = step["args"].get("by")
    kind = _KIND_BY_RESULT.get(step.get("result_kind"))
    if kind or by:
        kinds = {kind or by.split("_")[0]}
    else:
        kinds = {str(row.get("type") or row.get("label") or row.get("entity_type") or "").casefold()
                 for row in step["rows"]} - {""}
    if step.get("population_papers") is not None and step.get("metric") == "paper_count":
        kinds.add("total")
    if (step.get("result_kind") in {"trend", "series"} and
            len({row.get("id") for row in step["rows"]}) == 1 and "year" in _dimensions(step)):
        kinds.add("year")
    return kinds


def _dimensions(step: dict[str, Any]) -> set[str]:
    group = step["args"].get("by", "").split("_")
    chart = step.get("chart") or {}
    axes = set(group) | {chart.get("x")}
    if chart.get("points") in {"papers_by_year", "share_by_year"} or any(
        row.get("papers_by_year") or row.get("share_by_year") for row in step["rows"]
    ):
        axes.add("year")
    return axes.intersection(DIMENSIONS)


def _entities(value: Any) -> set[str]:
    if isinstance(value, str):
        return {value} if looks_like_id(value) else set()
    if isinstance(value, dict):
        value = list(value.values())
    return set().union(*(_entities(item) for item in value)) if isinstance(value, list) else set()


def coverage(intent: dict, selected: list[dict], steps: list[dict], entities: set[str]) -> list[str]:
    if not intent or not selected:
        return []
    rows, measure = intent.get("rows"), intent.get("measure")
    kinds = set().union(*(_row_kinds(step) for step in selected))
    axes = set().union(*(_dimensions(step) for step in selected))
    measures = set()
    for step in selected:
        chart = step.get("chart") or {}
        values = (step.get("metric"), chart.get("value"), chart.get("points"), chart.get("measure"))
        measures.update(_METRIC_ALIASES.get(key, key) for key in values if key)
    issues = []
    if rows not in (None, "none") and rows not in kinds:
        issues.append(f"Requested {rows} rows; selected results show {', '.join(sorted(kinds)) or 'no row kind'}.")
    if measure not in (None, "none") and measure not in measures:
        issues.append(f"Requested {measure}; selected results measure {', '.join(sorted(measures)) or 'nothing measurable'}.")
    for axis in sorted(set(intent.get("group_by", "none").split("_")).intersection(DIMENSIONS) - axes):
        issues.append(f"Selected results do not group by {axis}.")
    # Text retrieval grounds against excerpts, which do not carry subject IDs.
    if entities and rows not in {"excerpt", "finding", "report"}:
        relevant = {step["step"] for step in selected}
        covered = set()
        for step in reversed(steps):
            if step["step"] in relevant and step["tool"] != "find":
                relevant.update(step.get("depends_on") or [])
                covered |= _entities(step["args"])
                for row in step["rows"]:
                    covered |= _entities([row.get(key) for key in ("id", "entity_id", "source", "target")])
        if missing := entities - covered:
            issues.append(f"Selected results omit {', '.join(sorted(missing))}.")
    return issues
