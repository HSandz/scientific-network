"""Freeze development-only paper relevance proxies, then measure offline retrieval."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re
from time import perf_counter

import numpy as np

from scientific_network.rag.chunk_index import ChunkIndex, digest, load_config, load_embedder, paper_links
from scientific_network.rag.sqlite_vectors import SQLiteVectorStore


CONTRASTIVE = "method:3b092cae8d3d0380"
GNN = "method:Q107750691"
FEW_SHOT = {"task:Q110797734", "method:Q110797734"}
_HALLUCINATION = re.compile(r"\bhallucinat\w*\b", re.I)
_LANGUAGE_MODEL = re.compile(r"\b(?:language models?|llms?)\b", re.I)


def rows(path):
    with path.open(encoding="utf-8") as source:
        yield from (json.loads(line) for line in source if line.strip())


def gold_sets(papers, links, leading_methods_or_topics):
    def select(test):
        return sorted(pid for pid, row in papers.items() if row["abstract"] and test(
            row, links.get(pid, set()),
        ))

    changes = Counter()
    for pid, row in papers.items():
        if row["year"] in (2022, 2024):
            for eid in links.get(pid, ()):
                if eid.startswith("topic:"):
                    changes[eid] += 1 if row["year"] == 2024 else -1
    rising = {eid for eid in sorted(changes, key=lambda e: (-changes[e], e)) if changes[eid] > 0}
    leading_risers = set(sorted(rising, key=lambda e: (-changes[e], e))[:5])
    return {
        "qa-v1-d017": select(lambda p, e: p["venue_id"] == "venue:ijcai" and p["year"] == 2022
                             and bool(e & leading_methods_or_topics)),
        "qa-v1-d018": select(lambda p, e: p["year"] in (2022, 2024) and bool(e & leading_risers)),
        "qa-v1-d019": select(lambda p, e: "topic:trustworthy-ml" in e),
        "qa-v1-d020": select(lambda p, e: p["year"] in (2021, 2023) and "topic:graph-ml" in e
                             and any(i.startswith("method:") for i in e)),
        "entity-2": select(lambda p, e: CONTRASTIVE in e and any(i.startswith("task:") for i in e)),
        "text-1": select(lambda p, e: {CONTRASTIVE, GNN} <= e),
        "text-2": select(lambda p, e: _HALLUCINATION.search(p["abstract"]) and _LANGUAGE_MODEL.search(p["abstract"])),
        "text-3": select(lambda p, e: bool(e & FEW_SHOT) and any(
            i.startswith("method:") and i not in FEW_SHOT for i in e
        )),
    }


def prepare(args):
    qa = {r["question_id"]: r for r in rows(args.questions)
          if r.get("split") == "development" and r.get("hops") == "global"}
    if set(qa) != {f"qa-v1-d{i:03d}" for i in range(17, 21)}:
        raise ValueError("development global/trend suite differs from the registered four cases")
    ref = next(r["reference_answer"] for r in rows(args.references)
               if r.get("split") == "development" and r["question_id"] == "qa-v1-d017")
    directions = {r["id"] for key in ("top_methods_by_share", "top_topics_by_share") for r in ref[key]}
    ask = {r["id"]: r["question"] for r in rows(args.ask) if r["category"] == "text" or r["id"] == "entity-2"}
    questions = {key: (("qa-trend" if r["intent"] == "trend" else "qa-global"), r["text"]) for key, r in qa.items()}
    questions.update({key: ("ask-text", value) for key, value in ask.items()})
    papers = {r["id"]: {**r, "abstract": r["text"].partition("\n")[2].strip()} for r in rows(args.texts)}
    graph = json.loads(args.graph.read_bytes())
    gold = gold_sets(papers, paper_links(graph), directions)
    if set(gold) != set(questions) or not all(gold.values()):
        raise ValueError("a registered development case is missing or has no relevance proxies")
    return {
        "version": "rag-retrieval-dev-v1",
        "sources": {key: digest(getattr(args, key)) for key in ("questions", "references", "ask", "texts", "graph")},
        "cases": [{"id": key, "group": group, "query": text, "relevant_papers": gold[key]}
                  for key, (group, text) in questions.items()],
    }


def top_papers(results, k=10):
    return list(dict.fromkeys(record["metadata"]["paper_id"] for record in results))[:k]


def recall_at_10(predicted, relevant):
    return len(set(predicted[:10]) & set(relevant)) / len(relevant)


def measure(args):
    frame = json.loads(args.frame.read_bytes())
    if frame["version"] != "rag-retrieval-dev-v1":
        raise ValueError("a registered development frame is required")
    cfg = load_config(args.config)
    model = load_embedder(cfg["embeddings"])
    index = ChunkIndex(args.rag_v2, cfg)
    v1 = SQLiteVectorStore(args.rag_v1)

    def baseline(query, vector):
        candidates = v1.search("abstract_chunk", vector, top_k=80)
        if len(top_papers(candidates)) < 10 and len(candidates) == 80:
            candidates = v1.search("abstract_chunk", vector, top_k=12_000)
        return candidates

    engines = {
        "rag-v1": baseline,
        "v2-vector": lambda q, vec: index.search(q, vec, top_k=20, hybrid=False),
        "v2-hybrid": lambda q, vec: index.search(q, vec, top_k=20),
    }

    def encode(query):
        return model.encode([query], normalize_embeddings=True, show_progress_bar=False)[0]

    warm_query = "research papers"
    warm = encode(warm_query)
    for retrieve in engines.values():
        retrieve(warm_query, warm)
    results = []
    for i, case in enumerate(frame["cases"]):
        query = case["query"]
        start = perf_counter()
        vector = encode(query)
        embedding_ms = (perf_counter() - start) * 1000
        ordered = list(engines.items())
        for name, retrieve in ordered[i % len(engines):] + ordered[:i % len(engines)]:
            start = perf_counter()
            papers = top_papers(retrieve(query, vector))
            latency_ms = (perf_counter() - start) * 1000 + embedding_ms
            results.append({"system": name, "case": case["id"], "group": case["group"],
                            "papers": papers, "gold_count": len(case["relevant_papers"]),
                            "recall_at_10": recall_at_10(papers, case["relevant_papers"]),
                            "latency_ms": latency_ms})
    summaries = {}
    for name in engines:
        summaries[name] = {}
        for group in ("all", "qa-global", "qa-trend", "ask-text"):
            subset = [r for r in results if r["system"] == name and (group == "all" or r["group"] == group)]
            latencies = [r["latency_ms"] for r in subset]
            summaries[name][group] = {
                "questions": len(subset), "recall_at_10": float(np.mean([r["recall_at_10"] for r in subset])),
                "median_ms": float(np.median(latencies)), "p95_ms": float(np.percentile(latencies, 95)),
            }
    return {"frame_sha256": digest(args.frame), "v1_sha256": digest(args.rag_v1),
            "v2_manifest_sha256": digest(args.rag_v2 / "manifest.json"),
            "results": results, "summary": summaries}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("prepare")
    for key in ("questions", "references", "ask", "texts", "graph", "out"):
        build.add_argument(f"--{key}", type=Path, required=True)
    run = commands.add_parser("measure")
    for key in ("frame", "rag-v1", "rag-v2", "config", "out"):
        run.add_argument(f"--{key}", type=Path, required=True)
    args = parser.parse_args()
    result = prepare(args) if args.command == "prepare" else measure(args)
    with args.out.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    if args.command == "measure":
        print(json.dumps(result["summary"], indent=2))
    else:
        print(json.dumps({r["id"]: len(r["relevant_papers"]) for r in result["cases"]}, indent=2))


if __name__ == "__main__":
    main()
