"""Provision and verify only the dedicated Phase 4 local candidate database."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import secrets
import socket
import stat
import subprocess
import time

import neo4j
from neo4j.exceptions import ServiceUnavailable
import numpy as np

from scientific_network.collect.storage import write_json
from scientific_network.contracts import GraphArtifact
from scientific_network.enrich.graph5 import ENRICH_LABELS, split_layers
from scientific_network.enrich.load5 import import_enrichment
from scientific_network.graph.load import PROJECT as GRAPH_PROJECT, flat, import_graph
from scientific_network.quality.phase4_bundle import API_PORT, BOLT_URI, read, read_bundle, require
from scientific_network.quality.provenance import sha256_file
from scientific_network.rag.index import VECTOR_LABELS, import_vector_indexes
from scientific_network.rag.sqlite_vectors import SQLiteVectorStore

PROJECT = "sn-phase4-20261210-002"
CONTAINER = f"{PROJECT}-db"
VOLUMES = {"/data": f"{PROJECT}_candidate-data", "/logs": f"{PROJECT}_candidate-logs"}
HTTP_PORT = 17474
BOLT_PORT = 17690
FRONTEND_PORT = 15173
IMAGE = "neo4j:5.26.12-community"
COMPOSE = Path("ops/staging/phase4-compose.yaml").resolve()
DOCKER = ("docker", "--host", "unix:///var/run/docker.sock")
ORIGINAL_BUNDLE = Path("data/processed/phase4-candidate-bundle-v2/manifest.json")
STAGING_MODULE = "src/scientific_network/quality/phase4_staging.py"


def docker(*args):
    # The explicit socket and narrow environment bypass inherited Docker contexts and Compose overrides.
    result = subprocess.run((*DOCKER, *args), env={"PATH": os.environ["PATH"]},
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if result.returncode:
        raise RuntimeError(f"Local Docker {args[0]} failed with exit {result.returncode}")
    return result.stdout.strip()


def compose(run, *args):
    return docker("compose", "-p", PROJECT, "-f", str(COMPOSE), "--project-directory", str(run),
                  "--env-file", str(run / "staging.env"), *args)


def check_ports(ports):
    for port in ports:
        with socket.socket() as endpoint:
            endpoint.bind(("127.0.0.1", port))


def identity():
    # Use format selectors. Full inspect includes NEO4J_AUTH and is unnecessary.
    spec = json.loads(docker("container", "inspect", "--format",
                             '{"id":{{json .Id}},"image":{{json .Image}},"state":{{json .State.Status}},'
                             '"labels":{{json .Config.Labels}},"mounts":{{json .Mounts}},'
                             '"ports":{{json .HostConfig.PortBindings}},"networks":{{json .NetworkSettings.Networks}}}',
                             CONTAINER))
    labels = spec["labels"]
    require(labels.get("com.docker.compose.project") == PROJECT
            and labels.get("com.docker.compose.service") == "neo4j", "container identity differs")
    require(spec["image"] == docker("image", "inspect", "--format", "{{.Id}}", IMAGE), "staging image differs")
    require(spec["ports"] == {"7474/tcp": [{"HostIp": "127.0.0.1", "HostPort": str(HTTP_PORT)}],
                              "7687/tcp": [{"HostIp": "127.0.0.1", "HostPort": str(BOLT_PORT)}]},
            "staging port bindings differ")
    require(set(spec["networks"]) == {f"{PROJECT}_default"}, "staging network differs")
    require({m["Destination"]: m.get("Name") for m in spec["mounts"]} == VOLUMES
            and all(m["Type"] == "volume" and m["Driver"] == "local" and m["RW"] for m in spec["mounts"]),
            "staging mounts differ")
    for name in VOLUMES.values():
        vol = json.loads(docker("volume", "inspect", "--format", "{{json .Labels}}", name))
        require(vol.get("com.docker.compose.project") == PROJECT, "volume ownership differs")
    return {"container": CONTAINER, "container_id": spec["id"], "image": spec["image"],
            "project": PROJECT, "volumes": VOLUMES, "network": f"{PROJECT}_default",
            "ports": {"http": HTTP_PORT, "bolt": BOLT_PORT, "api": API_PORT, "frontend": FRONTEND_PORT},
            "state": spec["state"]}


def create(run):
    require(not docker("container", "ls", "-aq", "--filter", f"label=com.docker.compose.project={PROJECT}")
            and CONTAINER not in docker("container", "ls", "-a", "--format", "{{.Names}}").splitlines()
            and not set(VOLUMES.values()) & set(docker("volume", "ls", "-q").splitlines())
            and f"{PROJECT}_default" not in docker("network", "ls", "--format", "{{.Name}}").splitlines(),
            "staging container, project, network or volume already exists")
    docker("image", "inspect", "--format", "{{.Id}}", IMAGE)
    check_ports((HTTP_PORT, BOLT_PORT, API_PORT, FRONTEND_PORT))
    available = next(int(line.split()[1]) for line in Path("/proc/meminfo").read_text().splitlines()
                     if line.startswith("MemAvailable:"))
    require(available >= 2600000, "available memory below the staging budget")
    env_path = run / "staging.env"
    fd = os.open(env_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as stream:
        stream.write(f"PHASE4_NEO4J_PASSWORD={secrets.token_hex(24)}\n")
    compose(run, "up", "-d", "--pull", "never", "--no-build")
    started = identity()
    require(started["state"] == "running", "staging container failed to start")
    write_json(run / "staging-identity.json", started)
    return started


def password(run):
    path = run / "staging.env"
    require(path.is_file() and not path.is_symlink() and not (stat.S_IMODE(path.stat().st_mode) & 0o077),
            "staging credential permissions differ")
    name, sep, value = path.read_text().strip().partition("=")
    require(name == "PHASE4_NEO4J_PASSWORD" and sep and len(value) == 48
            and all(c in "0123456789abcdef" for c in value), "invalid local staging credential file")
    return value


def checked_identity(run):
    observed = identity()
    expected = read(run / "staging-identity.json")
    require(all(observed[k] == v for k, v in expected.items() if k != "state"), "staging identity changed")
    return observed


def clean(properties):
    return {k: v for k, v in flat(properties).items() if v is not None}


def check_application(session, graph):
    base, layer = split_layers(graph)
    enriched = {n["id"] for n in layer["nodes"]}
    expected_nodes = {r["id"]: r for r in graph["nodes"]}
    for row in session.run("MATCH (n) RETURN labels(n) AS labels, properties(n) AS props"):
        props = row["props"]
        node = expected_nodes.pop(props["id"])
        expected = clean({**node["properties"], "id": node["id"], "name": node["name"], "project": GRAPH_PROJECT,
                          "graph_version": graph["graph_version"] if node["id"] in enriched else base["graph_version"],
                          **graph["node_enrichments"].get(node["id"], {})})
        require(row["labels"] == [node["label"]] and props == expected, f"node properties differ: {node['id']}")
    require(not expected_nodes, "Neo4j is missing candidate node IDs")
    expected_edges = {e["edge_id"]: e for e in graph["edges"]}
    for row in session.run("MATCH (s)-[r]->(t) RETURN s.id AS source, t.id AS target, type(r) AS relation, properties(r) AS props"):
        props = row["props"]
        edge = expected_edges.pop(props["edge_id"])
        expected = clean({**edge["properties"], "edge_id": edge["edge_id"], "project": GRAPH_PROJECT,
                          **{k: edge[k] for k in ("graph_version", "method_version", "evidence_kind",
                                                  "evidence_ids", "validation_status")}})
        require((row["source"], row["target"], row["relation"]) ==
                (edge["source_id"], edge["target_id"], edge["relation"]) and props == expected,
                f"relationship properties differ: {edge['edge_id']}")
    require(not expected_edges, "Neo4j is missing candidate relationship IDs")


def index_records(bundle):
    store = SQLiteVectorStore(bundle["paths"]["rag"] / "vectors.sqlite")
    records = []
    for kind, (label, _) in VECTOR_LABELS.items():
        items, vectors = store.load_kind(kind)
        require(len(items) == bundle["index_nodes"][label] and np.isfinite(vectors).all()
                and np.allclose(np.linalg.norm(vectors, axis=1), 1, atol=1e-6), "staging vector input differs")
        for item, vector in zip(items, vectors, strict=True):
            require(item["metadata"]["graph_version"] == bundle["graph_version"]
                    and item["metadata"]["index_version"] == bundle["index_version"], "stale vector input")
            records.append({**item, "embedding": vector})
    return records


def check_indexes(session, records, binding):
    existing = {r["name"]: r.data() for r in session.run("SHOW INDEXES YIELD * RETURN *")}
    for kind, (label, index) in VECTOR_LABELS.items():
        expected = {r["id"]: r for r in records if r["kind"] == kind}
        metadata = existing.get(index)
        require(metadata and metadata["type"] == "VECTOR" and metadata["labelsOrTypes"] == [label]
                and metadata["properties"] == ["embedding"], f"missing or mismatched vector index {index}")
        rows = session.run(f"MATCH (n:{label}) RETURN n.id AS id, n.graph_version AS graph_version, "
                           "n.index_version AS index_version, n.embedding AS embedding, n.metadata_json AS metadata, n.text AS text")
        for row in rows:
            item = expected.pop(row["id"])
            require(all(row[k] == v for k, v in binding.items()) and json.loads(row["metadata"]) == item["metadata"]
                    and row["text"] == item["text"][:1500]
                    and np.array_equal(np.asarray(row["embedding"], dtype=np.float32), item["embedding"]),
                    f"staged vector differs: {row['id']}")
        require(not expected, f"staging is missing vector IDs for {kind}")


def import_candidate(run, bundle_path):
    bundle = read_bundle(bundle_path, Path.cwd())
    require(bundle["neo4j_uri"] == BOLT_URI, "staging target URI differs")
    require(not (run / "database-receipt.json").exists(), "staging import receipt already exists")
    observed = checked_identity(run)
    require(observed["state"] == "running", "staging container is not running")
    with neo4j.GraphDatabase.driver(BOLT_URI, auth=("neo4j", password(run)), connection_timeout=5) as driver:
        for attempt in range(45):
            try:
                driver.verify_connectivity()
                break
            except ServiceUnavailable:
                if attempt == 44:
                    raise
                time.sleep(2)
        with driver.session(database="neo4j", fetch_size=1000) as session:
            require(session.run("MATCH (n) RETURN count(n) AS n").single()["n"] == 0
                    and session.run("MATCH ()-[r]->() RETURN count(r) AS n").single()["n"] == 0,
                    "staging database must be empty before import")
            require(checked_identity(run) == observed, "staging identity changed before write")
            graph = read(bundle["paths"]["graph"])
            base, _ = split_layers(graph)
            for label in ("Researcher", "Organization", "Paper", "Topic", "Venue", *ENRICH_LABELS):
                session.run(f"CREATE CONSTRAINT {label.lower()}_id IF NOT EXISTS FOR (n:{label}) REQUIRE n.id IS UNIQUE").consume()
            core = import_graph(session, GraphArtifact.model_validate(base), batch_size=1500)
            enriched = import_enrichment(session, graph, batch_size=1500)
            check_application(session, graph)
            examples = smoke_examples(graph, bundle["paths"]["source"])
            del graph, base
            index_counts = {}
            if bundle["vector_status"] == "available":
                records = index_records(bundle)
                binding = {k: bundle[k] for k in ("graph_version", "index_version")}
                index_counts = import_vector_indexes(session, records, dim=bundle["embedding_model"]["dimension"],
                                                      batch_size=250, binding=binding)
                require(index_counts == bundle["index_nodes"], "staging vector label counts differ")
                check_indexes(session, records, binding)
            expected_constraints = {f"{label.lower()}_id" for label in bundle["nodes_by_label"] | index_counts}
            constraints = {r["name"] for r in session.run("SHOW CONSTRAINTS YIELD * RETURN *")
                           if r["type"] == "UNIQUENESS" and r["properties"] == ["id"]}
            require(constraints == expected_constraints, "staging uniqueness constraints differ")
            for _ in range(60):
                states = {r["name"]: r["state"] for r in session.run("SHOW INDEXES YIELD * RETURN *")}
                if states and set(states.values()) == {"ONLINE"}:
                    break
                time.sleep(1)
            else:
                raise RuntimeError("Staging indexes are not online")
    write_json(run / "database-receipt.json", {"identity": observed, "bundle_sha256": sha256_file(bundle_path),
        "graph_version": bundle["graph_version"], "graph_sha256": bundle["graph_sha256"],
        "neo4j_application_nodes": sum(bundle["nodes_by_label"].values()),
        "neo4j_application_relationships": sum(bundle["edges_by_relation"].values()),
        "neo4j_index_nodes": index_counts, "neo4j_index_relationships": 0, "index_states": states,
        "node_and_relationship_roundtrip": "exact", "verified_empty_before_import": True,
        "base_loader": core, "enrichment_loader": enriched, "smoke_examples": examples})


def smoke_examples(graph, source):
    from scientific_network.quality.phase1 import json_lines

    nodes = {r["id"]: r for r in graph["nodes"]}
    quarantined = {row["paper_id"] for _, row in json_lines(source / "source-quarantine.jsonl")}
    require(len(quarantined) == 19 and "dataset:Q3979425" not in nodes, "unexpected quarantined graph population")
    for edge in graph["edges"]:
        endpoints = {edge["source_id"], edge["target_id"]}
        if endpoints & quarantined:
            require(edge["relation"] in {"PUBLISHED_IN", "HAS_TOPIC", "USES_METHOD", "ADDRESSES_TASK", "USES_DATASET"},
                    f"ineligible graph edge: {edge['edge_id']}")
    require(all("openalex_id" not in nodes[pid]["properties"] for pid in quarantined), "ineligible graph work ID")
    author = next(e for e in graph["edges"] if e["relation"] == "AUTHORED" and e["properties"].get("recovery"))
    citation = next(e for e in graph["edges"] if e["relation"] == "CITES")
    amii = nodes["organization:I4405260365"]
    require(amii["properties"]["sector"] == "nonprofit", "Amii sector differs")
    org_papers = sorted({r["paper_id"] for r in graph["affiliation_observations"] if r["organization_id"] == amii["id"]})
    return {"author": {k: author[k] for k in ("source_id", "target_id", "edge_id", "evidence_ids")},
            "citation": {k: citation[k] for k in ("source_id", "target_id", "edge_id", "evidence_ids")},
            "amii_id": amii["id"], "amii_paper_ids": org_papers, "quarantined_papers": sorted(quarantined)}


def check_import_bundle(bundle_path, imported_sha):
    if sha256_file(bundle_path) == imported_sha:
        return
    # The retained database can use a manifest that repins only the shutdown implementation.
    require(sha256_file(ORIGINAL_BUNDLE) == imported_sha, "staging import receipt references another bundle")
    original, review = read(ORIGINAL_BUNDLE), read(bundle_path)
    require(STAGING_MODULE in original["code_sha256"], "original staging module pin missing")
    original["code_sha256"][STAGING_MODULE] = sha256_file(Path(STAGING_MODULE))
    require(review == original, "review bundle differs beyond the staging module pin")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("create", "import", "start", "stop", "api"))
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, required=True)
    args = parser.parse_args()
    run, bundle_path = args.run.resolve(), args.bundle.resolve()
    require(run.is_dir() and (Path.cwd() / "reports/runs").resolve() in run.parents, "use an isolated ignored run directory")
    if args.action == "create":
        read_bundle(bundle_path, Path.cwd())
        create(run)
    elif args.action == "import":
        import_candidate(run, bundle_path)
    elif args.action in {"start", "stop"}:
        observed = checked_identity(run)
        if args.action == "start":
            read_bundle(bundle_path, Path.cwd())
            compose(run, "start")
        else:
            docker("container", "stop", "--timeout", "60", observed["container_id"])
        print(checked_identity(run)["state"])
    else:
        checked_identity(run)
        receipt = read(run / "database-receipt.json")
        check_import_bundle(bundle_path, receipt["bundle_sha256"])
        os.environ["EXPLORER_CANDIDATE_BUNDLE"] = str(bundle_path)
        os.environ["EXPLORER_CANDIDATE_PASSWORD"] = password(run)
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        import uvicorn

        uvicorn.run("backend.main:app", app_dir="apps/research-explorer", host="127.0.0.1",
                    port=API_PORT, workers=1, proxy_headers=False)


if __name__ == "__main__":
    main()
