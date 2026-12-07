"""Writer-quality metrics for Ask regression payloads."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import statistics
from typing import Any

from scientific_network.rag.answer import (
    _ALWAYS_KNOWN,
    _LIST_LINE_RE,
    _norm,
    _supported,
    capitalized_names,
    display_row,
    format_value,
    numbers_in,
    unsupported_numbers,
)

# List coverage catches the single-item regression that the prose evaluation found in R10.
LIST_COVERAGE_KINDS = frozenset({"ranking", "trend", "growth", "paper_list"})
LIST_COVERAGE_EXEMPT_TOOLS = frozenset({"search_text", "search_communities"})
LIST_COVERAGE_EXEMPT_OUTCOMES = frozenset(
    {"clarify", "decline", "unsupported", "out_of_scope", "not_found", "empty", "ambiguous"}
)

_FIXED_CONNECTORS = frozenset({"of", "the", "and", "for", "de", "di", "la", "&"})
_REST_RE = re.compile(
    r"\b(?:table\s+has\s+the\s+rest|table\s+containing\s+the\s+rest|"
    r"more\s+in\s+the\s+table|rest\s+(?:are|is)\s+in\s+the\s+table)\b",
    re.I,
)
_N_OF_M_RE = re.compile(
    r"\b(?:showing|shows?|top|listed|list|first|only)?\s*(\d[\d,]*)\s+of\s+(\d[\d,]*)\b",
    re.I,
)


def _strip_possessive(text: str) -> str:
    return re.sub(r"(?:'s|’s)\b", "", text)


def _unsupported_names_clean(text: str, known: str) -> list[str]:
    """Check multi-word capitalized names without merging across 'in', 'at', 'on' or failing on possessives."""
    corpus = f" {_norm(_strip_possessive(known))} "

    def stated(name: str) -> bool:
        normed = _norm(_strip_possessive(name))
        return f" {normed} " in corpus or f" {normed.removeprefix('the ')} " in corpus

    def multi_word(name: str) -> bool:
        return sum(next((c for c in w if c.isalpha()), "").isupper() for w in name.split()) > 1

    # Re-use capitalized_names phrase detection, but split any phrase across " in ", " at ", " on "
    # so "Tsinghua University in AAAI" is not treated as one 4-word name.
    phrases: list[tuple[str, bool]] = []
    for phrase, starts_sentence in capitalized_names(text):
        subparts = re.split(r"\s+(?:in|at|on)\s+", phrase)
        for idx, sub in enumerate(subparts):
            if multi_word(sub):
                phrases.append((sub, starts_sentence and idx == 0))

    missing: list[str] = []
    for phrase, starts_sentence in phrases:
        words = phrase.split()
        candidates = [phrase]
        if starts_sentence:
            rest = words[1:]
            while rest and rest[0].lower() in _FIXED_CONNECTORS:
                rest = rest[1:]
            if sum(next((c for c in w if c.isalpha()), "").isupper() for w in rest) < 2:
                continue
            candidates.append(" ".join(rest))
        if any(stated(c) for c in candidates):
            continue
        parts = re.split(r"\s+(?:and|&)\s+", candidates[-1])
        if len(parts) > 1:
            missing.extend(p for p in parts if multi_word(p) and not stated(p))
        else:
            missing.append(candidates[-1])
    return list(dict.fromkeys(missing))


def _row_text_blobs(step: dict[str, Any]) -> list[str]:
    cols = step.get("columns") or []
    blobs: list[str] = []
    for row in step.get("rows") or []:
        if not isinstance(row, dict):
            continue
        blobs.append(json.dumps(display_row(row, cols), ensure_ascii=False))
        raw = {k: v for k, v in row.items() if k not in ("paper_ids", "evidence_ids", "edge_id")}
        blobs.append(json.dumps(raw, ensure_ascii=False))
    return blobs


def _step_totals_numbers(step: dict[str, Any]) -> set[float]:
    nums: set[float] = set()
    for key in ("row_count", "rows_shown", "total_count", "rows_total", "population_papers"):
        val = step.get(key)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            nums.add(float(val))
    return nums


def _parse_int(token: str) -> int | None:
    cleaned = token.replace(",", "")
    return int(cleaned) if cleaned.isdigit() else None


def _false_rest_reason(answer: str, sel_steps: list[dict[str, Any]]) -> str | None:
    if not _REST_RE.search(answer):
        return None
    if not sel_steps:
        return "claims table has the rest without answer steps"
    total_shown = sum(len(s.get("rows") or []) for s in sel_steps)
    any_truncated = any(
        (s.get("total_count") or len(s.get("rows") or [])) > len(s.get("rows") or [])
        for s in sel_steps
    )
    if any_truncated:
        shown = sum(len(s.get("rows") or []) for s in sel_steps)
        total = sum((s.get("total_count") or len(s.get("rows") or [])) for s in sel_steps)
        return f"claims table has the rest when only {shown} of {total} rows are in the table"
    norm_ans = f" {_norm(answer)} "
    all_named = total_shown > 0 and all(
        _norm(str(row.get("name") or row.get("id") or "")) in norm_ans
        for s in sel_steps
        for row in (s.get("rows") or [])
        if row.get("name") or row.get("id")
    )
    bullets = len(re.findall(r"(?m)^\s*[-*•]\s+", answer))
    if total_shown <= 1 or bullets >= total_shown or all_named:
        return "claims table has the rest when all rows are already shown"
    return None


def _false_n_of_m_reason(answer: str, sel_steps: list[dict[str, Any]]) -> str | None:
    caveat_pairs: set[tuple[int, int]] = set()
    for s in sel_steps:
        for cav in s.get("caveats") or []:
            for m in _N_OF_M_RE.finditer(str(cav)):
                a, b = _parse_int(m.group(1)), _parse_int(m.group(2))
                if a is not None and b is not None:
                    caveat_pairs.add((a, b))

    valid_pairs: set[tuple[int, int]] = set()
    for s in sel_steps:
        shown = len(s.get("rows") or [])
        total = s.get("total_count")
        if isinstance(total, int) and total > shown > 0:
            valid_pairs.add((shown, total))

    bullets = len(re.findall(r"(?m)^\s*[-*•]\s+", answer))
    for m in _N_OF_M_RE.finditer(answer):
        n_val, m_val = _parse_int(m.group(1)), _parse_int(m.group(2))
        if n_val is None or m_val is None:
            continue
        if (n_val, m_val) in caveat_pairs:
            continue
        if n_val >= m_val:
            return f"false N of M claim: {m.group(0)!r} ({n_val} >= {m_val})"
        if (n_val, m_val) in valid_pairs:
            continue
        if bullets == n_val and any((s.get("total_count") or 0) == m_val for s in sel_steps):
            continue
        return f"false N of M claim: {m.group(0)!r}"
    return None


def _list_coverage_failure(
    final: dict[str, Any],
    answer: str,
    sel_steps: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if (
        final.get("mode") == "chat"
        or final.get("category") in ("clarify", "out_of_scope")
        or final.get("outcome") in LIST_COVERAGE_EXEMPT_OUTCOMES
        or not sel_steps
        or any(s.get("tool") in LIST_COVERAGE_EXEMPT_TOOLS for s in sel_steps)
    ):
        return None

    norm_ans = f" {_norm(answer)} "
    ans_nums = numbers_in(answer)
    for step in sel_steps:
        rk = step.get("result_kind")
        if rk not in LIST_COVERAGE_KINDS:
            continue
        rows = [r for r in (step.get("rows") or []) if isinstance(r, dict)]
        if len(rows) < 3:
            continue
        cols = step.get("columns") or []
        metric_key = step.get("metric")
        matched: set[Any] = set()
        for idx, row in enumerate(rows):
            hit_key: Any = None
            has_entity_label = False
            for key in ("name", "title", "source_name", "target_name"):
                val = row.get(key)
                if isinstance(val, str) and len(val.strip()) > 1:
                    has_entity_label = True
                    nv = _norm(val)
                    short = _norm(re.sub(r"\s*\([^)]*\)", "", val))
                    if (nv and f" {nv} " in norm_ans) or (len(short) > 2 and f" {short} " in norm_ans):
                        hit_key = nv
                        break
            if hit_key is None and str(row.get("id") or "").startswith("paper:"):
                has_entity_label = True
                pid = str(row["id"])
                if pid in answer:
                    hit_key = pid
            if hit_key is None and not has_entity_label:
                # Pure value rows (no entity name or paper ID): match primary measure value.
                candidate_keys = [metric_key] if metric_key else []
                candidate_keys.extend(
                    c.get("key") for c in cols if c.get("key") not in ("rank", "year", metric_key)
                )
                for key in candidate_keys:
                    if key not in row or row[key] is None:
                        continue
                    col_fmt = next((c.get("format", "text") for c in cols if c.get("key") == key), "text")
                    formatted = format_value(row[key], col_fmt)
                    if isinstance(row[key], (int, float)) and not isinstance(row[key], bool):
                        if float(row[key]) in ans_nums or (formatted and _supported_text_val(formatted, answer, norm_ans)):
                            hit_key = (idx, key, row[key])
                            break
                    elif formatted and f" {_norm(formatted)} " in norm_ans:
                        hit_key = (idx, key, formatted)
                        break
            if hit_key is not None:
                matched.add(hit_key)

        need = min(3, len(rows))
        if len(matched) < need:
            return {
                "step": step.get("step"),
                "result_kind": rk,
                "rows_shown": len(rows),
                "matched": len(matched),
                "required": need,
            }
    return None


def _supported_text_val(formatted: str, answer: str, norm_ans: str) -> bool:
    return formatted in answer or (bool(_norm(formatted)) and f" {_norm(formatted)} " in norm_ans)


def analyze_run(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute writer metrics for a single run's records."""
    misattributed: dict[str, dict[str, Any]] = {}
    row_only_unmatched: dict[str, dict[str, Any]] = {}
    fallbacks: list[str] = []
    retries: list[str] = []
    rejected_turns: list[str] = []
    false_claims: dict[str, str] = {}
    non_answer_step_nums: dict[str, list[str]] = {}
    list_coverage_failures: dict[str, dict[str, Any]] = {}
    retries_recorded = False
    writer_tokens_list: list[int] = []
    writer_q_tokens_list: list[int] = []

    for record in records:
        cid = record["id"]
        final = record.get("final") or {}
        if final.get("answer_source") == "fallback":
            fallbacks.append(cid)
        agent_meta = final.get("agent") or {}
        if "writer_attempts" in agent_meta:
            retries_recorded = True
            if (agent_meta.get("writer_attempts") or 1) > 1:
                retries.append(cid)
        if "writer_tokens" in agent_meta and isinstance(agent_meta.get("writer_tokens"), int):
            writer_tokens_list.append(int(agent_meta["writer_tokens"]))
            qtok = (final.get("usage") or {}).get("question_tokens")
            if isinstance(qtok, int):
                writer_q_tokens_list.append(qtok)
        if final.get("rejected_answer_errors"):
            rejected_turns.append(cid)

        sel_ids = set(final.get("answer_steps") or [])
        steps = final.get("steps") or []
        if final.get("mode") == "chat" or not sel_ids:
            continue

        answer = final.get("answer") or ""
        sel_steps = [s for s in steps if s.get("step") in sel_ids]
        non_sel_steps = [s for s in steps if s.get("step") not in sel_ids]

        row_blobs: list[str] = []
        title_blobs: list[str] = []
        caveat_blobs: list[str] = []
        totals_nums: set[float] = set()
        entity_nums: dict[str, set[float]] = {}

        for s in sel_steps:
            cols = s.get("columns") or []
            s_blobs = _row_text_blobs(s)
            row_blobs.extend(s_blobs)
            for row in s.get("rows") or []:
                if not isinstance(row, dict):
                    continue
                rblob = json.dumps(display_row(row, cols), ensure_ascii=False)
                rawblob = json.dumps({k: v for k, v in row.items() if k not in ("paper_ids", "evidence_ids", "edge_id")}, ensure_ascii=False)
                rnums = numbers_in(rblob) | numbers_in(rawblob)
                for key in ("name", "source_name", "target_name"):
                    val = row.get(key)
                    if isinstance(val, str) and len(val.strip()) > 2 and not val.strip().isdigit():
                        entity_nums.setdefault(_norm(val), set()).update(rnums)
                        short = _norm(re.sub(r"\s*\([^)]*\)", "", val))
                        if len(short) > 2:
                            entity_nums.setdefault(short, set()).update(rnums)
            totals_nums |= _step_totals_numbers(s)
            if s.get("caveats"):
                caveat_blobs.append(json.dumps(s["caveats"], ensure_ascii=False))
            if s.get("title"):
                title_blobs.append(str(s["title"]))

        non_sel_nums: set[float] = set()
        for s in non_sel_steps:
            non_sel_nums |= numbers_in("\n".join(_row_text_blobs(s)))
            non_sel_nums |= _step_totals_numbers(s)
            if s.get("note"):
                non_sel_nums |= numbers_in(str(s["note"]))

        q_text = f"{record.get('question', '')}\n{final.get('read_as') or ''}"
        q_nums = numbers_in(q_text)
        row_nums = numbers_in("\n".join(row_blobs))
        caveat_nums = numbers_in("\n".join(caveat_blobs))

        bad_nums = unsupported_numbers(answer, row_nums | totals_nums | caveat_nums | q_nums)
        bad_nums_row_only = unsupported_numbers(answer, row_nums | q_nums)
        linked_names = [str(x.get("name") or "") for x in (final.get("linked") or [])]
        bad_names = _unsupported_names_clean(
            answer, "\n".join([*row_blobs, *title_blobs, *linked_names, q_text, _ALWAYS_KNOWN])
        )

        row_mismatches: list[dict[str, Any]] = []
        for line in answer.split("\n"):
            item = _LIST_LINE_RE.match(line)
            if not item:
                continue
            norm_s = f" {_norm(item.group(1))} "
            named = [n for n in entity_nums if f" {n} " in norm_s]
            named = [n for n in named if not any(n != other and n in other for other in named)]
            if len(named) == 1:
                bad = unsupported_numbers(item.group(1), entity_nums[named[0]] | totals_nums | caveat_nums | q_nums)
                if bad:
                    row_mismatches.append({"entity": named[0], "numbers": bad})

        if bad_nums or bad_names or row_mismatches:
            misattributed[cid] = {
                "bad_numbers": bad_nums,
                "bad_names": bad_names,
                "row_mismatches": row_mismatches,
            }
        if bad_nums_row_only or bad_names or row_mismatches:
            row_only_unmatched[cid] = {
                "bad_numbers_row_only": bad_nums_row_only,
                "bad_names": bad_names,
                "row_mismatches": row_mismatches,
            }

        non_sel_used = [t for t in bad_nums if _supported(t, non_sel_nums)]
        if non_sel_used:
            non_answer_step_nums[cid] = non_sel_used

        rest_reason = _false_rest_reason(answer, sel_steps)
        nofm_reason = _false_n_of_m_reason(answer, sel_steps)
        if rest_reason or nofm_reason:
            false_claims[cid] = "; ".join(r for r in (rest_reason, nofm_reason) if r)
        list_fail = _list_coverage_failure(final, answer, sel_steps)
        if list_fail is not None:
            list_coverage_failures[cid] = list_fail

    turns = len(records)
    writer_tokens_recorded = bool(writer_tokens_list)
    writer_tokens_total = sum(writer_tokens_list) if writer_tokens_recorded else None
    question_tokens_total = sum(writer_q_tokens_list) if writer_q_tokens_list else None
    writer_share_pct = (
        round(100.0 * writer_tokens_total / question_tokens_total, 2)
        if writer_tokens_total is not None and question_tokens_total
        else None
    )
    writer_tokens_median = int(statistics.median(writer_tokens_list)) if writer_tokens_recorded else None
    return {
        "turns": turns,
        "misattributed_count": len(misattributed),
        "misattributed_case_ids": sorted(misattributed),
        "misattributed_details": misattributed,
        "row_only_unmatched_count": len(row_only_unmatched),
        "row_only_unmatched_case_ids": sorted(row_only_unmatched),
        "fallback_count": len(fallbacks),
        "fallback_case_ids": sorted(fallbacks),
        "fallback_rate": round(len(fallbacks) / turns, 4) if turns else 0.0,
        "retries_recorded": retries_recorded,
        "retry_count": len(retries),
        "retry_case_ids": sorted(retries),
        "rejected_turns_count": len(rejected_turns),
        "rejected_turn_case_ids": sorted(rejected_turns),
        "false_rest_or_n_of_m_count": len(false_claims),
        "false_rest_or_n_of_m_case_ids": sorted(false_claims),
        "false_rest_or_n_of_m_details": false_claims,
        "non_answer_step_numbers_count": len(non_answer_step_nums),
        "non_answer_step_numbers_case_ids": sorted(non_answer_step_nums),
        "non_answer_step_numbers_details": non_answer_step_nums,
        "list_coverage_failures_count": len(list_coverage_failures),
        "list_coverage_failures_case_ids": sorted(list_coverage_failures),
        "list_coverage_failures_details": list_coverage_failures,
        "writer_tokens_recorded": writer_tokens_recorded,
        "writer_tokens_total": writer_tokens_total,
        "question_tokens_total": question_tokens_total,
        "writer_tokens_share_pct": writer_share_pct,
        "writer_tokens_median": writer_tokens_median,
    }


def analyze_payloads(path: Path) -> dict[str, Any]:
    """Analyze all runs in a ``payloads.jsonl`` file."""
    with path.open(encoding="utf-8") as stream:
        records = [json.loads(line) for line in stream if line.strip()]
    by_run: dict[int, list[dict[str, Any]]] = {}
    for rec in records:
        by_run.setdefault(int(rec.get("run", 1)), []).append(rec)

    per_run = {str(run_id): analyze_run(by_run[run_id]) for run_id in sorted(by_run)}
    total_turns = sum(r["turns"] for r in per_run.values())
    total_fallbacks = sum(r["fallback_count"] for r in per_run.values())
    total_retries = sum(r["retry_count"] for r in per_run.values())
    aggregate = {
        "runs": len(per_run),
        "turns": total_turns,
        "misattributed_total": sum(r["misattributed_count"] for r in per_run.values()),
        "misattributed_case_ids_union": sorted({cid for r in per_run.values() for cid in r["misattributed_case_ids"]}),
        "fallback_total": total_fallbacks,
        "fallback_rate": round(total_fallbacks / total_turns, 4) if total_turns else 0.0,
        "retries_recorded": all(r["retries_recorded"] for r in per_run.values()),
        "retry_total": total_retries,
        "false_rest_or_n_of_m_total": sum(r["false_rest_or_n_of_m_count"] for r in per_run.values()),
        "false_rest_or_n_of_m_case_ids_union": sorted(
            {cid for r in per_run.values() for cid in r["false_rest_or_n_of_m_case_ids"]}
        ),
        "non_answer_step_numbers_total": sum(r["non_answer_step_numbers_count"] for r in per_run.values()),
        "non_answer_step_numbers_case_ids_union": sorted(
            {cid for r in per_run.values() for cid in r["non_answer_step_numbers_case_ids"]}
        ),
        "list_coverage_failures_total": sum(r["list_coverage_failures_count"] for r in per_run.values()),
        "list_coverage_failures_case_ids_union": sorted(
            {cid for r in per_run.values() for cid in r["list_coverage_failures_case_ids"]}
        ),
    }
    if all(r.get("writer_tokens_recorded") for r in per_run.values()) and per_run:
        wt_total = sum(r["writer_tokens_total"] or 0 for r in per_run.values())
        qt_total = sum(r["question_tokens_total"] or 0 for r in per_run.values())
        all_wt = [
            int(rec["final"]["agent"]["writer_tokens"])
            for rec in records
            if isinstance(((rec.get("final") or {}).get("agent") or {}).get("writer_tokens"), int)
        ]
        aggregate.update({
            "writer_tokens_recorded": True,
            "writer_tokens_total": wt_total,
            "question_tokens_total": qt_total or None,
            "writer_tokens_share_pct": round(100.0 * wt_total / qt_total, 2) if qt_total else None,
            "writer_tokens_median": int(statistics.median(all_wt)) if all_wt else None,
        })
    return {"source": str(path), "aggregate": aggregate, "per_run": per_run}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--payloads", type=Path, required=True, help="Path to payloads.jsonl")
    parser.add_argument("--out", type=Path, default=None, help="Optional JSON output path")
    args = parser.parse_args(argv)
    report = analyze_payloads(args.payloads)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["aggregate"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
