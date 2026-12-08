"""Record, rescore, pool blindly, and score global-search runs (v1 and v2)."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import re
import statistics
import unicodedata

from ask_prose_eval_bundle import build_prose_eval_items
from ask_prose_eval_pool import VERDICTS, make_pool, paired_stats, read_verdicts
from ask_regression import APP, ROOT, get_json, git, record_turn, setup_in_process

DEV_SUITE = APP / "tests" / "ask-regression" / "dev-v1.1.jsonl"
GLOBAL_DEV_V1_DIR = ROOT / "data" / "manifests" / "global-dev-v1"
GLOBAL_DEV_V2_DIR = ROOT / "data" / "manifests" / "global-dev-v2"
REPORTS_FILE = ROOT / "reports" / "final-exam" / "rag-v1" / "community-reports.json"
SYSTEMS = ("current", "w55")

_COMM_ID_RE = re.compile(r"(?:^|[^A-Za-z0-9:])(?:research:)?(L[01]:\d+)(?![0-9])", re.I)


def _jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _norm(text: str) -> str:
    nfd = unicodedata.normalize("NFD", str(text).replace("đ", "d").replace("Đ", "D"))
    plain = "".join(c for c in nfd if unicodedata.category(c) != "Mn")
    return " ".join(re.sub(r"[^\w]+", " ", plain.casefold()).split())


def clean_report_title(title: str, cid: str = "") -> str:
    text = str(title or cid).strip().rstrip(".")
    text = re.sub(r"^(?:Research\s+)?[Cc]ommunity\s+(?:research:)?L[01]:\d+\s*[-:]\s*", "", text)
    text = re.sub(r"^(?:Research\s+)?[Cc]ommunity\s+(?:research:)?L[01]:\d+\s+focuses\s+on\s+", "", text)
    text = re.sub(r"\s*\(L[01]\)\s*$", "", text)
    text = re.sub(r"\s+[Rr]esearch\s+[Cc]ommunity$", "", text)
    return text.strip()


def _community_aliases(reports: list[dict]) -> dict[str, set[str]]:
    aliases: dict[str, set[str]] = {}
    for rep in reports:
        cid = str(rep.get("community_id") or "")
        if not cid:
            continue
        raw_title = str(rep.get("title") or "").strip().rstrip(".")
        cleaned = clean_report_title(raw_title, cid)
        short = re.sub(r"\s+in\s+China\s*\(2021-2025\)$", "", cleaned, flags=re.I)
        short = re.sub(r"\s+(?:with|dominate\s+research\s+in|from\s+2024-2025).*$", "", short, flags=re.I).strip()
        cand_norms = set()
        for t in (raw_title, cleaned, short):
            nt = _norm(t)
            if len(nt) >= 10:
                cand_norms.add(nt)
        aliases[cid] = cand_norms
    return aliases


def _load_global_cases(suite: str = "v1") -> tuple[list[dict], dict]:
    if suite == "v1":
        dev_cases = [c for c in _jsonl(DEV_SUITE) if c["id"].startswith(("global-", "comm-"))]
        suite_dir = GLOBAL_DEV_V1_DIR
        suite_name = "global-dev-v1"
    elif suite == "v2":
        dev_cases = []
        suite_dir = GLOBAL_DEV_V2_DIR
        suite_name = "global-dev-v2"
    else:
        raise ValueError(f"Unknown suite {suite!r}; expected 'v1' or 'v2'")

    suite_path = suite_dir / "ask-suite.jsonl"
    frozen = json.loads((suite_dir / "manifest.json").read_bytes())
    if _digest(suite_path) != frozen["ask-suite.jsonl"]:
        raise ValueError(f"{suite_name} ask-suite.jsonl digest mismatch")
    gdev = _jsonl(suite_path)
    if len(gdev) != 12:
        raise ValueError(f"Expected 12 {suite_name} cases, found {len(gdev)}")
    return dev_cases + gdev, frozen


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


def _extract_answer_communities(
    answer: str,
    mapped_ids: set[str],
    aliases_by_cid: dict[str, set[str]],
    row_aliases: dict[str, set[str]],
) -> set[str]:
    found: set[str] = set()
    id_hits = {f"research:{m.group(1).upper()}" for m in _COMM_ID_RE.finditer(answer)}
    # Match against bare L0:N/L1:N or research:L0:N/L1:N in mapped_ids
    for cid in mapped_ids:
        short = cid.split(":", 1)[-1].upper() if cid.startswith("research:") else cid.upper()
        if f"research:{short}" in id_hits:
            found.add(cid)
            continue
        norm_ans = f" {_norm(answer)} "
        cand_titles = aliases_by_cid.get(cid, set()) | row_aliases.get(cid, set())
        if any(f" {alias} " in norm_ans for alias in cand_titles):
            found.add(cid)
    return found


def summarize_records(records: list[dict], reports: list[dict]) -> dict:
    l1_ids = {
        str(r["community_id"])
        for r in reports
        if r.get("network") == "research" and int(r.get("level", -1)) == 1
    }
    aliases_by_cid = _community_aliases(reports)
    all_latencies = [float(r["elapsed"]) for r in records if isinstance(r.get("elapsed"), (int, float))]
    comm_latencies: list[float] = []
    whole_corpus_l1_coverages: list[float] = []
    findings_cov_whole: list[float] = []
    findings_cov_all: list[float] = []
    answer_cov_whole: list[float] = []
    answer_cov_all: list[float] = []
    fallbacks: list[str] = []
    stage_buckets: dict[str, list[float]] = {
        "planner_s": [],
        "map_batches_s": [],
        "reduce_s": [],
        "writer_s": [],
        "other_tools_s": [],
        "total_s": [],
    }
    comm_stage_buckets: dict[str, list[float]] = {k: [] for k in stage_buckets}
    per_case: list[dict] = []

    for rec in records:
        final = rec.get("final") or {}
        if final.get("answer_source") == "fallback":
            fallbacks.append(str(rec.get("id") or ""))
        steps = final.get("steps") or []
        comm_steps = [s for s in steps if s.get("tool") == "search_communities"]
        reports_used: list[str] = []
        findings_cids: list[str] = []
        row_aliases: dict[str, set[str]] = {}
        selection_modes: list[str] = []
        linked_subjects: list[str] = []

        for s in comm_steps:
            det = s.get("details") or {}
            used = det.get("reports_used") or s.get("ids") or []
            reports_used.extend(str(x) for x in used if x)
            for row in s.get("rows") or []:
                if isinstance(row, dict) and row.get("community_id"):
                    rcid = str(row["community_id"])
                    findings_cids.append(rcid)
                    if row.get("title"):
                        nt = _norm(str(row["title"]))
                        if len(nt) >= 6:
                            row_aliases.setdefault(rcid, set()).add(nt)
            if det.get("selection_mode"):
                selection_modes.append(str(det["selection_mode"]))
            if det.get("linked_subject_ids"):
                linked_subjects.extend(str(x) for x in det["linked_subject_ids"])

        unique_used = list(dict.fromkeys(reports_used))
        used_set = set(unique_used)
        unique_findings = set(findings_cids) & used_set
        l1_hits = len(used_set & l1_ids)
        l1_cov = round(l1_hits / len(l1_ids), 4) if l1_ids and comm_steps else None

        f_cov = round(len(unique_findings) / len(used_set), 4) if used_set else (0.0 if comm_steps else None)
        answer_text = str(final.get("answer") or "")
        ans_cids = _extract_answer_communities(answer_text, used_set, aliases_by_cid, row_aliases) if used_set else set()
        a_cov = round(len(ans_cids) / len(used_set), 4) if used_set else (0.0 if comm_steps else None)

        if comm_steps and isinstance(rec.get("elapsed"), (int, float)):
            comm_latencies.append(float(rec["elapsed"]))

        cid = str(rec.get("id") or "")
        is_whole = cid == "global-1" or cid.startswith(("gdev-corpus-", "gdev2-corpus-"))
        if is_whole and l1_cov is not None:
            whole_corpus_l1_coverages.append(l1_cov)
        if f_cov is not None:
            findings_cov_all.append(f_cov)
            if is_whole:
                findings_cov_whole.append(f_cov)
        if a_cov is not None:
            answer_cov_all.append(a_cov)
            if is_whole:
                answer_cov_whole.append(a_cov)

        timings = (final.get("agent") or {}).get("stage_timings_s")
        if isinstance(timings, dict):
            for k in stage_buckets:
                val = timings.get(k)
                if isinstance(val, (int, float)):
                    stage_buckets[k].append(float(val))
                    if comm_steps:
                        comm_stage_buckets[k].append(float(val))

        per_case.append({
            "id": cid,
            "elapsed": rec.get("elapsed"),
            "terminal": rec.get("terminal"),
            "answer_source": final.get("answer_source"),
            "tools": [s.get("tool") for s in steps],
            "used_search_communities": bool(comm_steps),
            "reports_used_count": len(used_set),
            "findings_community_count": len(unique_findings),
            "answer_community_count": len(ans_cids),
            "l1_hits": l1_hits,
            "l1_coverage": l1_cov,
            "findings_coverage": f_cov,
            "answer_coverage": a_cov,
            "selection_modes": selection_modes,
            "linked_subject_ids": linked_subjects,
            "stage_timings_s": timings if isinstance(timings, dict) else None,
        })

    def _stage_summary(buckets: dict[str, list[float]]) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for k, vals in buckets.items():
            if vals:
                out[k] = {
                    "n": len(vals),
                    "median": round(statistics.median(vals), 3),
                    "mean": round(statistics.mean(vals), 3),
                }
            else:
                out[k] = {"n": 0, "median": None, "mean": None}
        return out

    return {
        "turns": len(records),
        "all_latency_s": _stats(all_latencies),
        "search_communities_latency_s": _stats(comm_latencies),
        "whole_corpus_l1_coverage_mean": round(statistics.mean(whole_corpus_l1_coverages), 4) if whole_corpus_l1_coverages else None,
        "whole_corpus_l1_coverages": whole_corpus_l1_coverages,
        "findings_coverage_whole_corpus_mean": round(statistics.mean(findings_cov_whole), 4) if findings_cov_whole else None,
        "findings_coverage_search_communities_mean": round(statistics.mean(findings_cov_all), 4) if findings_cov_all else None,
        "answer_coverage_whole_corpus_mean": round(statistics.mean(answer_cov_whole), 4) if answer_cov_whole else None,
        "answer_coverage_search_communities_mean": round(statistics.mean(answer_cov_all), 4) if answer_cov_all else None,
        "fallback_count": len(fallbacks),
        "fallback_case_ids": fallbacks,
        "stage_timings_s": _stage_summary(stage_buckets),
        "search_communities_stage_timings_s": _stage_summary(comm_stage_buckets),
        "cases": per_case,
    }


def _suite_of_case_id(case_id: str) -> str:
    return "v2" if str(case_id).startswith("gdev2-") else "v1"


def cmd_record(args: argparse.Namespace) -> int:
    cases, frozen = _load_global_cases(args.suite)
    props = get_json("http://127.0.0.1:8081/props")
    slots = int(props.get("total_slots") or 1)
    os.environ["EXPLORER_RAG_TEXT_CONFIG_PATH"] = str(args.config.resolve()) if args.config else ""

    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    reports = json.loads(REPORTS_FILE.read_text(encoding="utf-8")).get("reports", [])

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
            "suite": args.suite,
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
                print(f"turn {i}/{len(cases)} {case['id']}: terminal={item['terminal']} elapsed={item.get('elapsed')}s", flush=True)

    summary = summarize_records(records, reports)
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "cases"}, indent=2))
    return int(bool(errors))


def cmd_rescore(args: argparse.Namespace) -> int:
    reports = json.loads(REPORTS_FILE.read_text(encoding="utf-8")).get("reports", [])
    records = _jsonl(args.payloads)
    summary = summarize_records(records, reports)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "cases"}, indent=2))
    return 0


def cmd_pool(args: argparse.Namespace) -> int:
    def _load_many(paths: list[Path]) -> list[dict]:
        rows: list[dict] = []
        seen: set[str] = set()
        for p in paths:
            for item in build_prose_eval_items(_jsonl(p), include_conversations=True):
                cid = str(item["id"])
                if cid in seen:
                    raise ValueError(f"Duplicate case id {cid!r} across pooled files")
                seen.add(cid)
                rows.append(item)
        return rows

    base_name = args.baseline_label
    cand_name = args.candidate_label
    bundles = {
        base_name: _load_many(args.baseline),
        cand_name: _load_many(args.candidate),
    }
    base_ids = [x["id"] for x in bundles[base_name]]
    cand_ids = [x["id"] for x in bundles[cand_name]]
    if set(base_ids) != set(cand_ids):
        raise ValueError("Baseline and candidate bundles cover different case IDs")

    entries, key = make_pool(bundles, args.seed)
    for opaque, entry in key.items():
        entry["suite"] = _suite_of_case_id(entry["case"])
    out = args.out.resolve()
    blind = out / "pool" / "blind"
    private = out / "pool" / "private"
    blind.mkdir(parents=True, mode=0o700, exist_ok=True)
    private.mkdir(parents=True, mode=0o700, exist_ok=True)
    (private / "key.json").write_text(json.dumps(key, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for idx in range(0, len(entries), args.chunk_size):
        chunk_file = blind / f"chunk-{idx // args.chunk_size + 1:02}.json"
        chunk_file.write_text(json.dumps(entries[idx : idx + args.chunk_size], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Blind global pool: {len(entries)} items in {(len(entries) + args.chunk_size - 1) // args.chunk_size} chunks ({base_name} vs {cand_name})")
    return 0


def cmd_score(args: argparse.Namespace) -> int:
    out = args.out.resolve()
    key = json.loads((out / "pool" / "private" / "key.json").read_bytes())
    system_names = tuple(dict.fromkeys(entry["system"] for entry in key.values()))
    if len(system_names) != 2:
        raise ValueError(f"Expected 2 systems in key.json, found {system_names}")
    base_name = args.baseline_label if args.baseline_label in system_names else system_names[0]
    cand_name = next(s for s in system_names if s != base_name)

    judges = {g: read_verdicts(sorted((out / "eval" / g).glob("chunk-*/verdicts.json")), key) for g in ("a", "b")}
    counts = {}
    for name in (base_name, cand_name):
        ids = [opaque for opaque, entry in key.items() if entry["system"] == name]
        counts[name] = paired_stats(*([result[i]["verdict"] for i in ids] for result in judges.values()))
    paired = paired_stats(*([result[i]["verdict"] for i in key] for result in judges.values()))

    suites = sorted({entry.get("suite") or _suite_of_case_id(entry["case"]) for entry in key.values()})
    by_suite: dict[str, Any] = {}
    for sname in suites:
        s_counts = {}
        s_all_ids = [o for o, e in key.items() if (e.get("suite") or _suite_of_case_id(e["case"])) == sname]
        for name in (base_name, cand_name):
            ids = [o for o in s_all_ids if key[o]["system"] == name]
            s_counts[name] = paired_stats(*([result[i]["verdict"] for i in ids] for result in judges.values()))
        by_suite[sname] = {
            "systems": s_counts,
            "pooled": paired_stats(*([result[i]["verdict"] for i in s_all_ids] for result in judges.values())),
        }

    metric = VERDICTS[0]
    prose_checks = {g: counts[cand_name][g][metric] >= counts[base_name][g][metric] for g in judges}
    if "v2" in by_suite:
        v2_checks = {
            g: by_suite["v2"]["systems"][cand_name][g][metric] >= by_suite["v2"]["systems"][base_name][g][metric]
            for g in judges
        }
    else:
        v2_checks = {}

    reports = json.loads(REPORTS_FILE.read_text(encoding="utf-8")).get("reports", [])
    latency_info: dict[str, Any] = {}
    cov_check = None
    lat_check = None
    if args.baseline_dir and args.candidate_dir:
        b_recs = [r for d in args.baseline_dir for r in _jsonl(d / "payloads.jsonl")]
        c_recs = [r for d in args.candidate_dir for r in _jsonl(d / "payloads.jsonl")]
        b_sum = summarize_records(b_recs, reports)
        c_sum = summarize_records(c_recs, reports)
        b_med = (b_sum.get("all_latency_s") or {}).get("median")
        c_med = (c_sum.get("all_latency_s") or {}).get("median")
        c_ans_cov_whole = c_sum.get("answer_coverage_whole_corpus_mean")
        cov_check = (c_ans_cov_whole >= 0.9) if c_ans_cov_whole is not None else None
        lat_check = (c_med <= b_med * 1.05) if (b_med is not None and c_med is not None) else None
        latency_info = {
            "baseline_all_latency_s": b_sum.get("all_latency_s"),
            "candidate_all_latency_s": c_sum.get("all_latency_s"),
            "baseline_search_communities_latency_s": b_sum.get("search_communities_latency_s"),
            "candidate_search_communities_latency_s": c_sum.get("search_communities_latency_s"),
            "baseline_findings_coverage_whole": b_sum.get("findings_coverage_whole_corpus_mean"),
            "candidate_findings_coverage_whole": c_sum.get("findings_coverage_whole_corpus_mean"),
            "baseline_answer_coverage_whole": b_sum.get("answer_coverage_whole_corpus_mean"),
            "candidate_answer_coverage_whole": c_ans_cov_whole,
            "answer_coverage_ge_09": cov_check,
            "median_latency_le_baseline_105": lat_check,
        }

    checks = {
        "prose_combined_a": prose_checks["a"],
        "prose_combined_b": prose_checks["b"],
        **({f"prose_v2_{g}": v2_checks[g] for g in v2_checks}),
        **({"whole_corpus_answer_coverage_ge_09": cov_check} if cov_check is not None else {}),
        **({"median_latency_le_baseline_105": lat_check} if lat_check is not None else {}),
    }

    result = {
        "assessment": "AI-assessed",
        "baseline_system": base_name,
        "candidate_system": cand_name,
        "systems": counts,
        "pooled": paired,
        "by_suite": by_suite,
        "prose_checks": prose_checks,
        "prose_v2_checks": v2_checks,
        "checks": checks,
        "prose_accepted": all(prose_checks.values()) and (all(v2_checks.values()) if v2_checks else True),
        "accepted": all(checks.values()),
        "latency": latency_info,
        "per_case": {
            name: {
                entry["case"]: {g: judges[g][opaque] for g in judges}
                for opaque, entry in key.items() if entry["system"] == name
            }
            for name in (base_name, cand_name)
        },
    }
    (out / "results.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "per_case"}, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    rec = sub.add_parser("record")
    rec.add_argument("--suite", choices=("v1", "v2"), default="v1")
    rec.add_argument("--config", type=Path)
    rec.add_argument("--out", type=Path, required=True)

    rescore = sub.add_parser("rescore")
    rescore.add_argument("--payloads", type=Path, required=True)
    rescore.add_argument("--out", type=Path, required=True)

    pool = sub.add_parser("pool")
    pool.add_argument("--baseline", type=Path, nargs="+", required=True)
    pool.add_argument("--candidate", type=Path, nargs="+", required=True)
    pool.add_argument("--baseline-label", default="current")
    pool.add_argument("--candidate-label", default="w55")
    pool.add_argument("--seed", type=int, default=1601)
    pool.add_argument("--chunk-size", type=int, default=27)
    pool.add_argument("--out", type=Path, required=True)

    score = sub.add_parser("score")
    score.add_argument("--out", type=Path, required=True)
    score.add_argument("--baseline-label", default="current")
    score.add_argument("--baseline-dir", type=Path, nargs="+")
    score.add_argument("--candidate-dir", type=Path, nargs="+")

    args = parser.parse_args(argv)
    if args.command == "record":
        return cmd_record(args)
    if args.command == "rescore":
        return cmd_rescore(args)
    if args.command == "pool":
        return cmd_pool(args)
    return cmd_score(args)


if __name__ == "__main__":
    raise SystemExit(main())
