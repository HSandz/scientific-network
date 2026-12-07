"""Retrieve the frozen R15 development frame, pool excerpts, and score judgments."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime
import json
from pathlib import Path
from random import Random
from time import perf_counter
from typing import Any

import numpy as np

from scientific_network.rag.chunk_index import ChunkIndex, digest, load_config, load_embedder, paper_links
from scientific_network.rag.linking import linked_subject_ids
from scientific_network.rag.sqlite_vectors import SQLiteVectorStore
from scientific_network.rag.tools import InMemoryGraphBackend, RAGToolset
from ask_retrieval_dev import jsonl


SYSTEMS = ("rag-v1", "v2-vector", "v2-hybrid", "v2-guided")


def write_json(path: Path, value: Any) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def distinct(records: list[dict], limit: int) -> list[dict]:
    papers = {}
    for row in records:
        papers.setdefault(row["metadata"]["paper_id"], row)
        if len(papers) == limit:
            break
    return list(papers.values())


def group_gold(links: dict[str, set[str]], subjects: list[list[str]], abstracts: set[str]) -> set[str]:
    return {paper for paper, linked in links.items() if paper in abstracts
            and all(linked.intersection(slot) for slot in subjects)}


def ndcg(gains, ideal, k=10) -> float:
    def dcg(values):
        return sum((2 ** grade - 1) / np.log2(i + 2) for i, grade in enumerate(values[:k]))

    denominator = dcg(sorted(ideal, reverse=True))
    return float(dcg(gains) / denominator) if denominator else 0.0


def build_blind(rankings: list[dict], root: Path, chunk_size: int) -> None:
    entries: dict[tuple, dict] = {}
    seen: dict[tuple, list[dict]] = defaultdict(list)
    for query in rankings:
        for system, result in query["systems"].items():
            for rank, hit in enumerate(result["hits"], 1):
                key = (query["id"], hit["paper_id"], " ".join(hit["chunk"].split()))
                entries.setdefault(key, {"question": query["question"], "chunk": hit["chunk"]})
                seen[key].append({"system": system, "rank": rank})
    shuffled = list(entries)
    Random(1503).shuffle(shuffled)
    blind, private = root / "blind", root / "private"
    blind.mkdir(parents=True, mode=0o700)
    private.mkdir(mode=0o700)
    key = {}
    items = []
    for i, (qid, paper, chunk) in enumerate(shuffled, 1):
        opaque = f"{i:04x}"
        items.append({"id": opaque, **entries[qid, paper, chunk]})
        key[opaque] = {"question_id": qid, "paper_id": paper, "placements": seen[qid, paper, chunk]}
    write_json(private / "key.json", key)
    for start in range(0, len(items), chunk_size):
        write_json(blind / f"chunk-{start // chunk_size + 1:02}.json", items[start:start + chunk_size])
    print(f"Blind pool: {len(items)} distinct question/paper/chunk records, {(len(items) + chunk_size - 1) // chunk_size} chunks")


def retrieve(args) -> dict:
    cfg = load_config(args.config)
    model = load_embedder(cfg["embeddings"])
    index = ChunkIndex(args.rag_v2, cfg)
    v1 = SQLiteVectorStore(args.rag_v1)
    frozen = json.loads((args.frame / "manifest.json").read_bytes())
    if digest(args.frame / "questions.jsonl") != frozen["questions.jsonl"] or any(
        digest(getattr(args, name)) != frozen["sources"][name] for name in ("graph", "texts")
    ):
        raise ValueError("retrieval inputs differ from the frozen development frame")
    graph = json.loads(args.graph.read_bytes())
    toolset = RAGToolset(InMemoryGraphBackend(graph))
    links = paper_links(graph)
    titles = {n["id"]: n["name"] for n in graph["nodes"] if n["label"] == "Paper"}
    abstracts = {r["id"] for r in jsonl(args.texts) if r["text"].partition("\n")[2].strip()}
    frame = list(jsonl(args.frame / "questions.jsonl"))
    if len(frame) != 40:
        raise ValueError("expected forty frozen questions")

    def encode(text):
        return model.encode([text], normalize_embeddings=True, show_progress_bar=False)[0]

    def search(system, query, vector, limit, subjects):
        if system == "rag-v1":
            candidates = v1.search("abstract_chunk", vector, top_k=8 * limit)
            if len(distinct(candidates, limit)) < limit and len(candidates) == 8 * limit:
                candidates = v1.search("abstract_chunk", vector, top_k=12_000)
        elif system == "v2-guided":
            candidates = index.guided_search(query, vector, 2 * limit, subjects=subjects)
        else:
            candidates = index.search(query, vector, 2 * limit, hybrid=system == "v2-hybrid")
        return distinct(candidates, limit)

    warm_query = "research papers"
    warm_vec = encode(warm_query)
    toolset.find_mentions(warm_query)
    for system in SYSTEMS:
        search(system, warm_query, warm_vec, 10, ())
    rankings = []
    for i, case in enumerate(frame):
        q = case["question"]
        start = perf_counter()
        vector = encode(q)
        encoding_ms = (perf_counter() - start) * 1000
        start = perf_counter()
        subjects = linked_subject_ids(toolset.find_mentions(q))
        linking_ms = (perf_counter() - start) * 1000
        gold = group_gold(links, case["subjects"], abstracts)
        systems = {}
        ordered = SYSTEMS[i % len(SYSTEMS):] + SYSTEMS[:i % len(SYSTEMS)]
        for system in ordered:
            start = perf_counter()
            best = search(system, q, vector, 10, subjects)
            latency = (perf_counter() - start) * 1000 + encoding_ms
            if system == "v2-guided":
                latency += linking_ms
            found = []
            for row in best:
                metadata = row["metadata"]
                paper = metadata["paper_id"]
                text = row["text"]
                found.append({"paper_id": paper, "year": metadata["year"],
                              "chunk": f"{titles[paper]}\n{text}" if system == "rag-v1" else text})
            binary = [int(r["paper_id"] in gold) for r in found]
            recall = None
            if 0 < len(gold) <= 50:
                wide = search(system, q, vector, 50, subjects)
                recall = sum(row["metadata"]["paper_id"] in gold for row in wide) / len(gold)
            systems[system] = {"hits": found, "latency_ms": latency, "proxy_p10": sum(binary) / 10,
                               "proxy_ndcg10": ndcg(binary, [1] * min(len(gold), 10)), "recall50": recall}
        rankings.append({**case, "linked": subjects, "link_ms": linking_ms, "proxy_count": len(gold),
                         "systems": systems})
    write_json(args.out / "rankings.json", rankings)
    build_blind(rankings, args.out / "pool", args.chunk_size)
    return {
        "head": args.head, "measured_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "frame_sha256": digest(args.frame / "manifest.json"), "v1_sha256": digest(args.rag_v1),
        "v2_manifest_sha256": digest(args.rag_v2 / "manifest.json"), "questions": len(rankings),
    }


def read_grades(paths, keys):
    grades = {}
    for path in paths:
        for row in json.loads(path.read_bytes())["verdicts"]:
            opaque, grade = row["id"], row["grade"]
            if opaque not in keys or opaque in grades or type(grade) is not int or grade not in (0, 1, 2):
                raise ValueError(f"invalid or duplicate grade {opaque} in {path}")
            grades[opaque] = grade
    if grades.keys() != keys.keys():
        raise ValueError("incomplete blinded grades")
    return grades


def score(root):
    rankings = json.loads((root / "rankings.json").read_bytes())
    keys = json.loads((root / "pool/private/key.json").read_bytes())
    by_grader = {g: read_grades(sorted((root / "eval" / g).glob("chunk-*/verdicts.json")), keys) for g in ("a", "b")}
    ideal = defaultdict(dict)
    ranked = {}
    for opaque, key in keys.items():
        for grader, scores in by_grader.items():
            qid, paper, grade = key["question_id"], key["paper_id"], scores[opaque]
            ideal[grader, qid][paper] = max(grade, ideal[grader, qid].get(paper, 0))
            for position in key["placements"]:
                ranked[grader, qid, position["system"], position["rank"]] = grade
    template = [q for q in rankings if q["group"] == "templated"]
    linker = {
        "templated": len(template),
        "linked": sum(bool(q["linked"]) for q in template),
        "gold_in_links": sum(q["subjects"][0][0] in q["linked"] for q in template),
        "gold_first": sum(q["linked"][:1] == q["subjects"][0] for q in template),
        "exact": sum(q["linked"] == q["subjects"][0] for q in template),
    }

    def mean(values):
        return float(np.mean(values))

    metrics = {}
    per_question = {}
    for system in SYSTEMS:
        samples = [q["systems"][system] for q in rankings]
        latency = [r["latency_ms"] for r in samples]
        recall = [r["recall50"] for r in samples if r["recall50"] is not None]
        years = Counter(r["year"] for sample in samples for r in sample["hits"])
        per_question[system] = {}
        for query in rankings:
            qid = query["id"]
            count = len(query["systems"][system]["hits"])
            per_question[system][qid] = {}
            for grader in by_grader:
                grades = [ranked[grader, qid, system, rank] for rank in range(1, count + 1)]
                per_question[system][qid][grader] = {
                    "p10": sum(g >= 1 for g in grades) / 10,
                    "ndcg10": ndcg(grades, list(ideal[grader, qid].values())),
                }
        judged = [v for pair in per_question[system].values() for v in pair.values()]
        metrics[system] = {
            "proxy_p10": mean([r["proxy_p10"] for r in samples]),
            "proxy_ndcg10": mean([r["proxy_ndcg10"] for r in samples]),
            "proxy_recall50": mean(recall) if recall else None, "recall50_queries": len(recall),
            "judged_p10": mean([r["p10"] for r in judged]),
            "judged_ndcg10": mean([r["ndcg10"] for r in judged]),
            "per_grader": {
                g: {field: mean([pair[g][field] for pair in per_question[system].values()])
                    for field in ("p10", "ndcg10")} for g in by_grader
            },
            "median_ms": float(np.median(latency)), "p95_ms": float(np.percentile(latency, 95)),
            "year_counts": dict(sorted(years.items())), "retrieved_papers": sum(years.values()),
        }
    pairs = [(by_grader["a"][key], by_grader["b"][key]) for key in keys]
    a, b = [Counter(g) for g in zip(*pairs, strict=True)]
    agreement = sum(l == r for l, r in pairs) / len(pairs)
    chance = sum(a[g] * b[g] for g in (0, 1, 2)) / len(pairs) ** 2
    rng = np.random.default_rng(1502)
    resamples = rng.integers(0, len(rankings), (10_000, len(rankings)))
    baseline = per_question["rag-v1"]
    for system in SYSTEMS[1:]:
        differences = np.array([
            mean([pair[g]["ndcg10"] - baseline[qid][g]["ndcg10"] for g in by_grader])
            for qid, pair in per_question[system].items()
        ])
        metrics[system]["paired_ndcg_difference"] = mean(differences)
        metrics[system]["paired_ndcg_ci95"] = np.percentile(differences[resamples].mean(axis=1), [2.5, 97.5]).tolist()
    best = max(SYSTEMS[1:], key=lambda name: (metrics[name]["judged_ndcg10"], metrics[name]["proxy_p10"]))
    passes = {field: metrics[best][field] >= metrics["rag-v1"][field]
              for field in ("judged_ndcg10", "proxy_p10")}
    return {"assessment": "AI-assessed", "systems": metrics, "linker": linker, "pool_size": len(pairs),
            "agreement": agreement, "kappa": (agreement - chance) / (1 - chance) if chance < 1 else None,
            "best": best, "adopt": best if all(passes.values()) else None, "checks": passes,
            "per_question": per_question}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("retrieve")
    for key in ("frame", "graph", "texts", "config", "rag-v1", "rag-v2", "out"):
        run.add_argument(f"--{key}", type=Path, required=True)
    run.add_argument("--head", required=True)
    run.add_argument("--chunk-size", type=int, default=64)
    grade = sub.add_parser("score")
    grade.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "retrieve":
        args.out.mkdir(parents=True, exist_ok=False)
        result = retrieve(args)
        write_json(args.out / "metadata.json", result)
    else:
        result = score(args.out)
        write_json(args.out / "results.json", result)
    print(json.dumps({k: v for k, v in result.items() if k != "per_question"}, indent=2))


if __name__ == "__main__":
    main()
