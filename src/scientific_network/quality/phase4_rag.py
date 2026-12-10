"""Build candidate-only GraphRAG artifacts with deterministic text and local vectors."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

import numpy as np

from scientific_network.collect.storage import read_config, write_json
from scientific_network.enrich.textutil import paper_text
from scientific_network.quality.phase1 import json_lines, require
from scientific_network.quality.phase3 import CORRECTIVE, load, verify
from scientific_network.quality.phase4_binding import BINDING, GRAPH, GRAPH_SHA, GRAPH_VERSION, package
from scientific_network.quality.phase4_sources import hash_text, unique
from scientific_network.quality.provenance import execution_receipt, sha256_file
from scientific_network.rag.index import _collect_n1_n2_communities, build_entity_descriptions, build_research_communities, extract_annotated_chunks
from scientific_network.rag.sqlite_vectors import SQLiteVectorStore

CONFIG = Path("configs/rag-phase4-candidate-v1.yaml")
METHOD = "rag-phase4-candidate-v1"
ORG_WIKI = Path("data/interim/enrichment-v1/org-wikipedia.json")
VECTOR_KINDS = {"community_report": "RagReport", "entity_description": "RagEntityDesc", "abstract_chunk": "RagChunk"}
QUARANTINE_MANIFEST = CORRECTIVE / "candidate-change-manifest.json"
SOURCE_REQUIRED = {"texts.jsonl", "accepted-works.jsonl", "text-provenance.jsonl", "source-quarantine.jsonl",
                   "ledger.sqlite", "affiliations.json.gz"}
ANALYSIS_REQUIRED = {"smallworld/smallworld.json", "smallworld/degree-tail.json", "smallworld/evolution.json",
                     "smallworld/summary.csv", "run-metadata.json", "analysis-config.json", "sanity-v4.json",
                     "ranking/personalized-pagerank.json", "ranking/scores-N4.csv.gz",
                     "communities/membership-N1.csv.gz", "communities/membership-N2.csv.gz",
                     "communities/communities-N1.json", "communities/communities-N2.json",
                     "trends/display-aliases.json", "trends/trends-summary.json",
                     *(f"trends/trends-{k}.csv" for k in ("topic", "method", "task", "dataset"))}
LOCAL_MODEL = {"model_name": "sentence-transformers/all-MiniLM-L6-v2",
               "revision": "1110a243fdf4706b3f48f1d95db1a4f5529b4d41", "dimension": 384}


def checked_corpus(source, graph, quarantine):
    papers = {n["id"]: n for n in graph["nodes"] if n["label"] == "Paper"}
    texts = unique((r for _, r in json_lines(source / "texts.jsonl")), "id")
    works = unique((r for _, r in json_lines(source / "accepted-works.jsonl")), "paper_id")
    lineage = unique((r for _, r in json_lines(source / "text-provenance.jsonl")), "paper_id")
    require(papers.keys() == texts.keys() == works.keys() == lineage.keys() and quarantine <= papers.keys(),
            "candidate corpus population differs")
    for pid, row in texts.items():
        work = works[pid]
        oa = work["openalex"]
        paper = papers[pid]
        title = paper["name"]
        require(row["title"] == work["official_title"] == title and row["year"] == work["year"] == paper["properties"]["year"]
                and row["venue_id"] == work["venue_id"] and work["official_url"] == paper["properties"]["official_url"],
                "candidate paper fields differ from graph")
        require(hash_text(row["text"]) == lineage[pid]["candidate_text_sha256"], "candidate text provenance differs")
        if pid in quarantine:
            require(oa is None and row["text"] == title and lineage[pid]["eligible_work_id"] is None,
                    f"quarantined paper has nonofficial text or metadata: {pid}")
        else:
            require(oa is not None and set(oa) == {"id", "abstract"}
                    and oa["id"] == lineage[pid]["eligible_work_id"]
                    and oa["id"].rsplit("/", 1)[1] == paper["properties"]["openalex_id"]
                    and row["text"] == paper_text(title, oa["abstract"]), f"accepted work projection differs: {pid}")
    return texts


def annotate_chunks(chunks, texts, graph):
    supported = defaultdict(set)
    for edge in graph["edges"]:
        if edge["relation"] in {"USES_METHOD", "ADDRESSES_TASK", "USES_DATASET"}:
            supported[edge["source_id"]].add(edge["target_id"])
    offsets = {}
    for chunk in chunks:
        pid = chunk["paper_id"]
        text = texts[pid]["text"]
        if pid not in offsets:
            spans = []
            cursor = 0
            for sent in re.split(r"(?<=[.!?])\s+", text):
                start = text.index(sent, cursor)
                cursor = start + len(sent)
                stripped = sent.strip()
                if len(stripped) >= 30:
                    left = start + len(sent) - len(sent.lstrip())
                    spans.append((left, left + min(len(stripped), 500)))
            offsets[pid] = spans
        prefix, index = chunk["id"].rsplit("#s", 1)
        start, end = offsets[pid][int(index)]
        require(prefix == pid and text[start:end] == chunk["text"] and chunk["entity_ids"]
                and set(chunk["entity_ids"]) <= supported[pid], f"unbound chunk: {chunk['id']}")
        chunk.update({"spans": [[start, end]], "text_sha256": hash_text(text),
                      "graph_version": GRAPH_VERSION, "source_snapshot": "texts.jsonl"})


def structural_reports(research, collaboration, config, nodes):
    communities = research["communities"]
    require(all(c["community_id"] == i and set(c["children"]) <= communities.keys()
                and (not c["parent_id"] or c["parent_id"] in communities)
                and c["size"] == len(unique(c["members"], "id"))
                and all(m["id"] in nodes and nodes[m["id"]]["label"] == m["label"] for m in c["members"])
                for i, c in communities.items()), "candidate research hierarchy contains foreign IDs")
    minimum = config["communities"]["research_graph"]["min_members_for_report"]
    eligible = [c for _, c in sorted(communities.items()) if c["size"] >= minimum] + collaboration
    reports = []
    for row in eligible:
        if not row["top_papers"]:
            continue
        first = row["top_papers"][:4]
        ids = [p["id"] for p in first]
        require(all(nodes[p["id"]]["label"] == "Paper" and nodes[p["id"]]["name"] == p["title"]
                    for p in row["top_papers"]), "community report references foreign papers")
        network = row["network"]
        kind = {"N1": "researchers", "N2": "organizations", "research": "research subjects"}[network]
        terms = [n["name"] for n in row.get("top_entities", [])[:2]]
        title = " / ".join(terms) if terms else f"{kind.capitalize()} community {row['community_id'].split(':')[-1]}"
        summary = f"The community contains {row['size']} {kind} and is associated with {row['paper_count']} distinct corpus papers."
        reports.append({**{k: row[k] for k in ("community_id", "network", "level", "size", "paper_count")},
                        "title": title, "summary": summary,
                        "key_findings": [{"claim": "Representative corpus papers in the community.", "paper_ids": ids}],
                        "centrality_rating": None, "centrality_rationale": None, "model": None,
                        "ai_generated_label": config["reports"]["ai_generated_label"],
                        "generation_method": "deterministic_template", "prompt_version": config["reports"]["prompt_version"],
                        "input_sha256": hash_text(json.dumps(row, sort_keys=True, ensure_ascii=False))})
    unique(reports, "community_id")
    return reports


def vector_records(reports, descriptions, chunks):
    yield from (("community_report", r["community_id"],
                 f"{r['title']}. {r['summary']} " + " ".join(k["claim"] for k in r["key_findings"]),
                 {**{k: r[k] for k in ("network", "level", "title", "centrality_rating")},
                  "paper_ids": [p for f in r["key_findings"] for p in f["paper_ids"]]}) for r in reports)
    yield from (("entity_description", d["id"], f"{d['name']} ({d['label']}): {d['description']}",
                 {k: d[k] for k in ("label", "name", "source_kind", "provenance_label")}) for d in descriptions)
    yield from (("abstract_chunk", c["id"], c["text"],
                 {k: c[k] for k in ("paper_id", "year", "entity_ids", "spans", "text_sha256")}) for c in chunks)


def model_hashes(snapshot, config):
    if not snapshot.is_dir() or snapshot.name != config["revision"]:
        raise FileNotFoundError("the pinned local MiniLM snapshot is unavailable")
    names = {str(p.relative_to(snapshot)): sha256_file(p)
             for p in sorted(snapshot.rglob("*")) if p.is_file() and p.name != "README.md"}
    required = {"model.safetensors", "tokenizer.json", "config.json", "modules.json", "1_Pooling/config.json"}
    if not required <= names.keys():
        raise FileNotFoundError("the pinned local MiniLM snapshot is incomplete")
    return names


def build_vectors(path, entries, config, snapshot):
    from sentence_transformers import SentenceTransformer

    files = model_hashes(snapshot, config)
    model = SentenceTransformer(str(snapshot), local_files_only=True, device="cpu",
                                model_kwargs={"use_safetensors": True})
    texts = [row[2] for row in entries]
    matrix = model.encode(texts, batch_size=config["batch_size"], normalize_embeddings=True, show_progress_bar=False)
    require(matrix.shape == (len(entries), config["dimension"]) and np.isfinite(matrix).all()
            and np.allclose(np.linalg.norm(matrix, axis=1), 1, atol=1e-6), "invalid candidate embeddings")
    records = [{"kind": kind, "id": rid, "text": text, "embedding": vector,
                "metadata": {**meta, "graph_version": GRAPH_VERSION, "index_version": METHOD,
                             "content_sha256": hash_text(text)}}
               for (kind, rid, text, meta), vector in zip(entries, matrix, strict=True)]
    store = SQLiteVectorStore(path)
    counts = store.write(records, dim=config["dimension"])
    population, content, searches = {}, {}, {}
    for kind in VECTOR_KINDS:
        items, vectors = store.load_kind(kind)
        expected = {r["id"]: r for r in records if r["kind"] == kind}
        require({r["id"] for r in items} == expected.keys() and np.isfinite(vectors).all()
                and np.allclose(np.linalg.norm(vectors, axis=1), 1, atol=1e-6)
                and all(r["text"] == expected[r["id"]]["text"] and r["metadata"] == expected[r["id"]]["metadata"]
                        for r in items), "candidate vector roundtrip differs")
        population[kind] = hash_text("\n".join(r["id"] for r in items))
        content[kind] = hash_text("\n".join(r["metadata"]["content_sha256"] for r in items))
        vector = model.encode([items[0]["text"]], normalize_embeddings=True, show_progress_bar=False)[0]
        hits = store.search(kind, vector, top_k=20)
        require(hits[0]["score"] > 0.9999 and any(h["id"] == items[0]["id"] for h in hits), "embedding retrieval failed")
        searches[kind] = {"query_id": items[0]["id"], "top_score": hits[0]["score"],
                          "expected_id_in_top_20": True}
    require(files == model_hashes(snapshot, config), "local embedding model changed during build")
    return {"model_files_sha256": files, "counts": counts, "id_populations_sha256": population,
            "content_sha256": content, "embedding_lookup_checks": searches, "normalization": "float32 L2"}


def build(source, analysis, output, snapshot):
    source_report = package(source, "phase4-sources-v1", {"candidate-local-restricted"}, SOURCE_REQUIRED)
    analysis_report = package(analysis, "analysis-final-exam-phase4-v1", {"complete"}, ANALYSIS_REQUIRED)
    verify({str(GRAPH): GRAPH_SHA, str(QUARANTINE_MANIFEST): source_report["inputs"][str(QUARANTINE_MANIFEST)]})
    graph = load(GRAPH)
    require(graph["graph_version"] == GRAPH_VERSION, "retrieval graph version differs")
    nodes = unique(graph["nodes"], "id")
    require("dataset:Q3979425" not in nodes, "removed TCGA dataset is present")
    quarantine = {r["paper_id"] for r in load(QUARANTINE_MANIFEST)["eligibility"] if not r["eligible"]}
    texts = checked_corpus(source, graph, quarantine)
    config = read_config(CONFIG)
    require(config["version"] == METHOD and config["candidate"] and
            all(config["embeddings"][k] == v for k, v in LOCAL_MODEL.items()), "candidate RAG config differs")
    research = build_research_communities(graph, config, analysis)
    collaboration = _collect_n1_n2_communities(graph, config, analysis)
    reports = structural_reports(research, collaboration, config, nodes)
    descriptions, stats = build_entity_descriptions(graph, config, llm=None, texts_path=source / "texts.jsonl",
                                                    org_wiki_path=ORG_WIKI, link_leads_path=None)
    population = {n["id"] for n in graph["nodes"] if n["label"] in {"Method", "Task", "Dataset", "Organization"}}
    require(unique(descriptions, "id").keys() == population
            and all(nodes[d["id"]]["label"] == d["label"]
                    and all(nodes[p]["label"] == "Paper" for p in d.get("sample_paper_ids", []))
                    for d in descriptions), "candidate entity descriptor population differs")
    chunks = extract_annotated_chunks(graph, texts_path=source / "texts.jsonl",
                                     max_chunks=config["embeddings"]["max_chunk_sentences"])
    unique(chunks, "id")
    annotate_chunks(chunks, texts, graph)
    entries = list(vector_records(reports, descriptions, chunks))
    inputs = {str(p): sha256_file(p) for p in (CONFIG, ORG_WIKI, source / "manifest.json", analysis / "manifest.json")}
    output.mkdir(parents=True, exist_ok=False, mode=0o700)
    write_json(output / "research-communities.json", research)
    write_json(output / "community-reports.json", {"reports": reports})
    write_json(output / "entity-descriptions.json", {"descriptions": descriptions, "stats": stats})
    write_json(output / "chunks.json", {"chunks": chunks})
    report_stats = {"generation": "deterministic_template", "reports": len(reports),
                    "by_network": dict(Counter(r["network"] for r in reports))}
    write_json(output / "report-stats.json", report_stats)
    del graph, nodes, texts
    vectors = None
    blocker = "Verified local MiniLM snapshot was not supplied."
    if snapshot is not None:
        try:
            vectors = build_vectors(output / "vectors.sqlite", entries, config["embeddings"], snapshot)
            blocker = None
        except (OSError, ImportError) as exc:
            blocker = f"Offline model or runtime dependency unavailable ({type(exc).__name__})."
            require(not (output / "vectors.sqlite").exists(), "unverified vector output requires a fresh build")
    summary = {"graph_version": GRAPH_VERSION, "graph_sha256": GRAPH_SHA, "index_version": METHOD,
               "chunks_count": len(chunks), "entity_description_stats": stats,
               "report_stats": report_stats, "research_communities": len(research["communities"]),
               "sqlite_vector_counts": vectors["counts"] if vectors else {}, "vector_blocker": blocker}
    write_json(output / "index-summary.json", summary)
    verify(inputs)
    require(analysis_report["status"] == "complete", "candidate analysis is incomplete")
    write_json(output / "manifest.json", {**BINDING, "format": METHOD,
        "status": "complete" if vectors else "nonvector", "inputs": inputs, "summary": summary,
        "embedding_model": LOCAL_MODEL, "vectors": vectors, "content_reuse": "none",
        "execution": execution_receipt(__spec__.name, configs=(CONFIG,)),
        "output_sha256": {p.name: sha256_file(p) for p in sorted(output.iterdir())},
    })
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "analysis", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--model-snapshot", type=Path)
    args = parser.parse_args()
    print(build(args.source, args.analysis, args.output, args.model_snapshot))
