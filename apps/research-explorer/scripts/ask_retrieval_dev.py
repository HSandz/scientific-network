"""Generate the frozen retrieval-dev-v1 frame and its unscored Ask suite."""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from random import Random

from scientific_network.rag.chunk_index import digest, paper_links


SEED = 1501
KINDS = ("Method", "Task", "Dataset")
BANDS = ("low", "mid", "high")
TEMPLATES = {
    "Method": ("What do papers say about {name}?", "What is {name} used for?"),
    "Task": ("What do papers say about {name}?", "Which approaches address {name}?"),
    "Dataset": ("What do papers say about {name}?", "What is {name} used for?"),
}
ASK_SUBJECTS = {
    "entity-2": [["method:3b092cae8d3d0380"]],
    "text-1": [["method:3b092cae8d3d0380"], ["method:Q107750691"]],
    "text-2": [["task:86e15a3ee5911d7d"]],
    "text-3": [["method:Q110797734", "task:Q110797734"]],
}


def jsonl(path):
    with path.open(encoding="utf-8") as source:
        yield from (json.loads(line) for line in source if line.strip())


def generate(graph, abstracts, ask):
    links = paper_links(graph)
    counts = Counter(subject for pid in abstracts for subject in links.get(pid, ()))
    nodes = {node["id"]: node for node in graph["nodes"]}
    cases = [{
        "id": row["id"], "question": row["question"],
        "subjects": ASK_SUBJECTS[row["id"]], "group": "ask",
    } for row in ask if row["id"] in ASK_SUBJECTS]
    if {c["id"] for c in cases} != set(ASK_SUBJECTS):
        raise ValueError("missing a registered Ask question")
    rng = Random(SEED)
    for kind in KINDS:
        eligible = sorted((eid for eid in counts if nodes[eid]["label"] == kind),
                          key=lambda eid: (counts[eid], eid))
        for i, band in enumerate(BANDS):
            sampled = rng.sample(eligible[i * len(eligible) // 3:(i + 1) * len(eligible) // 3], 4)
            for eid in sampled:
                question = rng.choice(TEMPLATES[kind]).format(name=nodes[eid]["name"])
                cases.append({
                    "id": f"retrieval-{len(cases) - 3:02d}", "question": question,
                    "subjects": [[eid]], "group": "templated", "kind": kind,
                    "band": band, "linked_abstracts": counts[eid],
                })
    if len({row["question"] for row in cases}) != len(cases):
        raise ValueError("the generated frame contains repeated questions")
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("graph", "texts", "ask", "out"):
        parser.add_argument(f"--{key}", type=Path, required=True)
    args = parser.parse_args()
    graph = json.loads(args.graph.read_bytes())
    abstracts = {r["id"] for r in jsonl(args.texts) if r["text"].partition("\n")[2].strip()}
    cases = generate(graph, abstracts, jsonl(args.ask))
    manifest = {
        "version": "retrieval-dev-v1", "seed": SEED, "graph_version": graph["graph_version"],
        "sources": {key: digest(getattr(args, key)) for key in ("graph", "texts", "ask")},
        "count": len(cases),
    }
    for filename, records in (
        ("questions.jsonl", cases),
        ("ask-suite.jsonl", [{"id": row["id"], "question": row["question"], "expect": {}} for row in cases]),
    ):
        data = "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in records)
        (args.out / filename).open("x", encoding="utf-8").write(data)
        manifest[filename] = sha256(data.encode()).hexdigest()
    (args.out / "manifest.json").open("x", encoding="utf-8").write(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
