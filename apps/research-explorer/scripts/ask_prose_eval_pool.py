"""Pool canonical Ask evidence for blind grading and unblind complete verdicts."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from ask_blind_pool import (
    VERDICTS,
    make_pool,
    paired_changes,
    paired_stats,
    read_verdicts,
    write_json,
    write_pool_chunks,
)
from ask_prose_eval_bundle import build_prose_eval_items


SYSTEMS = ("r9", "g1", "h1-retry")


def make_text_bundles(baseline, candidate):
    records = {"r13": baseline, "rag-v2": candidate}
    selected = set()
    for group in records.values():
        for row in group:
            if row["run"] != 1:
                continue
            final = row.get("final") or {}
            steps = set(final.get("answer_steps") or [])
            if row["id"].startswith("text-") or row["id"] == "entity-2" or any(
                step.get("step") in steps and step.get("tool") == "search_text"
                for step in final.get("steps") or []
            ):
                selected.add(row["id"])
    return {name: [item for item in build_prose_eval_items(group, include_conversations=True)
                   if item["id"] in selected] for name, group in records.items()}


def unblind(key, a, b):
    by_system = {record["system"]: {} for record in key.values()}
    for opaque, record in key.items():
        by_system[record["system"]][record["case"]] = {"a": a[opaque], "b": b[opaque]}
    counts = {
        system: paired_stats(*([v[grader]["verdict"] for v in cases.values()] for grader in ("a", "b")))
        for system, cases in by_system.items()
    }
    target = next(name for name in ("rag-v2", "h2", "h1-retry") if name in counts)
    tolerance = 0 if target == "rag-v2" else 1
    reference = "r13" if target == "rag-v2" else "r9"
    complete = VERDICTS[0]
    decisions = {}
    for grader in ("a", "b"):
        minimum = counts[reference][grader][complete] - tolerance
        score = counts[target][grader][complete]
        decisions[grader] = {"minimum": minimum, "score": score, "accepted": score >= minimum}

    changes = paired_changes(by_system[reference], by_system[target], target, reference=reference)
    report = {
        "assessment": "AI-assessed", "systems": counts,
        "pooled": paired_stats(*([results[i]["verdict"] for i in key] for results in (a, b))),
        "decision": decisions, "accepted": all(d["accepted"] for d in decisions.values()),
        "changes": changes,
    }
    if target == "h2":
        report["h1_changes"] = paired_changes(by_system["r9"], by_system["h1-retry"], "h1-retry")
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build")
    for system in ("r9", "h1-retry"):
        build.add_argument(f"--{system}", type=Path, required=True)
    third_system = build.add_mutually_exclusive_group(required=True)
    third_system.add_argument("--g1", type=Path)
    third_system.add_argument("--h2", type=Path)
    text_build = sub.add_parser("build-text")
    text_build.add_argument("--baseline", type=Path, required=True)
    text_build.add_argument("--candidate", type=Path, required=True)
    for builder in (build, text_build):
        builder.add_argument("--out", type=Path, required=True)
        builder.add_argument("--seed", type=int, required=True)
        builder.add_argument("--chunk-size", type=int, default=27)
    score = sub.add_parser("unblind")
    score.add_argument("--key", type=Path, required=True)
    score.add_argument("--a", nargs="+", type=Path, required=True)
    score.add_argument("--b", nargs="+", type=Path, required=True)
    score.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command in ("build", "build-text"):
        if args.chunk_size < 1:
            parser.error("chunk size must be positive")
        def read_payloads(path):
            with path.open(encoding="utf-8") as stream:
                return [json.loads(line) for line in stream if line.strip()]

        if args.command == "build-text":
            bundles = make_text_bundles(read_payloads(args.baseline), read_payloads(args.candidate))
        else:
            bundles = {}
            for system in (("r9", "h1-retry", "h2") if args.h2 else SYSTEMS):
                bundles[system] = build_prose_eval_items(read_payloads(getattr(args, system.replace("-", "_"))))
                if len(bundles[system]) != 53:
                    parser.error(f"{system}: expected 53 canonical cases from run 1")
        pool, key = make_pool(bundles, args.seed)
        write_pool_chunks(pool, key, blind_dir=args.out / "blind", private_dir=args.out / "private", chunk_size=args.chunk_size)
        print(f"Pooled {len(pool)} items with seed {args.seed}")
    else:
        key = json.loads(args.key.read_text())
        report = unblind(key, read_verdicts(args.a, key), read_verdicts(args.b, key))
        write_json(args.out, report)
        print(json.dumps({k: v for k, v in report.items() if k not in {"changes", "h1_changes"}}, indent=2))


if __name__ == "__main__":
    main()
