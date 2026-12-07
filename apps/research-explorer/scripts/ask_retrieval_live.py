"""Run the frozen text-prose suite through Ask and score its blind pooled answers."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path

from ask_prose_eval_bundle import build_prose_eval_items
from ask_prose_eval_pool import VERDICTS, make_pool, paired_stats, read_verdicts
from ask_regression import ROOT, get_json, git, record_turn, setup_in_process
from ask_retrieval_dev import jsonl
from ask_retrieval_v2 import write_json
from scientific_network.rag.chunk_index import digest


SYSTEMS = ("rag-v1", "adopted")


def record(args):
    corpus = ROOT / "data/manifests/retrieval-dev-v1"
    suite = corpus / "ask-suite.jsonl"
    frozen = json.loads((corpus / "manifest.json").read_bytes())
    if digest(suite) != frozen[suite.name]:
        raise ValueError("the frozen text-prose suite changed")
    props = get_json("http://127.0.0.1:8081/props")
    if props.get("total_slots") != 1:
        raise ValueError("the text-prose run requires one local slot")
    cases = list(jsonl(suite))
    if len(cases) != 40 or any(case["expect"] for case in cases):
        raise ValueError("expected forty unscored Ask questions")
    os.environ["EXPLORER_RAG_TEXT_CONFIG_PATH"] = str(args.config.resolve()) if args.config else ""
    out = args.out.resolve()
    runs = ROOT / "reports/runs"
    if runs not in out.parents:
        raise ValueError("record under reports/runs")
    out.mkdir(parents=True)
    with ExitStack() as stack:
        service, repo = setup_in_process("http://127.0.0.1:8081")
        stack.callback(repo.close)
        stack.callback(service.close)
        if args.config and getattr(service, "_chunk_index", None) is None:
            raise ValueError("this checkout does not provide the requested guided Ask runtime")
        inventory = repo.verify_inventory()
        if inventory.get("graph_mode") != "enriched" or not inventory.get("database_verified"):
            raise ValueError("the text-prose run requires the verified enriched graph")

        def events(body):
            for event in service.stream_ask_events(**body):
                yield {"type": event["event"], "data": event["data"]}

        write_json(out / "metadata.json", {
            "head": git("rev-parse", "HEAD").decode().strip(),
            "suite": "retrieval-dev-v1", "suite_sha256": frozen[suite.name],
            "retrieval_config_sha256": digest(args.config) if args.config else None,
            "slots": 1, "server_context_per_slot": (props.get("default_generation_settings") or {}).get("n_ctx"),
            "graph_versions": inventory["observed_graph_versions"],
        })
        errors = 0
        with (out / "payloads.jsonl").open("x", encoding="utf-8") as payloads:
            for i, case in enumerate(cases, 1):
                item = record_turn(case, 1, {"history": [], "tokensUsed": 0}, events)
                print(json.dumps(item, ensure_ascii=False), file=payloads, flush=True)
                print(f"turn {i}/{len(cases)}: {item['terminal']}", flush=True)
                errors += item["terminal"] == "error"
    return int(bool(errors))


def pool(args):
    bundles = {s: build_prose_eval_items(list(jsonl(path))) for s, path in zip(
        SYSTEMS, (args.baseline, args.candidate), strict=True,
    )}
    if any(len(rows) != 40 for rows in bundles.values()):
        raise ValueError("expected a complete forty-question recording per system")
    entr, key = make_pool(bundles, args.seed)
    blind = args.out / "pool/blind"
    private = args.out / "pool/private"
    blind.mkdir(parents=True, mode=0o700)
    private.mkdir(mode=0o700)
    write_json(private / "key.json", key)
    for i in range(0, len(entr), 27):
        write_json(blind / f"chunk-{i // 27 + 1:02}.json", entr[i:i + 27])
    print(f"Blind answer pool: {len(entr)} items")


def score(out):
    key = json.loads((out / "pool/private/key.json").read_bytes())
    judges = {g: read_verdicts(sorted((out / "eval" / g).glob("chunk-*/verdicts.json")), key) for g in ("a", "b")}
    counts = {}
    for name in SYSTEMS:
        ids = [opaque for opaque, entry in key.items() if entry["system"] == name]
        counts[name] = paired_stats(*([result[i]["verdict"] for i in ids] for result in judges.values()))
    paired = paired_stats(*([result[i]["verdict"] for i in key] for result in judges.values()))
    metric = VERDICTS[0]
    checks = {g: counts["adopted"][g][metric] >= counts["rag-v1"][g][metric] - 2 for g in judges}
    result = {"assessment": "AI-assessed", "systems": counts, "pooled": paired, "checks": checks,
              "accepted": all(checks.values()), "per_case": {
                  name: {entry["case"]: {g: result[opaque] for g, result in judges.items()}
                         for opaque, entry in key.items() if entry["system"] == name}
                  for name in SYSTEMS
              }}
    write_json(out / "results.json", result)
    print(json.dumps({k: v for k, v in result.items() if k != "per_case"}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("record")
    run.add_argument("--config", type=Path)
    build = commands.add_parser("pool")
    build.add_argument("--baseline", type=Path, required=True)
    build.add_argument("--candidate", type=Path, required=True)
    build.add_argument("--seed", type=int, required=True)
    grade = commands.add_parser("score")
    for command in (run, build, grade):
        command.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "record":
        return record(args)
    if args.command == "pool":
        pool(args)
    else:
        score(args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
