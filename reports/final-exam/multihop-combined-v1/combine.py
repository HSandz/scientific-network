"""Build ``multihop-combined-v1`` from its two parts and score the stored thinking runs with one rule. No model is run.

    uv run python reports/final-exam/multihop-combined-v1/combine.py

Right: the answer data is fully right and the text does not say that the data is missing. Unfinished counts as wrong.
"""
import json
import sys
from math import comb
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps/research-explorer/scripts"))
import ask_multihop_eval as check  # noqa: E402

REPORTS, MANIFESTS = ROOT / "reports/final-exam", ROOT / "data/manifests"


def rows() -> list[dict]:
    out = []
    runs = [{r["id"]: r for r in check.read(next((REPORTS / "multihop-experiments-v1/results").glob(f"thinking-{x}-*.jsonl")))}
            for x in ("base", "new")]
    for path in check.ALL_CASES:
        for c in check.read(path):
            if c["split"] == "demo":
                continue
            off, on = (run[c["id"]] for run in runs)
            out.append({"id": c["id"], "part": "chain", "source": path.parent.name, "multi_hop": c["hops"] > 1, "question": c["question"],
                        "answer": c["answer_names"] or c["value"], "off": off["right"], "on": on["right"], "on_unfinished": bool(on["error"])})
    for split in ("dev", "test"):
        off, on = ({r["question_id"]: r for r in check.read(REPORTS / f"multihop-benchmark-v1/{split}/4b-thinking-{x}.jsonl")}
                   for x in ("off", "on"))
        right = lambda r: bool(r) and r["score"] > 0.999 and not check.DENIES.search(r["answer"])  # noqa: E731
        for c in check.read(MANIFESTS / f"multihop-benchmark-v1/{split}.jsonl"):
            q, a = c["question_id"], c["reference_answer"]
            out.append({"id": q, "part": "templates", "source": f"multihop-benchmark-v1/{split}", "multi_hop": c["hops"] != "1",
                        "question": c["text"], "answer": [x["name"] for x in a] if isinstance(a, list) else a,
                        "off": right(off[q]), "on": right(on.get(q)), "on_unfinished": q not in on})
    return out


def line(name: str, part: list[dict]) -> str:
    off, on, n = sum(r["off"] for r in part), sum(r["on"] for r in part), len(part)
    better, worse = sum(r["on"] and not r["off"] for r in part), sum(r["off"] and not r["on"] for r in part)
    p = min(1.0, 2 * sum(comb(better + worse, k) for k in range(min(better, worse) + 1)) / 2 ** (better + worse))
    return (f"| {name} | {n} | {off} ({off / n:.1%}) | {on} ({on / n:.1%}) | {better} / {worse} | "
            f"{'< 0.001' if p < 0.001 else f'{p:.3f}'} | {sum(r['on_unfinished'] for r in part)} |")


def main() -> None:
    data = rows()
    write = lambda path, keys: path.write_text(  # noqa: E731
        "".join(json.dumps({k: r[k] for k in keys}, ensure_ascii=False) + "\n" for r in data), encoding="utf-8")
    write(MANIFESTS / "multihop-combined-v1/questions.jsonl", ("id", "part", "source", "multi_hop", "question", "answer"))
    write(REPORTS / "multihop-combined-v1/thinking-4b.jsonl", ("id", "part", "multi_hop", "off", "on", "on_unfinished"))
    print("| Questions | n | off | on | better / worse | sign test p | unfinished on |\n|---|---|---|---|---|---|---|")
    for name, part in (("**All**", data), ("chain part", [r for r in data if r["part"] == "chain"]),
                       ("templates part", [r for r in data if r["part"] == "templates"])):
        print(line(name, part))
        print(line(f"{name}, multi-hop", [r for r in part if r["multi_hop"]]))
        print(line(f"{name}, single", [r for r in part if not r["multi_hop"]]))


if __name__ == "__main__":
    main()
