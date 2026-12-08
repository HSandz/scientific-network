"""Deterministic plan-execution renderer and LLM self-check."""

from __future__ import annotations

from typing import Any

from scientific_network.rag.countries import COUNTRY_NAMES

SELF_CHECK_PROMPT_VERSION = "ask-self-check-v1"

SELF_CHECK_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["answers_question", "problem"],
    "additionalProperties": False,
    "properties": {
        "answers_question": {"type": "boolean"},
        "problem": {"type": "string", "maxLength": 300},
    },
}

_SELF_CHECK_SYSTEM = (
    "You verify whether executed database queries missed or contradicted any explicit restriction in the user's question.\n"
    "Compare the Question against the Executed Summary.\n"
    "Return answers_question=false ONLY when an explicit restriction in the Question is missing, dropped, or contradicted:\n"
    "- Single year (e.g. '2023', 'IJCAI 23'): year_min AND year_max must both be 2023. "
    "An open bound like '2023..2025 (OPEN upper bound)' or 'years: unrestricted' is WRONG for a single-year question.\n"
    "- Named organization, researcher, venue, country, or sector: must appear in the applied filters/entities, "
    "never 'NO organization/researcher/country/sector filter' when one was asked for.\n"
    "- Author position (first/lead vs last/senior), team size (exact, min, max), citing direction (incoming/who cites), "
    "multi-country, co-sector (both academia and industry), or venue comparison: must show as APPLIED when asked.\n"
    "If all requested filters are APPLIED, return answers_question=true with problem=''. "
    "Do NOT reject a query just because it groups by organization/country/year (total matching papers gives the exact count) "
    "or because venue/years are unrestricted when the user did not restrict them.\n"
    "Return JSON {\"answers_question\": true/false, \"problem\": \"...\"}."
)


def _name_for(entity_id: str, names: dict[str, dict[str, str]]) -> str:
    info = names.get(entity_id)
    if info and info.get("name"):
        return f"{info['name']} ({entity_id})"
    return entity_id


def _render_filters(args: dict[str, Any], names: dict[str, dict[str, str]]) -> list[str]:
    flt = args.get("filters") or {}
    parts: list[str] = []
    for key in ("organization_id", "researcher_id", "topic_id", "method_id", "task_id", "dataset_id"):
        if key in flt:
            vals = flt[key] if isinstance(flt[key], list) else [flt[key]]
            parts.append(f"{key}=[{', '.join(_name_for(str(v), names) for v in vals)}]")
    for key in ("topic_all", "method_all", "task_all", "dataset_all"):
        if key in flt:
            vals = flt[key] if isinstance(flt[key], list) else [flt[key]]
            parts.append(f"{key}=[{', '.join(_name_for(str(v), names) for v in vals)}]")
    if "country" in flt:
        vals = flt["country"] if isinstance(flt["country"], list) else [flt["country"]]
        parts.append("country=[" + ", ".join(f"{COUNTRY_NAMES.get(c, c)} ({c})" for c in vals) + "]")
    if "sector" in flt:
        parts.append(f"sector={flt['sector']}")
    if "co_sector" in flt:
        parts.append(f"co_sector={flt['co_sector']} (both required on same paper)")
    if "venue" in flt:
        parts.append(f"venue={flt['venue']}")
    else:
        parts.append("venue: unrestricted (both AAAI and IJCAI)")
    ymin, ymax = flt.get("year_min"), flt.get("year_max")
    if ymin is not None and ymax is not None:
        parts.append(f"years={ymin}" if ymin == ymax else f"years={ymin}..{ymax}")
    elif ymin is not None:
        parts.append(f"years={ymin}..2025 (OPEN upper bound: includes all years >= {ymin})")
    elif ymax is not None:
        parts.append(f"years=2021..{ymax} (OPEN lower bound: includes all years <= {ymax})")
    elif isinstance(args.get("years"), (list, tuple)) and len(args["years"]) == 2:
        parts.append(f"years={args['years'][0]}..{args['years'][1]}")
    elif isinstance(args.get("period"), (list, tuple)) and len(args["period"]) == 2:
        parts.append(f"period={args['period'][0]}..{args['period'][1]}")
    else:
        parts.append("years: unrestricted (all corpus years 2021..2025)")
    if "author_position" in flt:
        parts.append(f"author-position filter APPLIED ({flt['author_position']} author)")
    if "team_size" in flt:
        parts.append(f"author-count filter APPLIED (exactly {flt['team_size']} authors per paper)")
    if "team_size_min" in flt:
        parts.append(f"author-count filter APPLIED (at least {flt['team_size_min']} authors per paper)")
    if "team_size_max" in flt:
        parts.append(f"author-count filter APPLIED (at most {flt['team_size_max']} authors per paper)")
    if flt.get("citing_direction"):
        parts.append("citing-direction filter APPLIED (incoming papers that cite the matched papers)")
    if flt.get("multi_country"):
        parts.append("multi-country filter APPLIED (requires >= 2 distinct countries per paper)")
    if "co_sector" in flt:
        parts.append(f"co-sector filter APPLIED (requires BOTH {' and '.join(flt['co_sector'])} on each paper)")
    if flt.get("venue_compare"):
        parts.append("venue comparison APPLIED (AAAI vs IJCAI counts AND shares in one step)")
    if "query_text" in flt:
        parts.append(f"query_text={flt['query_text']!r}")
    has_entity_or_pop_filter = (
        any(k in flt for k in (
            "organization_id", "researcher_id", "country", "sector", "co_sector", "multi_country",
            "team_size", "team_size_min", "team_size_max", "topic_id", "method_id", "task_id", "dataset_id",
        ))
        or bool(args.get("entity_ids"))
        or bool(args.get("node_id"))
    )
    if not has_entity_or_pop_filter or (flt.get("author_position") and not flt.get("organization_id") and not flt.get("researcher_id")):
        parts.append("NO organization/researcher/country/sector filter (whole collection)")
    return parts


def render_executed_plan(steps: list[dict[str, Any]], names: dict[str, dict[str, str]]) -> str:
    """Render executed non-lookup steps in plain language for the LLM self-check."""
    lines: list[str] = []
    for step in steps:
        if step.get("tool") == "find":
            continue
        args = step.get("args") or {}
        tool = step.get("tool", "")
        header = f"Step {step.get('step')}: {tool}"
        if "by" in args:
            header += f" (grouped by {args['by']}, metric={args.get('metric', 'paper_count')})"
        if args.get("entity_ids"):
            eids = [_name_for(str(e), names) for e in args["entity_ids"][:5]]
            suffix = f" (+{len(args['entity_ids']) - 5} more)" if len(args["entity_ids"]) > 5 else ""
            header += f" on entities=[{', '.join(eids)}{suffix}]"
        if args.get("node_id"):
            nids = [_name_for(str(e), names) for e in args["node_id"][:5]]
            header += f" on node=[{', '.join(nids)}]"
        if args.get("query"):
            header += f" query={args['query']!r}"
        lines.append(header)
        lines.append("  Filters: " + "; ".join(_render_filters(args, names)))
        pop = step.get("population_papers")
        rc = step.get("row_count", len(step.get("rows") or []))
        lines.append(f"  Result: status={step.get('status')}, kind={step.get('result_kind')}, total matching papers={pop} (exact count matching all applied filters), rows={rc}")
        top_rows = (step.get("rows") or [])[:3]
        if top_rows:
            preview = ", ".join(
                f"{r.get('name') or r.get('id') or r.get('year')}={r.get('paper_count', r.get('total_papers', ''))}"
                for r in top_rows
            )
            lines.append(f"  Top rows: {preview}")
    return "\n".join(lines)


def run_self_check(question: str, executed_summary: str, llm: Any) -> dict[str, Any]:
    """Ask the LLM whether the executed queries match every constraint in ``question``."""
    user = f"Question: {question}\n\nExecuted Summary:\n{executed_summary}"
    resp = llm.complete(
        prompt_version=SELF_CHECK_PROMPT_VERSION,
        system=_SELF_CHECK_SYSTEM,
        user=user,
        schema=SELF_CHECK_SCHEMA,
        schema_name="self_check",
        max_tokens=200,
    )
    parsed = resp.parsed or {}
    ok = bool(parsed.get("answers_question", True))
    problem = " ".join(str(parsed.get("problem") or "").split())[:300]
    return {"answers_question": ok, "problem": "" if ok else problem}
