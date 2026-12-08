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

    scopes_match = all(
        (filters.get("year_min") == value == filters.get("year_max")) if key == "year" else
        applied(key) == [value]
        for key, value in scope.items()
    )
    if category == "country_filter":
        lead = re.sub(r"\[step \d+\]", "", answer.split("\n", 1)[0], flags=re.I)
        numbers = [int(n.replace(",", "")) for n in NUMBER.findall(lead)]
        leading = next((n for n in numbers if n != scope["year"] or n == expected[0]["n"]), None)
        returned = step.get("population_papers")
        match = (step.get("result_kind") in ("series", "paper_list") and leading == returned == expected[0]["n"])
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=("dev", "confirm", "confirm-v2", "confirm-v3"), required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--replay", type=Path)
    args = parser.parse_args()
    version = args.suite if args.suite.startswith("confirm-v") else f"{args.suite}-v1"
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
        counts = categories[case["category"]]
        counts.update(total=1, passed=int(result["passed"]), substituted=int(result["substituted"]))
        verdicts.append({"id": case["id"], **result})
    summary = {
        "head": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "suite_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "categories": dict(categories),
        "passed": sum(v["passed"] for v in verdicts), "total": len(verdicts),
        "substituted": sum(v["substituted"] for v in verdicts),
        "turns": verdicts,
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({k: summary[k] for k in ("passed", "total", "substituted")}))


if __name__ == "__main__":
    main()
