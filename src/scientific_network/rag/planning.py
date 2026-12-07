"""Check requested grouping axes and graph entities against the selected evidence."""
from __future__ import annotations

from typing import Any

from scientific_network.rag.catalog import ID_ARGUMENT_PATTERN, looks_like_id

DIMENSIONS = ("year", "venue", "sector")
_UNGROUPED = {"context", "findings", "report", "path", "community"}

INTENT_SCHEMA = {
    "type": "object",
    "properties": {
        "per": {"type": "array", "items": {"type": "string", "enum": list(DIMENSIONS)}, "maxItems": 3},
        "entities": {"type": "array", "items": {"type": "string", "pattern": ID_ARGUMENT_PATTERN}, "maxItems": 6},
    },
    "required": ["per", "entities"],
    "additionalProperties": False,
}


def _dimensions(step: dict[str, Any]) -> set[str]:
    chart = step.get("chart") or {}
    axes = set(step["args"].get("by", "").split("_")) | set(step.get("dims") or []) | {chart.get("x")}
    if chart.get("points") in {"papers_by_year", "share_by_year"} or any(
        row.get("papers_by_year") or row.get("share_by_year") for row in step["rows"]
    ):
        axes.add("year")
    return axes.intersection(DIMENSIONS)


def _ids(value: Any) -> set[str]:
    if isinstance(value, str):
        return {value} if looks_like_id(value) else set()
    if isinstance(value, dict):
        value = list(value.values())
    return set().union(*(_ids(item) for item in value)) if isinstance(value, list) else set()


def coverage(intent: dict, selected: list[dict], entities: set[str]) -> tuple[set[str], set[str]]:
    if not intent or not selected:
        return set(), set()
    groupable = [step for step in selected if step.get("result_kind") not in _UNGROUPED]
    axes = set().union(*(_dimensions(step) for step in groupable))
    missing_axes = set(intent.get("per") or []).intersection(DIMENSIONS) - axes if groupable else set()
    covered = set()
    if entities:
        for step in selected:
            covered |= _ids(step["args"])
            for row in step["rows"]:
                covered |= _ids([row.get(key) for key in ("id", "entity_id", "source", "target")])
    return missing_axes, entities - covered
