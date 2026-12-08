"""Freeze the tie repair from the recorded v1 baseline's selected rankings."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from ask_conversation_eval import selected
from ask_regression import SETS, jsonl


def build(reference: Path) -> bytes:
    lines = (SETS / "conv-dev-v1.jsonl").read_bytes().splitlines(keepends=True)
    old = next(row for row in jsonl(reference) if row["id"] == "tied-researcher-1")
    position = next(json.loads(line)["expect"]["position"] for line in lines
                    if json.loads(line)["id"] == "tied-researcher-2")
    eligible = []
    for step in selected(old["final"]):
        args = step.get("args") or {}
        rows = step.get("rows") or []
        if (step["tool"] != "aggregate" or args.get("by") != "researcher"
                or step.get("metric") != "paper_count" or args.get("filters") or len(rows) < position):
            continue
        target = rows[position - 1]
        if target.get("rank") == position and sum(row.get("rank") == position for row in rows) > 1:
            eligible.append(step)
    if not eligible:
        raise ValueError("no selected unfiltered publication ranking with a displayed tie")
    rank = min(eligible, key=lambda step: step["step"])
    limit = rank["args"].get("limit", len(rank["rows"]))
    for index, line in enumerate(lines):
        row = json.loads(line)
        if row["id"] == "tied-researcher-1":
            row["question"] = f"Rank the top {limit} researchers by number of papers they published in this collection."
            lines[index] = (json.dumps(row, ensure_ascii=False) + "\n").encode()
    return b"".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True)
    args = parser.parse_args()
    path = SETS / "conv-dev-v1.1.jsonl"
    content = build(args.reference)
    path.write_bytes(content)
    path.with_suffix(".sha256").write_text(f"{hashlib.sha256(content).hexdigest()}  {path.name}\n")


if __name__ == "__main__":
    main()
