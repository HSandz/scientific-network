"""Run Ask on ``multihop-benchmark-v1`` and compare two runs question by question.

    python -m scientific_network.evaluation.multihop_benchmark run --split dev --out off.jsonl --graph graph.json
    python -m scientific_network.evaluation.multihop_benchmark run --split dev --out on.jsonl --graph graph.json --thinking
    python -m scientific_network.evaluation.multihop_benchmark compare off.jsonl on.jsonl

The agent gets the question text only. Scores come from ``dev_eval._score_dev_item``, unchanged. A question cut off by
the time limit is recorded as unfinished, not as wrong.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean, median
from typing import Any

from scientific_network.rag import agent
from scientific_network.rag.conversation import MeteredLLM
from scientific_network.rag.dev_eval import _score_dev_item
from scientific_network.rag.llm import LLMClient, LLMConfig

BENCHMARK = Path("data/manifests/multihop-benchmark-v1")
#: As in the app (``navigator_service.THINKING_TOKENS``); the server needs ``--reasoning-budget 1024``.
THINKING_TOKENS = 1024


def read(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def number_in_text(ref: dict[str, Any], answer: str) -> bool | None:
    """Is the right number or year in the answer itself? The standard scorer also credits one found in a result row."""
    if ref["answer_type"] not in ("number", "year"):
        return None
    return int(ref["reference_answer"]) in {int(m) for m in re.findall(r"\b\d+\b", answer.replace(",", ""))}


def run(args: argparse.Namespace) -> None:
    from scientific_network.rag.tools import InMemoryGraphBackend, RAGToolset

    agent.TIME_BUDGET_S = 600.0  # parallel questions wait for each other; the same for every method
    graph = json.loads(args.graph.read_text(encoding="utf-8"))
    toolset = RAGToolset(InMemoryGraphBackend(graph), analysis_dir=Path("reports/final-exam/analysis-v2"),
                         rag_dir=Path("reports/final-exam/rag-v1"), graph_path=None)
    toolset.find_mentions("warm up")
    refs = sorted(read(BENCHMARK / f"{args.split}.jsonl"), key=lambda r: hashlib.sha256(r["question_id"].encode()).hexdigest())
    if args.only:
        refs = [r for r in refs if r["question_id"] in args.only.split(",")]
    part, parts = map(int, args.shard.split("/"))
    refs = refs[part - 1::parts]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    lock, started = threading.Lock(), time.monotonic()

    def one(ref: dict[str, Any]) -> None:
        record = {k: ref[k] for k in ("question_id", "template_id", "hops")} | {"thinking": args.thinking, "model": args.model}
        left = args.limit_s - (time.monotonic() - started)
        t = time.monotonic()
        if left <= 0:
            record["unfinished"] = "not started: time limit"
        else:
            llm = MeteredLLM(LLMClient(LLMConfig(
                base_url=args.url, model=args.model, max_tokens=1200, timeout=left,
                enable_thinking=args.thinking, thinking_tokens=THINKING_TOKENS)))
            try:
                got = agent.run_ask(ref["text"], toolset=toolset, llm=llm)
                answer = got.get("answer") or ""
                record |= {
                    "score": _score_dev_item(ref, got)["score"], "number_in_text": number_in_text(ref, answer),
                    "outcome": got.get("outcome"), "answer": answer, "answer_steps": got.get("answer_steps"),
                    "steps": [{k: s.get(k) for k in ("step", "tool", "args", "status", "depends_on", "total_count")}
                              | {"rows": s["rows"][:10]} for s in got["steps"]]}
            except Exception as problem:  # noqa: BLE001 - one failed question must not lose the others
                late = args.limit_s - (time.monotonic() - started) <= 1
                record |= {"unfinished": "time limit"} if late else {"score": 0.0, "error": f"{type(problem).__name__}: {problem}"[:300]}
            record["tokens"] = llm.tokens
        record["seconds"] = round(time.monotonic() - t, 1)
        with lock, args.out.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")
        print("thinking" if args.thinking else "plain", record["question_id"], record.get("score"), record["seconds"],
              record.get("unfinished") or record.get("error") or "", flush=True)

    with ThreadPoolExecutor(args.workers) as pool:
        list(pool.map(one, refs))


def interval(differences: list[float], rounds: int = 10_000) -> tuple[float, float]:
    """Paired bootstrap 95% interval of the mean difference."""
    rng = random.Random(7)
    means = sorted(mean(rng.choices(differences, k=len(differences))) for _ in range(rounds))
    return means[int(0.025 * rounds)], means[int(0.975 * rounds)]


def compare(a: list[dict[str, Any]], b: list[dict[str, Any]]) -> str:
    """Method ``a`` against ``b``, on the questions both finished."""
    first, second = ({r["question_id"]: r for r in rows if "score" in r} for rows in (a, b))
    both = sorted(first.keys() & second.keys())
    asked = len({r["question_id"] for r in (*a, *b)})  # a question killed at the time limit leaves no row
    lines = ["| Questions | n | before | after | difference [95% interval] | better / worse | fully right |", "|---|---|---|---|---|---|---|"]
    groups = [("All", both), ("Multi-hop", [q for q in both if first[q]["hops"] != "1"])]
    groups += [(f"{h} hop", [q for q in both if first[q]["hops"] == h]) for h in "123"]
    for name, ids in groups:
        if not ids:
            continue
        x, y = [first[q]["score"] for q in ids], [second[q]["score"] for q in ids]
        d = [v - u for u, v in zip(x, y)]
        low, high = interval(d)
        lines.append(f"| {name} | {len(ids)} | {mean(x):.3f} | {mean(y):.3f} | {mean(d):+.3f} [{low:+.3f}, {high:+.3f}] "
                     f"| {sum(v > 1e-9 for v in d)} / {sum(v < -1e-9 for v in d)} | {sum(v > 0.999 for v in x)} -> {sum(v > 0.999 for v in y)} |")
    for name, rows in (("before", a), ("after", b)):
        done = [r for r in rows if "score" in r]
        numbers = [r["number_in_text"] for r in done if r.get("number_in_text") is not None]
        lines.append(f"\n{name}: {len(done)} finished, {asked - len(done)} unfinished, {sum('error' in r for r in done)} errors; "
                     f"number or year in the text {sum(numbers)}/{len(numbers)}; median {median(r['seconds'] for r in done):.0f} s, "
                     f"{median(r['tokens'] for r in done):.0f} tokens")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(required=True, dest="command")
    r = commands.add_parser("run")
    r.add_argument("--split", choices=("dev", "test"), required=True)
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--graph", type=Path, default=Path("data/processed/enriched-graph-v3-public/graph.json"))
    r.add_argument("--url", default="http://127.0.0.1:8080/v1")
    r.add_argument("--model", default="qwen3.5-4b-q4_k_m")
    r.add_argument("--thinking", action="store_true")
    r.add_argument("--shard", default="1/1")
    r.add_argument("--only", default="", help="comma-separated question IDs, to finish a run that was cut off")
    r.add_argument("--workers", type=int, default=1)
    r.add_argument("--limit-s", type=float, default=36_000)
    c = commands.add_parser("compare")
    c.add_argument("before", type=Path)
    c.add_argument("after", type=Path)
    args = parser.parse_args()
    if args.command == "run":
        run(args)
    else:
        print(compare(read(args.before), read(args.after)))


if __name__ == "__main__":
    main()
