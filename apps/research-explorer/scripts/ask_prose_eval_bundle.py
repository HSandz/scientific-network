"""Build the canonical Ask prose-evaluation input bundle from ``payloads.jsonl``.

Every non-conversational turn (non-``conv-``) is exported with ``returned_rows`` so evaluators
receive ``row_count``, ``total_count``, ``population_papers``, ``caveats``, ``note``, and
``rows`` for the selected answer steps — or non-``find`` / executed steps when ``answer_steps``
is empty, so empty-result or unanswerable cases never appear unverifiable when steps ran.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def _selected_or_fallback_steps(final: dict[str, Any]) -> list[dict[str, Any]]:
    steps = list(final.get("steps") or [])
    sel_ids = set(final.get("answer_steps") or [])
    if sel_ids:
        return [s for s in steps if s.get("step") in sel_ids]
    non_find = [s for s in steps if s.get("tool") != "find"]
    return non_find or steps


def _export_step(step: dict[str, Any]) -> dict[str, Any]:
    rows = [
        {k: v for k, v in r.items() if k not in ("evidence_ids", "edge_id")}
        if isinstance(r, dict)
        else r
        for r in (step.get("rows") or [])
    ]
    row_count = step.get("row_count")
    if row_count is None:
        row_count = len(rows)
    return {
        "step": step.get("step"),
        "tool": step.get("tool"),
        "result_kind": step.get("result_kind"),
        "title": step.get("title"),
        "columns": step.get("columns") or [],
        "row_count": row_count,
        "total_count": step.get("total_count"),
        "population_papers": step.get("population_papers"),
        "note": step.get("note") or "",
        "caveats": step.get("caveats") or [],
        "rows": rows,
    }


def build_prose_eval_items(records: list[dict[str, Any]], *, run: int = 1,
                           include_conversations: bool = False) -> list[dict[str, Any]]:
    """Build deterministic evaluator inputs for all non-``conv-`` turns in ``run``."""
    items: list[dict[str, Any]] = []
    for rec in records:
        if int(rec.get("run", 1)) != run:
            continue
        cid = str(rec.get("id") or "")
        if cid.startswith("conv-") and not include_conversations:
            continue
        final = rec.get("final") or {}
        entry: dict[str, Any] = {
            "id": cid,
            "question": rec.get("question", ""),
            "mode": final.get("mode", ""),
            "outcome": final.get("outcome", ""),
            "answer": final.get("answer") or "",
            "returned_rows": [_export_step(s) for s in _selected_or_fallback_steps(final)],
        }
        if final.get("disambiguation"):
            entry["disambiguation"] = final["disambiguation"]
        items.append(entry)
    return items


def build_prose_eval_file(payloads_path: Path, out_path: Path, *, run: int = 1) -> list[dict[str, Any]]:
    with payloads_path.open(encoding="utf-8") as stream:
        records = [json.loads(line) for line in stream if line.strip()]
    items = build_prose_eval_items(records, run=run)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(items, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return items


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--payloads", type=Path, required=True, help="Path to payloads.jsonl")
    parser.add_argument("--out", type=Path, required=True, help="Output JSON bundle path")
    parser.add_argument("--run", type=int, default=1, help="Run number to export (default: 1)")
    args = parser.parse_args(argv)
    items = build_prose_eval_file(args.payloads, args.out, run=args.run)
    print(json.dumps({"items": len(items), "out": str(args.out)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
