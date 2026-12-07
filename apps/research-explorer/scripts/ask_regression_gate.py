"""Gate check comparing an Ask regression run against the previous accepted run."""
from __future__ import annotations

import argparse
from pathlib import Path
import json
import sys
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
DEFAULT_SUITE = SCRIPTS_DIR.parent / "tests" / "ask-regression" / "dev-v1.1.jsonl"
TARGET_ZERO_MISATTRIBUTION = ("multi-1", "cmp-1", "trend-1", "trend-4")


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def _short_step(step: dict[str, Any]) -> dict[str, Any]:
    return {k: step.get(k) for k in ("step", "tool", "args", "input_sets", "status", "note")}


def _run_stats(
    payload_by_id: dict[str, dict[str, Any]],
    verdicts: list[dict[str, Any]],
    cases_by_id: dict[str, dict[str, Any]],
    chat_ids: set[str],
) -> dict[str, list[str]]:
    by_id = {v["id"]: v for v in verdicts}
    counts: dict[str, list[str]] = {
        "chat": [],
        "zero_tool_answerable": [],
        "lookup_only_answers": [],
        "cap_errors": [],
        "coverage_round": [],
    }
    for case_id, record in payload_by_id.items():
        final = record.get("final") or {}
        verdict = by_id[case_id]
        steps = final.get("steps") or []
        stages = {
            (ev.get("data") or {}).get("stage")
            for ev in record.get("events") or []
            if ev.get("type") == "status"
        }
        agent_meta = final.get("agent") or {}
        if (
            case_id in chat_ids
            and verdict.get("outcome") == "chat_reply"
            and not (steps or agent_meta.get("tool_calls") or "retrieving" in stages)
        ):
            counts["chat"].append(case_id)
        if cases_by_id[case_id]["expect"].get("not_declined") and not steps and (
            verdict.get("outcome") in ("clarify", "decline", "unsupported", "out_of_scope")
            or final.get("category") in ("clarify", "out_of_scope")
        ):
            counts["zero_tool_answerable"].append(case_id)
        if steps and all(s.get("tool") == "find" for s in steps) and "synthesizing" in stages:
            counts["lookup_only_answers"].append(case_id)
        if record.get("terminal") == "error" and "conversation_full" in str(final.get("error")):
            counts["cap_errors"].append(case_id)
        if agent_meta.get("coverage_round"):
            counts["coverage_round"].append(case_id)
    for key in counts:
        counts[key].sort()
    return counts


def _load_run_bundle(
    scored_dir: Path,
    payloads_dir: Path,
    cases_by_id: dict[str, dict[str, Any]],
    chat_ids: set[str],
) -> dict[str, Any]:
    summary = json.loads((scored_dir / "summary.json").read_text(encoding="utf-8"))
    assertions = _read_jsonl(scored_dir / "assertions.jsonl")
    payloads = _read_jsonl(payloads_dir / "payloads.jsonl")
    runs: dict[int, dict[str, Any]] = {}
    for run_id_str, agg in summary["per_run"].items():
        run_id = int(run_id_str)
        verdicts = [a for a in assertions if a["run"] == run_id]
        payload_by_id = {p["id"]: p for p in payloads if p["run"] == run_id}
        stats = _run_stats(payload_by_id, verdicts, cases_by_id, chat_ids)
        runs[run_id] = {
            "run": run_id,
            "agg": agg,
            "verdicts": verdicts,
            "payloads": payload_by_id,
            "stats": stats,
        }
    return {"summary": summary, "runs": runs}


def evaluate_gate(
    *,
    prev_dir: Path,
    curr_dir: Path,
    prev_payloads_dir: Path | None = None,
    curr_payloads_dir: Path | None = None,
    suite_path: Path = DEFAULT_SUITE,
    writer_gate: bool = False,
) -> dict[str, Any]:
    """Compare ``curr_dir`` against ``prev_dir`` and return the gate receipt."""
    cases = _read_jsonl(suite_path)
    cases_by_id = {c["id"]: c for c in cases}
    chat_ids = {cid for cid, c in cases_by_id.items() if "chat_reply" in c["expect"]["outcome_in"]}

    prev_bundle = _load_run_bundle(prev_dir, prev_payloads_dir or prev_dir, cases_by_id, chat_ids)
    curr_bundle = _load_run_bundle(curr_dir, curr_payloads_dir or curr_dir, cases_by_id, chat_ids)

    writer_analyzer = None
    if writer_gate:
        if str(SCRIPTS_DIR) not in sys.path:
            sys.path.insert(0, str(SCRIPTS_DIR))
        import ask_writer_metrics  # type: ignore[import-not-found]

        writer_analyzer = ask_writer_metrics.analyze_run

    prev_default_id = min(prev_bundle["runs"])
    run_rows: list[dict[str, Any]] = []
    details: list[dict[str, Any]] = []

    for run_id in sorted(curr_bundle["runs"]):
        curr = curr_bundle["runs"][run_id]
        prev = prev_bundle["runs"].get(run_id, prev_bundle["runs"][prev_default_id])

        curr_agg = curr["agg"]
        prev_agg = prev["agg"]
        curr_stats = curr["stats"]
        prev_stats = prev["stats"]

        curr_verdicts = {v["id"]: v for v in curr["verdicts"]}
        prev_verdicts = {v["id"]: v for v in prev["verdicts"]}

        lost_all_steps = sorted(
            cid
            for cid, p in curr["payloads"].items()
            if (prev["payloads"].get(cid, {}).get("final") or {}).get("steps")
            and not (p.get("final") or {}).get("steps")
        )
        gained = sorted(
            cid for cid, v in curr_verdicts.items()
            if v["structural_pass"] and not prev_verdicts[cid]["structural_pass"]
        )
        lost = sorted(
            cid for cid, v in curr_verdicts.items()
            if not v["structural_pass"] and prev_verdicts[cid]["structural_pass"]
        )

        prev_med_tok = (prev_agg.get("tokens") or {}).get("median")
        curr_med_tok = (curr_agg.get("tokens") or {}).get("median")
        token_growth_pct = (
            round(100.0 * (curr_med_tok / prev_med_tok - 1.0), 2)
            if prev_med_tok and curr_med_tok is not None
            else 0.0
        )
        token_growth_flagged = token_growth_pct > 15.0

        general_checks = {
            "structural": curr_agg["structural_pass"] >= prev_agg["structural_pass"] - 2,
            "chat": len(curr_stats["chat"]) == len(chat_ids),
            "zero_tool_answerable": len(curr_stats["zero_tool_answerable"]) <= len(prev_stats["zero_tool_answerable"]),
            "lost_all_steps": len(lost_all_steps) == 0,
            "lookup_only_answers": len(curr_stats["lookup_only_answers"]) == 0,
            "cap_errors": len(curr_stats["cap_errors"]) == 0,
            "tokens": curr_med_tok is not None and curr_med_tok <= 5000,
        }

        row: dict[str, Any] = {
            "run": run_id,
            "turns": curr_agg["turns"],
            "structural_pass": curr_agg["structural_pass"],
            "prev_structural_pass": prev_agg["structural_pass"],
            "render_pass": curr_agg["render_pass"],
            "row_kind": curr_agg["row_kind"],
            "conv": sum(v["structural_pass"] for v in curr["verdicts"] if v["id"].startswith("conv-")),
            "answerable_declined_or_clarified": curr_agg["answerable_declined_or_clarified"],
            "latency_s": curr_agg["latency_s"],
            "tokens": curr_agg["tokens"],
            "token_growth_pct": token_growth_pct,
            "token_growth_flagged": token_growth_flagged,
            **curr_stats,
            "lost_all_steps": lost_all_steps,
            "gained": gained,
            "lost": lost,
            "checks": general_checks,
        }

        pass_gate = all(general_checks.values())

        if writer_analyzer is not None:
            curr_records = [curr["payloads"][cid] for cid in sorted(curr["payloads"])]
            prev_records = [prev["payloads"][cid] for cid in sorted(prev["payloads"])]
            curr_w = writer_analyzer(curr_records)
            prev_w = writer_analyzer(prev_records)
            prev_mis = prev_w["misattributed_count"]
            curr_mis = curr_w["misattributed_count"]
            mis_cases = set(curr_w["misattributed_case_ids"])
            writer_checks = {
                "misattributed_pass": (curr_mis < prev_mis) if prev_mis > 0 else (curr_mis == 0),
                "target_zero_pass": not (mis_cases & set(TARGET_ZERO_MISATTRIBUTION)),
                "false_claims_pass": curr_w["false_rest_or_n_of_m_count"] == 0,
                "fallback_rate_pass": curr_w["fallback_rate"] < 0.05,
                "list_coverage_pass": (
                    curr_w["list_coverage_failures_count"] <= prev_w["list_coverage_failures_count"]
                ),
                # Raw field labels leaked in R11 G1 and were penalised by prose evaluators.
                "raw_labels_pass": curr_w["raw_labels_count"] == 0,
            }
            row["writer"] = {
                "misattributed_count": curr_mis,
                "prev_misattributed_count": prev_mis,
                "misattributed_case_ids": curr_w["misattributed_case_ids"],
                "false_rest_or_n_of_m_count": curr_w["false_rest_or_n_of_m_count"],
                "false_rest_or_n_of_m_case_ids": curr_w["false_rest_or_n_of_m_case_ids"],
                "fallback_count": curr_w["fallback_count"],
                "fallback_rate": curr_w["fallback_rate"],
                "non_answer_step_numbers_count": curr_w["non_answer_step_numbers_count"],
                "list_coverage_failures_count": curr_w["list_coverage_failures_count"],
                "prev_list_coverage_failures_count": prev_w["list_coverage_failures_count"],
                "list_coverage_failures_case_ids": curr_w["list_coverage_failures_case_ids"],
                "raw_labels_count": curr_w["raw_labels_count"],
                "raw_labels_case_ids": curr_w["raw_labels_case_ids"],
                "checks": writer_checks,
            }
            pass_gate = pass_gate and all(writer_checks.values())

        row["pass_gate"] = pass_gate
        run_rows.append(row)

        for cid in sorted(set(gained) | set(lost)):
            final = curr["payloads"][cid].get("final") or {}
            prior_final = (prev["payloads"].get(cid) or {}).get("final") or {}
            verdict = curr_verdicts[cid]
            details.append({
                "run": run_id,
                "case": cid,
                "change": "gained" if cid in gained else "lost",
                "passed": verdict["structural_pass"],
                "assertions": verdict["assertions"],
                "outcome": verdict["outcome"],
                "stop": final.get("stopped_reason"),
                "selected": final.get("answer_steps"),
                "prior_steps": [_short_step(s) for s in prior_final.get("steps") or []],
                "steps": [_short_step(s) for s in final.get("steps") or []],
                "answer": (final.get("answer") or "")[:240],
            })

    return {
        "pass_gate": all(r["pass_gate"] for r in run_rows),
        "aggregate": curr_bundle["summary"]["aggregate"],
        "prev_aggregate": prev_bundle["summary"]["aggregate"],
        "runs": run_rows,
        "details": details,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prev", type=Path, required=True, help="Previous scored output directory")
    parser.add_argument("--prev-payloads", type=Path, default=None, help="Previous payloads directory (defaults to --prev)")
    parser.add_argument("--curr", type=Path, required=True, help="Current scored output directory")
    parser.add_argument("--curr-payloads", type=Path, default=None, help="Current payloads directory (defaults to --curr)")
    parser.add_argument("--suite", type=Path, default=DEFAULT_SUITE, help="Regression suite JSONL")
    parser.add_argument("--writer-gate", action="store_true", help="Also enforce W4 writer gate checks")
    parser.add_argument("--out", type=Path, default=None, help="Optional path to write JSON gate receipt")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    receipt = evaluate_gate(
        prev_dir=args.prev,
        curr_dir=args.curr,
        prev_payloads_dir=args.prev_payloads,
        curr_payloads_dir=args.curr_payloads,
        suite_path=args.suite,
        writer_gate=args.writer_gate,
    )
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    for row in receipt["runs"]:
        print(json.dumps(row))
    return 0 if receipt["pass_gate"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
