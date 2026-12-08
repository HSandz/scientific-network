"""Check a planner's requested scope against the actual answer evidence."""
from typing import Any

from scientific_network.rag.tools import CORPUS_YEARS, SECTORS, UnsupportedRequest, normalize_filters

UNSUPPORTED = {
    "author_position": "an author position such as first author or last author",
    "team_size": "team size (the number of authors on a paper)",
    "citing_direction": "citing direction to identify incoming citing papers",
    "multi_country": "a multi-country condition on a paper",
}
KINDS = ("paper", "researcher", "organization", "country", "country_pair", "topic", "method", "task",
         "dataset", "venue", "sector")

SCOPE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "kind": {"type": "string", "enum": list(KINDS)},
        "venue": {"type": "array", "items": {"type": "string", "enum": ["AAAI", "IJCAI"]}},
        "country": {"type": "array", "items": {"type": "string", "pattern": "^[A-Z][A-Z]$"}},
        "sector": {"type": "array", "items": {"type": "string", "enum": list(SECTORS)}},
        "year_min": {"type": "integer"},
        "year_max": {"type": "integer"},
        "unsupported": {"type": "array", "items": {"type": "string", "enum": list(UNSUPPORTED)}},
    },
}
SCOPE_INSTRUCTION = (
    "In the first reply put 'scope' after the calls: the conditions actually requested, {} if none. "
    "Use kind for an explicitly requested ranking or list's entity type, not the entity being filtered "
    "or what a count counts. Set venue, country (ISO codes), sector, year_min and year_max only for "
    "requested filters. Companies mean sector industry. Use unsupported for author_position, team_size, "
    "citing_direction (requests for the citing papers, not ordinary citation counts), or multi_country "
    "(filtering papers by multiple affiliations' countries, not counting country pairs). Record these "
    "even if no tool supports them. Do not run an unconstrained substitute. "
    "Copy the two-letter code into filters.country. A country is not an organization and "
    "already-linked country names need no find. Use aggregate by year for a country paper "
    "count or country_year for annual country counts.\n"
)


def _applied(result) -> dict:
    filters = result.args.get("filters") or {}
    try:
        filters = normalize_filters({k: filters[k] for k in ("venue", "country", "sector", "year_min", "year_max")
                                     if k in filters})
    except UnsupportedRequest:
        return {}
    years = result.args.get("period") if result.tool == "trend" else None
    if isinstance(years, (tuple, list)) and len(years) == 2:
        filters.update(year_min=int(years[0]), year_max=int(years[1]))
    return filters


def _has_kind(result, kind: str) -> bool:
    if kind == "paper":
        return result.result_kind == "paper_list"
    grouping = str(result.args.get("by") or "").removesuffix("_year")
    if result.tool == "aggregate" and grouping == kind:
        return True
    row_types = {str(row.get("type") or row.get("label") or "").lower() for row in result.rows}
    if result.result_kind == "neighborhood":
        row_types |= {str(row.get("neighbor_label") or "").lower() for row in result.rows}
    return bool(row_types) and kind in row_types


def uncovered(scope: dict, results: list) -> list[str]:
    if not scope:
        return []
    missing = []
    supported = [r for r in results if r is not None and r.tool != "find"]
    if kind := scope.get("kind"):
        if not supported or not any(_has_kind(result, kind) for result in supported):
            missing.append(f"return {kind.replace('_', ' ')} results")
    scopes = [_applied(r) for r in supported]
    for key in ("country", "sector"):
        if requested := scope.get(key):
            if not scopes or any(set(f.get(key, [])) != set(requested) for f in scopes):
                missing.append(f"restrict by {key} ({', '.join(requested)})")
    if venues := scope.get("venue"):
        expected = {f"venue:{venue.lower()}" for venue in venues}
        actual = set().union(*({f["venue"]} if f.get("venue") else {"venue:aaai", "venue:ijcai"} for f in scopes))
        if not scopes or actual != expected:
            missing.append(f"restrict to {', '.join(venues)}")
    for key, bound in zip(("year_min", "year_max"), CORPUS_YEARS, strict=True):
        if key in scope and (not scopes or any(f.get(key, bound) != scope[key] for f in scopes)):
            missing.append(f"apply {key} {scope[key]}")
    return missing
