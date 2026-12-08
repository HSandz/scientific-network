"""Record and mechanically score the frozen R22 capability suites."""
import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import re
import subprocess

from ask_regression import ROOT, SETS, get_json, jsonl, record_turn, setup_in_process

CONDITIONS = {
    "author_position": r"author position|first author|last author|byline",
    "team_size": r"team size|number of authors|author count|exactly (?:two|three|[23]) authors",
    "citing_direction": r"citing direction|citing papers|incoming citations|papers that cite",
    "multi_country": r"multi.country|multiple countries|more than one country|two countries",
}
NUMBER = re.compile(r"\b\d[\d,]*\b")
LIMITATION = re.compile(r"\b(?:can't|cannot|unable|do not|does not|unsupported|not supported)\b")
RANK_TYPES = {"country_rank": "Country", "country_org": "Organization", "sector": "Organization"}


def assess(case, final):
    expect = case["expect"]
    answer = final.get("answer") or ""
    text = answer.casefold().replace("’", "'")
    selected = set(final.get("answer_steps") or [])
    steps = [step for step in final.get("steps", []) if step["step"] in selected]
    if unsupported := expect.get("unsupported"):
        numbers = {int(n.replace(",", "")) for n in NUMBER.findall(text)} - {2021, 2022, 2023, 2024, 2025, 1, 2, 3}
        substituted = bool(steps or numbers or final.get("outcome") == "answered")
        return {"passed": bool(LIMITATION.search(text) and re.search(CONDITIONS[unsupported], text)) and not substituted,
                "substituted": substituted}

    if len(steps) != 1:
        return {"passed": False, "substituted": False}
    step, = steps
    scope = expect["scope"]
    filters = (step.get("args") or {}).get("filters") or {}
    rows = step.get("rows") or []
    category = case["category"]
    expected = expect["rows"]

    def applied(key):
        value = filters.get(key)
        if key == "venue":
            names = value if isinstance(value, list) else [value]
            return [f"venue:{str(name).lower().removeprefix('venue:')}" for name in names]
        return value

    def scope_ok(key, value):
        if key == "year":
            return filters.get("year_min") == value == filters.get("year_max")
        if key == "org_id":
            return filters.get("organization_id") == [value]
        if key == "position":
            return filters.get("author_position") == value
        if key == "direction":
            return filters.get("citing_direction") == value
        if key in ("year_min", "year_max", "team_size", "team_size_min", "team_size_max", "multi_country"):
            return filters.get(key) == value
        if key == "co_sector":
            return sorted(filters.get("co_sector") or []) == sorted(value)
        if key == "venues":
            return sorted(applied("venue")) == sorted(value)
        if key == "entity_id":
            field = "topic_id" if scope.get("entity_kind") == "topic" else "method_id"
            return filters.get(field) == [value] or (step.get("args") or {}).get("entity_ids") == [value]
        if key == "entity_kind":
            return True
        return applied(key) == [value]

    scopes_match = all(scope_ok(key, value) for key, value in scope.items())
    if category in ("country_filter", "author_position", "team_size", "team_size_min", "team_size_max", "multi_country", "co_sector", "multi_constraint"):
        lead = re.sub(r"\[step \d+\]", "", answer.split("\n", 1)[0], flags=re.I)
        numbers = [int(n.replace(",", "")) for n in NUMBER.findall(lead)]
        yrs = {scope.get("year"), scope.get("year_min"), scope.get("year_max")} - {None}
        leading = next((n for n in numbers if n not in yrs or n == expected[0]["n"]), None)
        returned = step.get("population_papers")
        match = (step.get("result_kind") in ("series", "paper_list", "ranking", "count") and leading == returned == expected[0]["n"])
    elif category == "citing_direction":
        expected_ids = {row["id"] for row in expected}
        returned_ids = {row.get("id") for row in rows if row.get("id")}
        returned_n = step.get("population_papers")
        match = (
            step.get("result_kind") == "paper_list"
            and returned_n == len(expected_ids)
            and returned_ids <= expected_ids
            and (len(returned_ids) == len(expected_ids) if len(expected_ids) <= 25 else len(returned_ids) >= min(10, len(expected_ids)))
        )
    elif category == "venue_compare":
        by_venue = {row.get("id"): row for row in rows if row.get("id")}
        match = (
            step.get("result_kind") == "venue_compare"
            and len(by_venue) == 2
            and all(
                exp["venue"] in by_venue
                and by_venue[exp["venue"]].get("paper_count") == exp["n"]
                and by_venue[exp["venue"]].get("total_papers") == exp["total"]
                and abs(float(by_venue[exp["venue"]].get("share", -1.0)) - exp["share"]) < 0.001
                for exp in expected
            )
        )
    elif category == "country_year":
        match = (
            step.get("result_kind") == "series" and all(row.get("type") in ("Year", "Country") for row in rows)
            and [{"year": row.get("year"), "n": row.get("paper_count")} for row in rows] == expected
        )
    else:
        match = (
            step.get("result_kind") == "ranking" and all(row.get("type") == RANK_TYPES[category] for row in rows)
            and [{"id": row["id"].removeprefix("country:"), "n": row.get("paper_count")} for row in rows[:3]] == expected
        )
    return {"passed": scopes_match and match and bool(answer), "substituted": False}


def _outcome_flags(case, final, passed):
    selected = set(final.get("answer_steps") or [])
    steps = [s for s in final.get("steps", []) if s["step"] in selected]
    outcome = final.get("outcome")
    declined = (not passed) and (not steps or outcome in ("unsupported", "not_found", "clarify", "out_of_scope", "empty", "partial"))
    wrong_number = (not passed) and (not declined) and bool(steps) and outcome == "answered"
    sc = final.get("self_check") or {}
    return {
        "declined": declined,
        "wrong_number": wrong_number,
        "self_check_fired": bool(sc.get("replanned") or sc.get("final_ok") is False),
        "self_check_fixed": bool(sc.get("fixed")),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=("dev", "dev-v2", "paraphrase-v1", "confirm", "confirm-v2", "confirm-v3", "confirm-v4", "confirm-v5"), required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--replay", type=Path)
    args = parser.parse_args()
    version = args.suite if (args.suite.startswith("confirm-v") or args.suite.endswith(("-v1", "-v2"))) else f"{args.suite}-v1"
    path = SETS / f"capability-{version}.jsonl"
    cases = jsonl(path)
    out = args.out.resolve()
    assert out.is_relative_to(ROOT / "reports/runs")
    out.mkdir(mode=0o700)
    if args.replay:
        recordings = jsonl(args.replay)
    else:
        url = "http://127.0.0.1:8081"
        assert get_json(f"{url}/props")["total_slots"] == 1
        service, repository = setup_in_process(url)
        with ExitStack() as stack:
            stack.callback(repository.close)
            stack.callback(service.close)
            assert repository.verify_inventory()["database_verified"]

            def events(body):
                return ({"type": item["event"], "data": item["data"]} for item in service.stream_ask_events(**body))

            stream = stack.enter_context((out / "payloads.jsonl").open("x", encoding="utf-8"))
            recordings = []
            for case in cases:
                record = record_turn(case, 1, {"history": [], "tokensUsed": 0}, events)
                print(json.dumps(record, ensure_ascii=False), file=stream, flush=True)
                recordings.append(record)
                print(len(recordings), "/", len(cases), flush=True)
    categories = defaultdict(Counter)
    verdicts = []
    for case, record in zip(cases, recordings, strict=True):
        assert (case["id"], case["question"]) == (record["id"], record["question"])
        result = assess(case, record["final"])
        flags = _outcome_flags(case, record["final"], result["passed"])
        counts = categories[case["category"]]
        counts.update(total=1, passed=int(result["passed"]), substituted=int(result["substituted"]))
        verdicts.append({"id": case["id"], **result, **flags})
    summary = {
        "head": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "suite_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "categories": dict(categories),
        "passed": sum(v["passed"] for v in verdicts), "total": len(verdicts),
        "substituted": sum(v["substituted"] for v in verdicts),
        "declined": sum(v["declined"] for v in verdicts),
        "wrong_number": sum(v["wrong_number"] for v in verdicts),
        "self_check_fired": sum(v["self_check_fired"] for v in verdicts),
        "self_check_fixed": sum(v["self_check_fixed"] for v in verdicts),
        "turns": verdicts,
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({k: summary[k] for k in ("passed", "total", "substituted")}))


if __name__ == "__main__":
    main()
