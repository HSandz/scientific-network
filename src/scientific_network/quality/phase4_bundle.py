"""Local staging bundle and strict runtime selection for the D054 candidate."""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import closing
import gzip
import json
from pathlib import Path
import sqlite3

from scientific_network.quality.phase4_binding import (
    BASE_GRAPH, BASE_SHA, BASE_VERSION, BINDING, GRAPH, GRAPH_SHA, GRAPH_VERSION,
    check_binding, package, verified_path,
)
from scientific_network.quality.provenance import sha256_file

FORMAT = "phase4-candidate-bundle-v1"
BOLT_URI = "bolt://127.0.0.1:17690"
API_PORT = 18080
RAG_FORMAT = "rag-phase4-candidate-v1"
ANALYSIS_FORMAT = "analysis-final-exam-phase4-v1"
RAG_CONFIG = Path("configs/rag-phase4-candidate-v1.yaml")
SOURCE_FILES = {"texts.jsonl", "accepted-works.jsonl", "affiliations.json.gz", "ledger.sqlite",
                "text-provenance.jsonl", "source-quarantine.jsonl"}
ANALYSIS_FILES = {"analysis-config.json", "run-metadata.json", "smallworld/smallworld.json",
                  "smallworld/evolution.json", "smallworld/degree-tail.json", "smallworld/summary.csv",
                  "ranking/personalized-pagerank.json", "communities/membership-N1.csv.gz",
                  "communities/membership-N2.csv.gz", "trends/display-aliases.json"}
RAG_FILES = {"index-summary.json", "chunks.json", "entity-descriptions.json",
             "research-communities.json", "community-reports.json", "report-stats.json"}
EXPLORER_FILES = {"base-summary.json", "enriched-summary.json", "analysis.json", "network-views.json", "cooccurrence.json"}
INDEX_LABELS = {"abstract_chunk": "RagChunk", "community_report": "RagReport",
                "entity_description": "RagEntityDesc"}


def read(path):
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def key_binding(value, version, sha, *, hash_key="graph_sha256"):
    require(value.get("graph_version") == version and value.get(hash_key) == sha,
            f"expected {version}/{sha}, observed {value.get('graph_version')}/{value.get(hash_key)}")


def read_bundle(path, repo):
    """Verify package members before any database or model access."""
    path, repo = path.resolve(), repo.resolve()
    bundle = read(path)
    check_binding(bundle, "candidate bundle")
    require(bundle["format"] == FORMAT and bundle["status"] == "candidate-staging"
            and bundle["neo4j_uri"] == BOLT_URI and bundle["api_port"] == API_PORT
            and bundle["evaluation"] == "unavailable" and bundle["llm"] == "disabled",
            "candidate runtime declaration differs")
    expect_paths = {"base_graph": BASE_GRAPH, "graph": GRAPH, "rag_config": RAG_CONFIG, "lock": Path("uv.lock")}
    files = {}
    require(set(bundle["files"]) == set(expect_paths), "candidate runtime file inventory differs")
    for role, row in bundle["files"].items():
        require(Path(row["path"]) == expect_paths[role], f"unexpected path for {role}")
        files[role] = verified_path(repo, row["path"], row["sha256"])
    require(bundle["files"]["base_graph"]["sha256"] == BASE_SHA and bundle["files"]["graph"]["sha256"] == GRAPH_SHA,
            "graph file pins do not match the candidate")
    for name, digest in bundle["code_sha256"].items():
        verified_path(repo, name, digest)

    packages = {}
    required = {"source": ("phase4-sources-v1", {"candidate-local-restricted"}, SOURCE_FILES),
                "analysis": (ANALYSIS_FORMAT, {"complete"}, ANALYSIS_FILES),
                "rag": (RAG_FORMAT, {"complete", "nonvector"}, RAG_FILES),
                "explorer": ("phase4-explorer-v1", {"complete"}, EXPLORER_FILES)}
    require(set(bundle["packages"]) == set(required), "candidate package inventory differs")
    for role, record in bundle["packages"].items():
        manifest_path = verified_path(repo, record["manifest"], record["sha256"])
        require(manifest_path.name == "manifest.json", f"invalid {role} manifest path")
        directory = manifest_path.parent
        packages[role] = package(directory, *required[role])
        files[role] = directory

    rag = packages["rag"]
    for role in ("source", "analysis"):
        record = bundle["packages"][role]
        require(rag["inputs"].get(record["manifest"]) == record["sha256"],
                f"retrieval index references a different {role} package")
    require(rag["inputs"].get(str(RAG_CONFIG)) == bundle["files"]["rag_config"]["sha256"],
            "retrieval configuration differs from the built index")
    key_binding(read(files["analysis"] / "run-metadata.json"), GRAPH_VERSION, GRAPH_SHA)
    require(read(files["analysis"] / "smallworld/smallworld.json")["graph_version"] == GRAPH_VERSION,
            "candidate S1 version mismatch")
    key_binding(read(files["explorer"] / "base-summary.json"), BASE_VERSION, BASE_SHA)
    key_binding(read(files["explorer"] / "enriched-summary.json"), GRAPH_VERSION, GRAPH_SHA)
    key_binding(read(files["explorer"] / "analysis.json"), BASE_VERSION, BASE_SHA, hash_key="input_sha256")
    key_binding(read(files["explorer"] / "network-views.json"), BASE_VERSION, BASE_SHA)
    require(bundle["nodes_by_label"] == packages["explorer"]["nodes_by_label"]
            and bundle["edges_by_relation"] == packages["explorer"]["edges_by_relation"]
            and sum(bundle["nodes_by_label"].values()) == 50356
            and sum(bundle["edges_by_relation"].values()) == 243343, "candidate graph counts differ")
    ledger = files["source"] / "ledger.sqlite"
    with closing(sqlite3.connect(f"{ledger.as_uri()}?mode=ro&immutable=1", uri=True)) as db:
        key_binding(dict(db.execute("SELECT key,value FROM metadata")), GRAPH_VERSION, GRAPH_SHA)
        require(db.execute("SELECT count(*) FROM evidence").fetchone()[0] == 160576
                and db.execute("SELECT count(*) FROM affiliations").fetchone()[0] == 56280, "candidate ledger counts differ")
    with gzip.open(files["source"] / "affiliations.json.gz", "rt", encoding="utf-8") as stream:
        aff = json.load(stream)
    require(aff["source_graph_version"] == GRAPH_VERSION and aff["source_sha256"] == GRAPH_SHA
            and aff["observations"] == 56280 and aff["authorships"], "candidate affiliation index version or counts differ")

    vectors = rag["vectors"]
    has_vectors = rag["status"] == "complete"
    require(has_vectors == bool(vectors) == ("vectors.sqlite" in rag["output_sha256"]),
            "missing or stray candidate vector artifact")
    index_summary = read(files["rag"] / "index-summary.json")
    key_binding(index_summary, GRAPH_VERSION, GRAPH_SHA)
    require(index_summary["index_version"] == RAG_FORMAT
            and bundle["vector_status"] == ("available" if has_vectors else "blocked")
            and bundle["index_version"] == RAG_FORMAT, "candidate index version or state differs")
    if has_vectors:
        db_path = files["rag"] / "vectors.sqlite"
        with closing(sqlite3.connect(f"{db_path.as_uri()}?mode=ro&immutable=1", uri=True)) as db:
            counts = Counter()
            for kind, dim, size, meta in db.execute("SELECT kind, dim, length(embedding), metadata_json FROM vectors"):
                metadata = json.loads(meta)
                require(dim == rag["embedding_model"]["dimension"] and size == 4 * dim
                        and metadata.get("graph_version") == GRAPH_VERSION
                        and metadata.get("index_version") == RAG_FORMAT, "stale or malformed candidate vector")
                counts[kind] += 1
            require(counts == vectors["counts"] == index_summary["sqlite_vector_counts"], "candidate vector counts differ")
    bundle["paths"] = files
    bundle["embedding_model"] = rag["embedding_model"]
    bundle["model_files_sha256"] = vectors["model_files_sha256"] if has_vectors else {}
    bundle["index_nodes"] = {INDEX_LABELS[k]: n for k, n in vectors["counts"].items()} if has_vectors else {}
    return bundle


def build_explorer(output, source):
    from scientific_network.collect.storage import write_json
    from scientific_network.enrich.cooccurrence import CooccurrenceIndex, distribution
    from scientific_network.quality.phase4_analysis import validate_phase3
    from scientific_network.reporting.network_views import network_payload

    require(not output.exists() and not output.is_symlink(), "Explorer output already exists")
    _, phase3_manifest, analysis_path, derived_path = validate_phase3()
    base_summary = read(BASE_GRAPH.parent / "summary.json")
    enriched_summary = read(GRAPH.parent / "summary.json")
    graph = read(BASE_GRAPH)
    topic_papers = len({e["source_id"] for e in graph["edges"] if e["relation"] == "HAS_TOPIC"})
    analysis = read(analysis_path)
    analysis["explorer_derived"] = read(derived_path)
    views = network_payload(graph, analysis, BASE_SHA)
    del graph
    src = package(source, "phase4-sources-v1", {"candidate-local-restricted"}, SOURCE_FILES)
    coverage = read(Path("reports/data-quality-phase3-v1/quality-summary.json"))["corpus"]["corrected"]["counts"]
    base_summary["coverage"] = {
        "author_positions": coverage["official_author_positions"],
        "eligible_papers": src["counts"]["papers"],
        "papers_with_abstract": src["counts"]["papers_with_approved_abstract"],
        "accepted_authorships_with_institution": coverage["positions_with_affiliation_triples"],
        "accepted_authorships": coverage["resolved_authorship_positions"],
        "all_official_authorships": coverage["official_author_positions"],
        "papers_topic_labeled": topic_papers,
        "papers_topic_abstained": src["counts"]["papers"] - topic_papers,
    }
    graph = read(GRAPH)
    nodes = dict(Counter(n["label"] for n in graph["nodes"]))
    edges = dict(Counter(e["relation"] for e in graph["edges"]))
    output.mkdir(parents=True, mode=0o700)
    write_json(output / "base-summary.json", base_summary)
    write_json(output / "enriched-summary.json", enriched_summary)
    write_json(output / "analysis.json", analysis)
    write_json(output / "network-views.json", views)
    write_json(output / "cooccurrence.json", {**distribution(CooccurrenceIndex.from_graph(graph)),
                                              "graph_version": GRAPH_VERSION, "graph_sha256": GRAPH_SHA})
    write_json(output / "manifest.json", {**BINDING, "format": "phase4-explorer-v1", "status": "complete",
        "nodes_by_label": nodes, "edges_by_relation": edges,
        "inputs": {str(p): sha256_file(p) for p in (phase3_manifest, analysis_path, derived_path, source / "manifest.json",
                                                   BASE_GRAPH.parent / "summary.json", GRAPH.parent / "summary.json")},
        "output_sha256": {p.name: sha256_file(p) for p in sorted(output.iterdir())},
    })


def make_bundle(output, repo, directories):
    from scientific_network.collect.storage import write_json

    explorer = read(directories["explorer"] / "manifest.json")
    rag = read(directories["rag"] / "manifest.json")
    code = sorted(Path("src/scientific_network").rglob("*.py"))
    backend = Path("apps/research-explorer/backend")
    code += sorted(p for p in backend.rglob("*.py") if "tests" not in p.parts)
    code += sorted(Path("ops/staging").glob("*"))
    frontend = Path("apps/research-explorer/frontend")
    code += sorted(p for p in (frontend / "src").rglob("*") if p.is_file())
    code += [frontend / p for p in ("package.json", "package-lock.json", "vite.config.ts", "tsconfig.json")]
    code += [Path("pyproject.toml"), Path("configs/analysis-final-exam-v3.yaml")]
    files = {"base_graph": BASE_GRAPH, "graph": GRAPH, "rag_config": RAG_CONFIG, "lock": Path("uv.lock")}
    bundle = {**BINDING, "format": FORMAT, "status": "candidate-staging", "neo4j_uri": BOLT_URI, "api_port": API_PORT,
              "evaluation": "unavailable", "llm": "disabled", "index_version": RAG_FORMAT,
              "vector_status": "available" if rag["status"] == "complete" else "blocked",
              "nodes_by_label": explorer["nodes_by_label"], "edges_by_relation": explorer["edges_by_relation"],
              "files": {k: {"path": str(p), "sha256": sha256_file(p)} for k, p in files.items()},
              "code_sha256": {str(p): sha256_file(p) for p in code if p.is_file()},
              "packages": {k: {"manifest": str(p / "manifest.json"), "sha256": sha256_file(p / "manifest.json")}
                           for k, p in directories.items()}}
    write_json(output, bundle)
    read_bundle(output, repo)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("explorer", "bundle", "verify"))
    parser.add_argument("--output", type=Path, required=True)
    for name in ("source", "analysis", "rag", "explorer"):
        parser.add_argument("--" + name, type=Path)
    args = parser.parse_args()
    if args.stage == "explorer":
        build_explorer(args.output, args.source)
    elif args.stage == "bundle":
        make_bundle(args.output, Path.cwd(), {k: getattr(args, k) for k in ("source", "analysis", "rag", "explorer")})
    else:
        read_bundle(args.output, Path.cwd())
