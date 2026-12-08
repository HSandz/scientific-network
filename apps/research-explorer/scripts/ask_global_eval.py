"""Record, pool blindly, and score global-search runs (dev global/comm cases + global-dev-v1)."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import statistics

from ask_prose_eval_bundle import build_prose_eval_items
from ask_prose_eval_pool import VERDICTS, make_pool, paired_stats, read_verdicts
from ask_regression import APP, ROOT, get_json, git, record_turn, setup_in_process

DEV_SUITE = APP / "tests" / "ask-regression" / "dev-v1.1.jsonl"
GLOBAL_DEV_DIR = ROOT / "data" / "manifests" / "global-dev-v1"
REPORTS_FILE = ROOT / "reports" / "final-exam" / "rag-v1" / "community-reports.json"
SYSTEMS = ("current", "w55")


def _jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_global_cases() -> tuple[list[dict], dict]:
    dev_cases = [c for c in _jsonl(DEV_SUITE) if c["id"].startswith(("global-", "comm-"))]
    suite_path = GLOBAL_DEV_DIR / "ask-suite.jsonl"
    frozen = json.loads((GLOBAL_DEV_DIR / "manifest.json").read_bytes())
    if _digest(suite_path) != frozen["ask-suite.jsonl"]:
        raise ValueError("global-dev-v1 ask-suite.jsonl digest mismatch")
    gdev = _jsonl(suite_path)
    if len(gdev) != 12:
        raise ValueError(f"Expected 12 global-dev-v1 cases, found {len(gdev)}")
    combined = dev_cases + gdev
    return combined, frozen


def _summarize_records(records: list[dict], l1_ids: set[str]) -> dict:
    all_latencies = [float(r["latency_s"]) for r in records if isinstance(r.get("latency_s"), (int, float))]
    comm_latencies: list[float] = []
    whole_corpus_coverages: list[float] = []
    per_case: list[dict] = []

    for rec in records:
        final = rec.get("final") or {}
        steps = final.get("steps") or []
        comm_steps = [s for s in steps if s.get("tool") == "search_communities"]
        reports_used: list[str] = []
        selection_modes: list[str] = []
        linked_subjects: list[str] = []
        l1_hits = 0
        for s in comm_steps:
            det = s.get("details") or {}
            used = det.get("reports_used") or s.get("ids") or []
            reports_used.extend(used)
            if det.get("selection_mode"):
                selection_modes.append(str(det["selection_mode"]))
            if det.get("linked_subject_ids"):
                linked_subjects.extend(str(x) for x in det["linked_subject_ids"])
        unique_used = list(dict.fromkeys(reports_used))
        l1_hits = len(set(unique_used) & l1_ids)
        cov = round(l1_hits / len(l1_ids), 4) if l1_ids and comm_steps else None

        if comm_steps and isinstance(rec.get("latency_s"), (int, float)):
            comm_latencies.append(float(rec["latency_s"]))
        is_whole = rec["id"] == "global-1" or rec["id"].startswith("gdev-corpus-")
        if is_whole and cov is not None:
            whole_corpus_coverages.append(cov)

        per_case.append({
            "id": rec["id"],
            "latency_s": rec.get("latency_s"),
            "terminal": rec.get("terminal"),
            "tools": [s.get("tool") for s in steps],
            "used_search_communities": bool(comm_steps),
            "reports_used_count": len(unique_used),
            "l1_hits": l1_hits,
            "l1_coverage": cov,
            "selection_modes": selection_modes,
            "linked_subject_ids": linked_subjects,
        })

    def _stats(vals: list[float]) -> dict:
        if not vals:
            return {"n": 0, "median": None, "p95": None}
        ordered = sorted(vals)
        p95_idx = max(0, min(len(ordered) - 1, int(0.95 * (len(ordered) - 1) + 0.999999)))
        return {
            "n": len(ordered),
            "median": round(statistics.median(ordered), 3),
            "p95": round(ordered[p95_idx], 3),
        }

    return {
        "turns": len(records),
        "all_latency_s": _stats(all_latencies),
        "search_communities_latency_s": _stats(comm_latencies),
        "whole_corpus_l1_coverage_mean": (
            round(statistics.mean(whole_corpus_coverages), 4) if whole_corpus_coverages else None
        ),
        "whole_corpus_l1_coverages": whole_corpus_coverages,
        "cases": per_case,
    }


def cmd_record(args: argparse.Namespace) -> int:
    cases, frozen = _load_global_cases()
    props = get_json("http://127.0.0.1:8081/props")
    slots = int(props.get("total_slots") or 1)
    if args.config:
        os.environ["EXPLORER_RAG_TEXT_CONFIG_PATH"] = str(args.config.resolve())
    else:
        os.environ["EXPLORER_RAG_TEXT_CONFIG_PATH"] = ""

    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    l1_ids = {
        r["community_id"]
        for r in json.loads(REPORTS_FILE.read_text(encoding="utf-8")).get("reports", [])
        if r.get("network") == "research" and r.get("level") == 1
    }

    records: list[dict] = []
    errors = 0
    with ExitStack() as stack:
        service, repo = setup_in_process("http://127.0.0.1:8081")
        stack.callback(repo.close)
        stack.callback(service.close)
        inventory = repo.verify_inventory()
        if inventory.get("graph_mode") != "enriched" or not inventory.get("database_verified"):
            raise ValueError("global eval requires the verified enriched graph")

        def events(body):
            for event in service.stream_ask_events(**body):
                yield {"type": event["event"], "data": event["data"]}

        meta = {
            "head": git("rev-parse", "HEAD").decode().strip(),
            "global_dev_sha256": frozen["ask-suite.jsonl"],
            "turns": len(cases),
            "slots": slots,
            "server_context_per_slot": (props.get("default_generation_settings") or {}).get("n_ctx"),
            "retrieval_config": str(args.config) if args.config else "default-rag-v1",
            "graph_versions": inventory["observed_graph_versions"],
        }
        (out / "metadata.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")

        with (out / "payloads.jsonl").open("w", encoding="utf-8") as stream:
            for i, case in enumerate(cases, 1):
                item = record_turn(case, 1, {"history": [], "tokensUsed": 0}, events)
                records.append(item)
                stream.write(json.dumps(item, ensure_ascii=False) + "\n")
                stream.flush()
                errors += int(item["terminal"] == "error")
                print(f"turn {i}/{len(cases)} {case['id']}: terminal={item['terminal']} lat={item.get('latency_s'):.2f}s", flush=True)

    summary = _summarize_records(records, l1_ids)
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "cases"}, indent=2))
    return int(bool(errors))


def cmd_pool(args: argparse.Namespace) -> int:
    bundles = {
        s: build_prose_eval_items(_jsonl(path), include_conversations=True)
        for s, path in zip(SYSTEMS, (args.baseline, args.candidate), strict=True)
    }
    entries, key = make_pool(bundles, args.seed)
    out = args.out.resolve()
    blind = out / "pool" / "blind"
    private = out / "pool" / "private"
    blind.mkdir(parents=True, mode=0o700, exist_ok=True)
    private.mkdir(parents=True, mode=0o700, exist_ok=True)
    (private / "key.json").write_text(json.dumps(key, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for idx in range(0, len(entries), args.chunk_size):
        chunk_file = blind / f"chunk-{idx // args.chunk_size + 1:02}.json"
        chunk_file.write_text(json.dumps(entries[idx : idx + args.chunk_size], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Blind global pool: {len(entries)} items in {(len(entries) + args.chunk_size - 1) // args.chunk_size} chunks")
    return 0


def cmd_score(args: argparse.Namespace) -> int:
    out = args.out.resolve()
    key = json.loads((out / "pool" / "private" / "key.json").read_bytes())
    judges = {g: read_verdicts(sorted((out / "eval" / g).glob("chunk-*/verdicts.json")), key) for g in ("a", "b")}
    counts = {}
    for name in SYSTEMS:
        ids = [opaque for opaque, entry in key.items() if entry["system"] == name]
        counts[name] = paired_stats(*([result[i]["verdict"] for i in ids] for result in judges.values()))
    paired = paired_stats(*([result[i]["verdict"] for i in key] for result in judges.values()))
    metric = VERDICTS[0]
    prose_checks = {g: counts["w55"][g][metric] >= counts["current"][g][metric] for g in judges}

    latency_info = {}
    latency_pass = None
    if args.baseline_dir and args.candidate_dir:
        b_sum = json.loads((args.baseline_dir / "summary.json").read_text(encoding="utf-8"))
        c_sum = json.loads((args.candidate_dir / "summary.json").read_text(encoding="utf-8"))
        b_med = (b_sum.get("all_latency_s") or {}).get("median")
        c_med = (c_sum.get("all_latency_s") or {}).get("median")
        b_comm = (b_sum.get("search_communities_latency_s") or {}).get("median")
        c_comm = (c_sum.get("search_communities_latency_s") or {}).get("median")
        if b_med is not None and c_med is not None:
            latency_pass = c_med <= b_med
        latency_info = {
            "baseline_all_latency_s": b_sum.get("all_latency_s"),
            "w55_all_latency_s": c_sum.get("all_latency_s"),
            "baseline_search_communities_latency_s": b_sum.get("search_communities_latency_s"),
            "w55_search_communities_latency_s": c_sum.get("search_communities_latency_s"),
            "baseline_l1_coverage_mean": b_sum.get("whole_corpus_l1_coverage_mean"),
            "w55_l1_coverage_mean": c_sum.get("whole_corpus_l1_coverage_mean"),
            "latency_median_non_rising": latency_pass,
            "comm_median_check": (c_comm <= b_comm) if (b_comm is not None and c_comm is not None) else None,
        }

    result = {
        "assessment": "AI-assessed",
        "systems": counts,
        "pooled": paired,
        "prose_checks": prose_checks,
        "prose_accepted": all(prose_checks.values()),
        "latency": latency_info,
        "per_case": {
            name: {
                entry["case"]: {g: judges[g][opaque] for g in judges}
                for opaque, entry in key.items() if entry["system"] == name
            }
            for name in SYSTEMS
        },
    }
    (out / "results.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "per_case"}, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    rec = sub.add_parser("record")
    rec.add_argument("--config", type=Path)
    rec.add_argument("--out", type=Path, required=True)

    pool = sub.add_parser("pool")
    pool.add_argument("--baseline", type=Path, required=True)
    pool.add_argument("--candidate", type=Path, required=True)
    pool.add_argument("--seed", type=int, default=1601)
    pool.add_argument("--chunk-size", type=int, default=30)
    pool.add_argument("--out", type=Path, required=True)

    score = sub.add_parser("score")
    score.add_argument("--out", type=Path, required=True)
    score.add_argument("--baseline-dir", type=Path)
    score.add_argument("--candidate-dir", type=Path)

    args = parser.parse_args(argv)
    if args.command == "record":
        return cmd_record(args)
    if args.command == "pool":
        return cmd_pool(args)
    return cmd_score(args)


if __name__ == "__main__":
    raise SystemExit(main())
