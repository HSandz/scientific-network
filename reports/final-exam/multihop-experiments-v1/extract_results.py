"""Write one compact line per answer of every model run (git-ignored run folders) into ``results/``, and print the table.

    uv run python reports/final-exam/multihop-experiments-v1/extract_results.py

Kept: score, outcome, tool chain and the first 240 characters of the answer. Result rows and excerpts are left out.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "apps/research-explorer/scripts"))
import ask_multihop_eval as check  # noqa: E402

RUNS = ROOT / "reports/runs/WORK-2026-12-10-002"
#: name -> (run folder, commit of "base", commit of "new"); run 6 was never made.
FOLDERS = {"run1": ("", "f69bc3f", "9cc622c"), "run2": ("run2", "f69bc3f", "2bdc7c5"), "run3": ("run3", "77d2a3f", "ee2f255"),
           "run4": ("run4", "d512810", "7e0238e"), "run5": ("run5", "77d2a3f", "6c8b748"),
           "final-v4": ("final-v4", "f69bc3f", "ef7595e"), "run7": ("run7", "dd09c36", "f6682e7"),
           "final-v5": ("final-v5", "f69bc3f", "f6682e7"),
           "thinking": ("thinking", "363987d", "363987d")}  # base: reasoning off, new: reasoning on
CASES = {c["id"]: c for path in check.ALL_CASES for c in check.read(path)}


def answers(source: Path) -> list[dict]:
    """The rows of one run; ``<folder>-rest`` holds the questions that were cut off and run again."""
    rows = check.read(source)
    rest = source.parent.with_name(source.parent.name + "-rest") / source.name
    if rest.exists():
        rows = [r for r in rows if not r.get("error")] + check.read(rest)
        asked = {r["id"] for r in check.read(source.with_name("base-4b.jsonl"))}
        rows += [{"id": i, "run": 0, "error": "not finished"} for i in sorted(asked - {r["id"] for r in rows})]
    return rows


def main() -> None:
    (HERE / "results").mkdir(exist_ok=True)
    print("| run | version | commit | multi-hop right | controls right | not finished |\n|---|---|---|---|---|---|")
    for name, (folder, *commits) in FOLDERS.items():
        for label, commit in zip(("base", "new"), commits):
            source = RUNS / folder / f"{label}-4b.jsonl"
            if not source.exists():
                continue
            lines, marks = [], {"multi": [], "control": []}
            for r in sorted(answers(source), key=lambda r: (r["id"], r["run"])):
                case, done = CASES[r["id"]], not r.get("error")
                right = done and check.correct(case, r)
                if done and case["split"] == "test":
                    marks["multi" if case["hops"] > 1 else "control"].append(right)
                state = r.get("agent") or {}
                lines.append({
                    "id": r["id"], "run": r["run"], "right": right, "outcome": r.get("outcome"), "error": r.get("error"),
                    "rounds": state.get("rounds"), "replanned_chain": state.get("chain_rechecked"),
                    "reported_missing": state.get("reported_incomplete"), "seconds": r.get("seconds"),
                    "answer_steps": r.get("answer_steps"),
                    "steps": [f"{s['step']} {s['tool']} {s['args'].get('by') or ''} {s['status']} from {s['depends_on']}".replace("  ", " ")
                              for s in r.get("steps") or []],
                    "answer": (r.get("answer") or "")[:240]})
            (HERE / "results" / f"{name}-{label}-{commit}.jsonl").write_text(
                "".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines), encoding="utf-8")
            cells = [f"{sum(m)}/{len(m)}" for m in marks.values()]
            print(f"| {name} | {label} | `{commit}` | {cells[0]} | {cells[1]} | {sum(bool(x['error']) for x in lines)} |")


if __name__ == "__main__":
    main()
