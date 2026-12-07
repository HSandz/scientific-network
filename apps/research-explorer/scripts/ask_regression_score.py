"""Structural checks of Ask replay artifacts. This module does not grade prose."""
from collections import Counter, defaultdict
from math import ceil
from statistics import median

from scientific_network.rag.catalog import _FILTER_PROPERTIES, TOOLS, id_arguments
from scientific_network.rag.tools import ALLOWED_LABELS, CORPUS_YEARS, PAPER_FILTER_KEYS

OUTCOME_ALIASES = {
    "clarification": "clarify", "declined": "decline", "out_of_scope": "decline",
    "chat": "chat_reply",
}
ROW_KINDS = {
    "context": "excerpt", "findings": "finding", "report": "report",
    "paper_list": "paper",
}
DIMENSION_FIELDS = {
    "year": {"year", "years", "papers_by_year", "share_by_year"},
    "venue": {"venue", "venue_id"}, "sector": {"sector"},
}
MEASURE_ALIASES = {
    "in_citations": "citations", "papers_by_year": "paper_count",
    "share_by_year": "share", "total_papers": "paper_count",
}


ROW_KIND_VOCABULARY = {label.casefold() for label in ALLOWED_LABELS} | set(ROW_KINDS.values()) | {
    "community", "sector", "total", "year",
}
PENDING_VOCABULARY: dict[str, set[str]] = {}
CHECKED_VOCABULARIES = {
    "filters": set(_FILTER_PROPERTIES) | PAPER_FILTER_KEYS,
    "dims": set(DIMENSION_FIELDS),
    "row_kind": ROW_KIND_VOCABULARY,
    "result_kind": set(ROW_KINDS) | {"community", "entity", "neighborhood", "path", "ranking",
                                    "comparison", "series", "trend", "growth", "profile"},
}


def scorability(cases):
    """Count unsupported and planned expectation keys without exposing any case."""
    unknown, pending = Counter(), Counter()
    for case in cases:
        for field, vocabulary in CHECKED_VOCABULARIES.items():
            expectation = case["expect"].get(field)
            keys = set(expectation) if field == "filters" and expectation else values(expectation)
            for key in keys:
                name = f"{field}.{key}"
                if key in PENDING_VOCABULARY.get(field, ()):
                    pending[name] += 1
                elif key not in vocabulary:
                    unknown[name] += 1
    return {"cases": len(cases), "unsupported": dict(sorted(unknown.items())),
            "pending": dict(sorted(pending.items()))}


def outcome(final, terminal):
    if terminal == "error" or final.get("error"):
        return "error"
    if terminal == "ambiguous" or final.get("ambiguous") or final.get("status") == "needs_disambiguation":
        return "ambiguous"
    if final.get("outcome"):
        value = final["outcome"]
        return OUTCOME_ALIASES.get(value, value)
    if final.get("mode") == "chat":
        return "clarify" if final.get("category") == "clarify" else "chat_reply"
    return "error"


def scalars(value):
    if isinstance(value, dict):
        for item in value.values():
            yield from scalars(item)
    elif isinstance(value, list):
        for item in value:
            yield from scalars(item)
    elif value is not None:
        yield value


def values(value):
    return {str(item).casefold() for item in scalars(value)}


def kind_matches(step, expected):
    kinds = values(expected)
    rows = step.get("rows") or []
    if not rows:
        return False
    actual = step.get("row_kind") or (step.get("view") or {}).get("row_kind")
    if actual:
        return str(actual).casefold() in kinds
    result = step.get("result_kind")
    found = ROW_KINDS.get(result)
    if found in kinds or (result == "community" and "community" in kinds):
        return True
    if "total" in kinds and step.get("population_papers") is not None and step.get("metric") == "paper_count":
        return True
    by = (step.get("args") or {}).get("by")
    if by:
        return str(by).split("_")[0].casefold() in kinds
    actual = {
        str(row.get("entity_type") or row.get("type") or row.get("label") or "").casefold()
        for row in rows
    } - {""}
    return bool(actual) and actual <= kinds


def has_dimensions(step, expected):
    rows = step.get("rows") or []
    dimensions = values(step.get("dims")) | values(step.get("dimensions"))
    chart = (step.get("view") or {}).get("chart") or step.get("chart") or {}
    dimensions |= values(chart.get("x")) | values(chart.get("group_by"))
    fields = set().union(*(row.keys() for row in rows))
    return all(
        dim in dimensions or fields.intersection(DIMENSION_FIELDS.get(dim, {dim}))
        for dim in values(expected)
    )


def has_filters(step, expected):
    args = step.get("args") or {}
    filters = {**(args.get("filters") or {}), **(step.get("filters") or {})}
    period = args.get("period")
    if isinstance(period, list) and len(period) == 2:
        filters.setdefault("year_min", period[0])
        filters.setdefault("year_max", period[1])
    # On a closed corpus, an explicit full period and omitted bounds are equivalent.
    # Keep the check on a full-period expectation: a narrower actual scope still fails.
    defaults = dict(zip(("year_min", "year_max"), CORPUS_YEARS))
    return all(values(val) == values(filters.get(key, defaults.get(key))) for key, val in expected.items())


def measure_key(value):
    return MEASURE_ALIASES.get(value, value)


def chart_measure(step):
    view = (step.get("view") or {}).get("chart") or {}
    chart = step.get("chart") or {}
    return measure_key(view.get("measure") or chart.get("value") or chart.get("points") or chart.get("from"))


def requested_years(expect):
    filters = expect.get("filters") or {}
    first = filters.get("year_min", CORPUS_YEARS[0])
    last = filters.get("year_max", CORPUS_YEARS[1])
    if type(first) is int and type(last) is int and CORPUS_YEARS[0] <= first <= last <= CORPUS_YEARS[1]:
        return {str(year) for year in range(first, last + 1)}
    return set()


def covers_years(step, expect):
    requested = requested_years(expect)
    chart = (step.get("view") or {}).get("chart") or step.get("chart") or {}
    grouping = chart.get("series")
    points = chart.get("points")
    wanted = values(expect.get("entities_per_series"))
    series = defaultdict(set)
    for row in step.get("rows") or []:
        entity = str(row.get("entity_id") or row.get("id") or "").casefold()
        if type(row.get("year")) is int:
            group = entity if wanted else row.get(grouping) if grouping else ""
            series[group].add(str(row["year"]))
        else:
            yearly = row.get(points) if points else row.get("papers_by_year") or row.get("share_by_year")
            if isinstance(yearly, dict):
                series[entity].update(str(year) for year, value in yearly.items() if value is not None)
    groups = wanted or series.keys()
    return bool(requested and groups) and all(requested <= series.get(group, set()) for group in groups)


def yearly_count_series(step, expect):
    """A selected trend can present the same year/count pairs as a table."""
    rows = step.get("rows") or []
    chart = (step.get("view") or {}).get("chart") or step.get("chart") or {}
    if (step.get("result_kind") != "trend" or len(rows) != 1
            or chart.get("points") != "papers_by_year" or chart_measure(step) != "paper_count"):
        return False
    subject = rows[0].get("id")
    if not subject or subject != (step.get("args") or {}).get("subject_or_kind") or values(expect.get("entities")) != values(subject):
        return False
    series = rows[0].get("papers_by_year")
    requested = requested_years(expect)
    return (bool(requested) and isinstance(series, dict) and {str(year) for year in series} == requested
            and all(type(count) is int and count >= 0 for count in series.values()))


def consumes_entity_set(step, source):
    """A trace link may mark an already-known anchor rather than a consumed set."""
    number = source["step"]
    if any(item["step"] == number and item["count"] > 0 for item in step.get("input_sets", [])):
        return True
    args = step.get("args") or {}
    ids_by_key = defaultdict(set)
    if step["tool"] in TOOLS:
        for key, value in id_arguments(step["tool"], args):
            if isinstance(value, str):
                ids_by_key[key].add(value.casefold())
    references = {f"$step{number}", f"$step{number}.ids", f"$step{number}.paper_ids"}
    if any(ids & references for ids in ids_by_key.values()):
        return True
    rows = source.get("rows") or []
    if source.get("row_count", len(rows)) > len(rows):
        return False
    returned = {str(row.get("entity_id") or row["id"]).casefold()
                for row in rows if row.get("entity_id") or row.get("id")}
    # These tools retain all matching IDs even when their rows are limited for display.
    if source["tool"] in {"neighbors", "papers"} and (source.get("total_count") or 0) > len(returned):
        return False
    return bool(returned) and any(returned <= ids for key, ids in ids_by_key.items()
                                  if key == "entity_ids" or key in _FILTER_PROPERTIES)


def dependency_steps(steps, roots, *, require_consumption=False):
    by_number = {step["step"]: step for step in steps}
    pending = list(roots)
    found = {}
    while pending:
        number = pending.pop()
        if number in found or number not in by_number:
            continue
        step = by_number[number]
        found[number] = step
        pending.extend(source for source in step.get("depends_on") or []
                       if source in by_number and (not require_consumption or consumes_entity_set(step, by_number[source])))
    return list(found.values())


def collection_population(step):
    args = step.get("args") or {}
    filters = {**(args.get("filters") or {}), **(step.get("filters") or {})}
    whole_period = dict(zip(("year_min", "year_max"), CORPUS_YEARS))
    return (step["tool"] in {"aggregate", "papers"} and type(step.get("population_papers")) is int
            and step["population_papers"] >= 0 and not args.get("entity_ids")
            and set(filters) <= {"venue", *whole_period} and has_filters(step, whole_period)
            and values(filters.get("venue")) in (set(), {"aaai", "ijcai"}))


def other_papers_by_prior_authors(step, previous):
    if step["tool"] != "papers":
        return False
    declared = previous.get("answer_steps")
    author_steps = [s for s in previous.get("steps") or []
                    if s["tool"] == "neighbors" and s.get("status", "ok") == "ok"
                    and (declared is None or s["step"] in declared)
                    and "authored" in values((s.get("args") or {}).get("predicates"))]
    paper_ids = {value for s in author_steps for value in values(s["args"].get("node_id")) if value.startswith("paper:")}
    author_ids = {value for s in author_steps for r in s.get("rows") or []
                  for value in values(r.get("id")) if value.startswith("researcher:")}
    authors_in_query = values(((step.get("args") or {}).get("filters") or {}).get("researcher_id"))
    return len(paper_ids) == 1 and bool(author_ids) and authors_in_query == author_ids and any(
        paper.startswith("paper:") and paper not in paper_ids
        for row in step.get("rows") or [] for paper in values(row.get("id"))
    )


def expected_steps(case, final, render):
    """Find compatible evidence for scoring even when a legacy answer selected the wrong step."""
    expect = case["expect"]
    steps = [step for step in final.get("steps") or [] if step.get("status", "ok") == "ok" and step["tool"] != "find"]
    declared = final.get("answer_steps")
    displayed = set(declared if declared is not None else render.get("answerSteps", []))
    selected = [step for step in steps if step["step"] in displayed]
    candidates = steps
    assertions = {}

    def constrain(name, predicate):
        nonlocal candidates
        candidates = [step for step in candidates if predicate(step)]
        assertions[name] = bool(candidates)

    if "row_kind" in expect:
        def matching_kind(step):
            if expect.get("collection_total"):
                return collection_population(step)
            return kind_matches(step, expect["row_kind"]) or (
                "year" in values(expect["row_kind"]) and step["step"] in displayed and yearly_count_series(step, expect)
            )

        assertions["row_kind"] = any(matching_kind(step) for step in selected)
        candidates = [step for step in candidates if matching_kind(step)]
    if "result_kind" in expect:
        constrain("result_kind", lambda step: step.get("result_kind") in values(expect["result_kind"]))
    if "dims" in expect:
        constrain("dims", lambda step: has_dimensions(step, expect["dims"]) and (
            "year" not in values(expect["dims"]) or step["step"] in displayed and covers_years(step, expect)
        ))
    if "filters" in expect:
        if not candidates and "empty" in expect.get("outcome_in", []):
            candidates = [step for step in final.get("steps", []) if step["tool"] != "find" and step.get("status") == "empty"]
        constrain("filters", lambda step: has_filters(step, expect["filters"]))
    if "tool_args" in expect:
        constrain("tool_args", lambda step: all(
            values((step.get("args") or {}).get(key)) and
            values((step.get("args") or {}).get(key)) <= values(value)
            for key, value in expect["tool_args"].items()
        ))
    if "measure" in expect:
        constrain("measure", lambda step: (expect.get("collection_total") and collection_population(step)) or expect["measure"] in {
            measure_key(step.get("metric")), chart_measure(step)
        })
    if "entities_per_series" in expect:
        wanted = values(expect["entities_per_series"])
        constrain("entities_per_series", lambda step: wanted <= {
            str(row.get("entity_id") or row.get("id") or "").casefold()
            for row in step.get("rows") or []
        })
    if expect.get("from_whole_set"):
        constrain("whole_set", lambda step: bool((step.get("args") or {}).get("entity_ids_count", 0) > 10) or
                  bool((step.get("details") or {}).get("result_handle_total", 0) > 10))
    if expect.get("min_hops"):
        constrain("hops", lambda step: sum(s["tool"] != "find" for s in
                  dependency_steps(steps, [step["step"]], require_consumption=True)) >= expect["min_hops"])
    if "entities" in expect:
        used = dependency_steps(steps, [s["step"] for s in candidates], require_consumption=True)
        ids = values([s.get("args") for s in used]) | values([s.get("rows") for s in used])
        assertions["entities"] = values(expect["entities"]) <= ids
    if candidates and (expect.get("row_kind") or expect.get("result_kind")):
        assertions["answer_selection"] = bool(displayed & {step["step"] for step in candidates})
    return assertions, candidates


def score(case, record, previous=None):
    final = record["final"] or {}
    render = record["render"]
    expect = case["expect"]
    result = outcome(final, record.get("terminal"))
    current, candidates = expected_steps(case, final, render)
    assertions = {"outcome": result in expect["outcome_in"], **current}
    if expect.get("prior_authors"):
        selected = final.get("answer_steps")
        if selected is None:
            selected = render.get("answerSteps", [])
        assertions["prior_authors"] = any(
            step["step"] in selected and other_papers_by_prior_authors(step, previous or {}) for step in candidates
        )
    answerable = expect.get("not_declined", False)
    declined = (final.get("category") in {"out_of_scope", "clarify"} or result in {"clarify", "decline"})
    if answerable:
        assertions["not_declined"] = not declined
    if expect.get("pagination"):
        earlier = {s["tool"]: s.get("args") or {} for s in (previous or {}).get("steps") or [] if s.get("status") == "ok"}
        assertions["pagination"] = any(
            args.get("limit", 0) > earlier[s["tool"]].get("limit", 0) or args.get("offset", 0) > earlier[s["tool"]].get("offset", 0)
            for s in candidates if s["tool"] in earlier for args in [s.get("args") or {}]
        )
    wanted = {s["step"] for s in candidates}
    chart_numbers = set(render.get("chartSteps") or [])
    table_numbers = set(render.get("tableSteps") or [])
    answer_numbers = set(final["answer_steps"] if final.get("answer_steps") is not None else render.get("answerSteps") or [])
    comparable = bool(wanted and (expect.get("row_kind") or expect.get("result_kind")))
    # A ranked table or chart from another tool is allowed if selected as another answering part.
    # With the legacy contract, the expectations can identify superseded or irrelevant steps.
    non_answer = (chart_numbers | table_numbers) - (answer_numbers if final.get("answer_steps") is not None else wanted)
    non_answer_view = comparable and bool(
        non_answer or (chart_numbers or table_numbers) and assertions.get("answer_selection") is False
    )
    edge_ids = set(render.get("graphEdgeIds") or [])
    rendered_steps = {step.get("step") for step in final.get("steps") or []
                      if edge_ids.intersection(step.get("evidence_ids") or [])}
    allowed_graph = {s["step"] for s in dependency_steps(final.get("steps") or [], answer_numbers or wanted)}
    if comparable and rendered_steps - allowed_graph:
        non_answer_view = True
    by_number = {s["step"]: s for s in final.get("steps") or []}
    expected_measure = expect.get("measure") or (final.get("intent") or {}).get("measure")
    chart_measures = {chart_measure(by_number[n]) for n in chart_numbers if n in by_number} - {None}
    chart_mismatch = bool(expected_measure and chart_measures and chart_measures != {expected_measure})
    layouts = render["visual"]
    same_column = max((layout["sameColumn"] for layout in layouts), default=0)
    legacy_intra = render["intraColumn"]
    render_pass = not (non_answer_view or chart_mismatch or any(any(layout.values()) for layout in layouts))
    return {
        "id": case["id"], "run": record["run"], "outcome": result,
        "assertions": assertions, "structural_pass": all(assertions.values()),
        "render_pass": render_pass, "edge_count": render["edgeCount"], "intra_column_edges": same_column,
        "legacy_intra_column_edges": legacy_intra, "visual": layouts,
        "non_answer_view": non_answer_view, "chart_measure_mismatch": chart_mismatch,
        "answerable_declined_or_clarified": answerable and declined,
        "latency_s": record.get("elapsed"),
        "tokens": (final.get("usage") or {}).get("question_tokens"),
        "plan": [{"tool": s["tool"], "args": s.get("args"), "status": s.get("status")}
                 for s in final.get("steps") or []],
        "plan_valid": result != "error",
    }


def rate(numerator, denominator):
    return round(numerator / denominator, 4) if denominator else None


def quantiles(items):
    data = sorted(item for item in items if item is not None)
    if not data:
        return {"n": 0, "median": None, "p95": None}
    return {"n": len(data), "median": median(data), "p95": data[ceil(len(data) * 0.95) - 1]}


def aggregate(scores):
    by_id = defaultdict(list)
    for s in scores:
        by_id[s["id"]].append(s)
    plans = [group for group in by_id.values() if len(group) > 1]
    stable = sum(
        all(s["plan_valid"] and (s["plan"], s["outcome"]) == (group[0]["plan"], group[0]["outcome"]) for s in group)
        for group in plans
    )
    rows = [s["assertions"]["row_kind"] for s in scores if "row_kind" in s["assertions"]]
    edges = sum(s["edge_count"] for s in scores)
    intra = sum(s["intra_column_edges"] for s in scores)
    legacy_intra = sum(s["legacy_intra_column_edges"] for s in scores)
    return {
        "turns": len(scores),
        "structural_pass": sum(s["structural_pass"] for s in scores),
        "structural_rate": rate(sum(s["structural_pass"] for s in scores), len(scores)),
        "render_pass": sum(s["render_pass"] for s in scores),
        "combined_pass": sum(s["structural_pass"] and s["render_pass"] for s in scores),
        "row_kind": {"matched": sum(rows), "expected": len(rows), "rate": rate(sum(rows), len(rows))},
        "outcomes": dict(Counter(s["outcome"] for s in scores)),
        "same_plan": {"stable": stable, "questions": len(plans), "rate": rate(stable, len(plans))},
        "graph_edges": {"total": edges, "same_column": intra, "same_column_rate": rate(intra, edges),
                        "legacy_under_1px": legacy_intra, "legacy_under_1px_rate": rate(legacy_intra, edges)},
        "visual": {
            viewport: {
                key: sum(s["visual"][i][key] for s in scores)
                for key in ("sameColumn", "edgeThroughNode", "overlappingNodes")
            }
            for i, viewport in enumerate(("desktop", "phone"))
        },
        "graphs_with_edges": sum(bool(s["edge_count"]) for s in scores),
        "graphs_with_same_column_edges": sum(bool(s["intra_column_edges"]) for s in scores),
        "non_answer_views": sum(s["non_answer_view"] for s in scores),
        "chart_measure_mismatches": sum(s["chart_measure_mismatch"] for s in scores),
        "answerable_declined_or_clarified": sum(s["answerable_declined_or_clarified"] for s in scores),
        "latency_s": quantiles(s["latency_s"] for s in scores if s["plan_valid"]),
        "tokens": quantiles(s["tokens"] for s in scores if s["plan_valid"]),
    }
