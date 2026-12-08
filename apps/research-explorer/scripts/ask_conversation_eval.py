"""Record or replay the frozen, development-only W7 suite."""
from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import ExitStack
import hashlib
import json
import re
from statistics import median
import subprocess
from pathlib import Path

from ask_regression import SETS, build_renderer, get_json, jsonl, record_turn, render_command, setup_in_process


def selected(final):
    ranks = final.get("answer_steps") or []
    return [step for n in ranks for step in final.get("steps", []) if step["step"] == n]


def row_ids(step):
    return [row["id"] for row in step.get("rows") or [] if row.get("id")]


def restrictions(step):
    args = step.get("args") or {}
    filters = {**(step.get("filters") or {}), **(args.get("filters") or {})}
    result = {key: sorted(value) if isinstance(value, list) else [value] for key, value in filters.items() if value}
    if "year_min" in filters or "year_max" in filters:
        result["year"] = [filters.get("year_min"), filters.get("year_max")]
    subject_keys = {"method_id", "task_id", "dataset_id", "topic_id", "dataset_all"}
    subjects = {(key, item) for key in subject_keys for item in result.get(key, [])}
    if step.get("tool") == "aggregate":
        # An entity of the grouped type selects rows. Other entity IDs filter the papers.
        for item in args.get("entity_ids") or []:
            kind = item.split(":", 1)[0]
            if kind != args.get("by", "").removesuffix("_year") and f"{kind}_id" in subject_keys:
                subjects.add((f"{kind}_id", item))
    result["subject"] = sorted(subjects)
    return result


def call_ids(final):
    return {
        value for step in selected(final)
        for value in re.findall(r'"([a-z]+:[^"\s]+)"', json.dumps(step.get("args") or {}))
    }


def page_passes(expect, before, after, seen):
    old, new = before.get("args") or {}, after.get("args") or {}
    fixed = lambda args: {k: v for k, v in args.items() if k not in ("offset", "limit")}
    rows = row_ids(after)
    if (after.get("tool") != before.get("tool") or fixed(old) != fixed(new)
            or (new.get("limit") or 0) <= (old.get("limit") or 0) and not new.get("offset")
            or not rows or len(rows) != len(set(rows)) or set(rows) & seen):
        return False
    start = before.get("details", {}).get("page_end", (old.get("offset") or 0) + len(row_ids(before)))
    details = after.get("details") or {}
    offset = details.get("page_start", new.get("offset", 0))
    if offset != start:
        return False
    total = after.get("rows_total") or after.get("total_count") or 0
    if expect["page"] == "next":
        return len(rows) == min(expect["size"], max(total - offset, 0))
    if expect["page"] == "all":
        return offset + len(rows) == total
    return True


def assess(expect, previous, current, seen):
    before = (selected(previous) or [{}])[-1]
    steps = selected(current)
    after = (steps or [{}])[-1]
    checks = {}
    if "page" in expect:
        checks["page"] = page_passes(expect, before, after, seen)
    if "position" in expect:
        rows = [r for r in before.get("rows") or [] if r.get("id")]
        pos = expect["position"] - 1
        target = rows[pos] if pos < len(rows) else {}
        checks["ordinal"] = target.get("id") in call_ids(current)
        if expect.get("ties"):
            key = before.get("metric")
            tied = [r for r in rows + (before.get("context_rows") or [])
                    if key and target and target.get(key) is not None and r.get(key) == target[key]]
            text = current.get("answer", "").casefold()
            checks["ties"] = (
                len(tied) > 1 and "tied" in text
                and all(str(r.get("name", "")).casefold() in text for r in tied)
            )
    if expect.get("subject_ref"):
        candidates = set(row_ids(before)) | {item["id"] for item in (previous.get("context") or {}).get("subjects", [])}
        checks["pronoun"] = bool(candidates & call_ids(current))
    for key in expect.get("keep", []):
        value = restrictions(before).get(key)
        checks[f"keep_{key}"] = bool(value) and any(restrictions(s).get(key) == value for s in steps)
    for key, value in expect.get("set", {}).items():
        checks[f"replace_{key}"] = any(restrictions(s).get(key) == value for s in steps)
    return checks


def summarize(cases, records):
    if [row["id"] for row in records] != [row["id"] for row in cases]:
        raise ValueError("recording does not match the frozen suite")
    counts = defaultdict(lambda: [0, 0])
    previous = {}
    seen = set()
    conversation = None
    outcomes = []
    for case, record in zip(cases, records, strict=True):
        if case["conversation"] != conversation:
            seen.clear()
            conversation = case["conversation"]
        final = record["final"]
        checks = assess(case["expect"], previous, final, seen) if case["expect"] else {}
        for key, ok in checks.items():
            counts[key][0] += int(ok)
            counts[key][1] += 1
        if steps := selected(final):
            seen.update(row_ids(steps[-1]))
        previous = final
        if checks:
            outcomes.append({"id": case["id"], "checks": checks, "passed": all(checks.values())})
    return {
        "assertions": dict(counts),
        "followups_passed": sum(row["passed"] for row in outcomes),
        "followups": len(outcomes),
        "conversations_passed": sum(
            all(row["passed"] for row in outcomes if row["id"].rsplit("-", 1)[0] == group)
            for group in {case["conversation"] for case in cases}
        ),
        "median_latency_s": median(row["elapsed"] for row in records),
        "outcomes": outcomes,
    }


def record(cases, out):
    model = "http://127.0.0.1:8081"
    props = get_json(f"{model}/props")
    if props["total_slots"] != 1:
        raise ValueError("one model slot required")
    renderer_path = out / "renderer.mjs"
    build_renderer(renderer_path)
    with ExitStack() as stack:
        service, repo = setup_in_process(model)
        stack.callback(repo.close)
        stack.callback(service.close)
        inventory = repo.verify_inventory()
        if inventory["graph_mode"] != "enriched" or not inventory["database_verified"]:
            raise ValueError("verified enriched graph required")
        meta = {"head": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                "slots": 1, "model": props.get("model_path"), "graph_versions": inventory["observed_graph_versions"]}
        (out / "metadata.json").write_text(json.dumps(meta) + "\n")
        renderer = stack.enter_context(subprocess.Popen(
            ["node", str(renderer_path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8",
        ))

        def events(body):
            for event in service.stream_ask_events(**body):
                yield {"type": event["event"], "data": event["data"]}

        last = None
        with (out / "payloads.jsonl").open("x") as stream:
            for i, case in enumerate(cases, 1):
                history = render_command(renderer, reset=last != case["conversation"])
                last = case["conversation"]
                payload = record_turn(case, 1, history, events)
                payload["render"] = render_command(renderer, record=payload)
                print(json.dumps(payload, ensure_ascii=False), file=stream, flush=True)
                print(f"{i}/{len(cases)} {case['id']}", flush=True)
        renderer.stdin.close()
        if renderer.wait():
            raise RuntimeError("frontend renderer failed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--replay", type=Path)
    parser.add_argument("--suite-version", choices=("1", "1.1"), default="1")
    args = parser.parse_args()
    suite = SETS / f"conv-dev-v{args.suite_version}.jsonl"
    if hashlib.sha256(suite.read_bytes()).hexdigest() != suite.with_suffix(".sha256").read_text().split()[0]:
        raise ValueError("frozen dialogue suite digest mismatch")
    cases = jsonl(suite)
    args.out.mkdir(parents=True)
    if not args.replay:
        record(cases, args.out)
    records = jsonl(args.replay or args.out / "payloads.jsonl")
    if [case["id"] for case in cases] != [record["id"] for record in records]:
        raise ValueError("recording does not match the frozen suite")
    changed = {
        case["conversation"] for case, record in zip(cases, records, strict=True)
        if case["question"] != record["question"]
    }
    if changed and not args.replay:
        raise ValueError("recording contains a changed question")
    pairs = [(case, record) for case, record in zip(cases, records, strict=True)
             if case["conversation"] not in changed]
    result = summarize([case for case, _ in pairs], [record for _, record in pairs])
    if changed:
        result["not_rescored"] = sorted(changed)
    (args.out / "summary.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
