"""Idempotent Neo4j import of the v5-enriched graph into the isolated ``neo4j-enriched`` service (port 7690 only).

The v4 layer goes through the frozen v4 importer (its count reconciliation stays in force); the enrichment
layer is added with labeled lookups and 5,000-row transactions, then per-label and per-relation counts
are reconciled against the canonical file. v4 nodes only gain properties from ``node_enrichments``.
"""

import json
import os
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv
from neo4j import GraphDatabase
from neo4j.exceptions import DriverError, Neo4jError

from scientific_network.collect.storage import digest, write_json
from scientific_network.contracts import GraphArtifact
from scientific_network.enrich.graph5 import ENRICH_LABELS, RELATION_SPEC, enriched_counts, split_layers, validate_enriched
from scientific_network.enrich.public_graph import PublicGraphArtifact, read_public_graph
from scientific_network.graph.load import BATCH_SIZE, _count, _run_batches, flat, import_graph

ENRICHED_BOLT_PORT = 7690
PROJECT = "scientific-network"


def check_enriched_target(uri: str) -> None:
    try:
        port = urlsplit(uri).port
    except ValueError:
        port = None
    if port != ENRICHED_BOLT_PORT:
        raise ValueError(f"the v5-enriched graph may only be imported into the isolated neo4j-enriched service "
                         f"(bolt port {ENRICHED_BOLT_PORT}); set NEO4J_URI=bolt://localhost:{ENRICHED_BOLT_PORT}")


ENRICHMENT_RELATIONS = tuple(RELATION_SPEC)  # none of these is a v4 predicate
ENRICHMENT_NODE_LABELS = (*ENRICH_LABELS, "Organization")
DELETE_BATCH = 5000


def _stale_node_condition(label: str) -> str:
    """Enrichment nodes of one label with another graph version. v4 Organizations are never matched: only parent-only nodes are enrichment."""
    base = "coalesce(n.graph_version, '') <> $version"
    return f"{base} AND n.source = 'wikidata_parent'" if label == "Organization" else base


def _delete_batch(tx, statement: str, params: dict) -> int:
    return tx.run(statement, **params).single()["n"]


def find_stale_enrichment(session, version: str) -> dict:
    """Counts of enrichment nodes and edges whose ``graph_version`` is not ``version`` (a previous enriched layer left in the database)."""
    nodes = {label: session.execute_read(_count, f"MATCH (n:{label}) WHERE {_stale_node_condition(label)} RETURN count(n) AS n", {"version": version})
             for label in ENRICHMENT_NODE_LABELS}
    edges = {rel: session.execute_read(_count, f"MATCH ()-[r:{rel}]->() WHERE coalesce(r.graph_version, '') <> $version RETURN count(r) AS n", {"version": version})
             for rel in ENRICHMENT_RELATIONS}
    return {"nodes": {k: v for k, v in nodes.items() if v}, "edges": {k: v for k, v in edges.items() if v}}


def remove_stale_enrichment(session, version: str, *, batch_size: int = DELETE_BATCH) -> dict:
    """Delete only the stale enrichment layer, in batches: edges of the enrichment predicates first, then enrichment nodes. Never a v4 item."""
    removed_edges, removed_nodes = {}, {}
    for rel in ENRICHMENT_RELATIONS:
        statement = (f"MATCH ()-[r:{rel}]->() WHERE coalesce(r.graph_version, '') <> $version "
                     "WITH r LIMIT $limit DELETE r RETURN count(*) AS n")
        total = 0
        while (done := session.execute_write(_delete_batch, statement, {"version": version, "limit": batch_size})):
            total += done
        if total:
            removed_edges[rel] = total
    for label in ENRICHMENT_NODE_LABELS:
        statement = (f"MATCH (n:{label}) WHERE {_stale_node_condition(label)} WITH n LIMIT $limit DETACH DELETE n RETURN count(*) AS n")
        total = 0
        while (done := session.execute_write(_delete_batch, statement, {"version": version, "limit": batch_size})):
            total += done
        if total:
            removed_nodes[label] = total
    return {"nodes": removed_nodes, "edges": removed_edges}


def edge_groups(graph: dict) -> dict[tuple[str, str, str], list[dict]]:
    """Enrichment edges grouped by (relation, source label, target label) so each lookup uses a label index."""
    label = {n["id"]: n["label"] for n in graph["nodes"]}
    groups: dict[tuple[str, str, str], list[dict]] = {}
    for edge in graph["edges"]:
        if edge["relation"] in RELATION_SPEC:
            groups.setdefault((edge["relation"], label[edge["source_id"]], label[edge["target_id"]]), []).append(edge)
    return groups


def edge_statement(relation: str, source: str, target: str) -> str:
    return ("UNWIND $rows AS row "
            f"MATCH (a:{source} {{id: row.left}}) MATCH (b:{target} {{id: row.right}}) "
            f"MERGE (a)-[r:{relation} {{edge_id: row.edge_id}}]->(b) SET r += row.props")


def import_enrichment(session, graph: dict, *, batch_size: int = BATCH_SIZE) -> dict:
    version = graph["graph_version"]
    _, enrich = split_layers(graph)
    transactions = 0
    for label in (*ENRICH_LABELS, "Organization"):
        rows = [{"id": n["id"], "props": flat({**(n.get("properties") or {}), "name": n["name"], "project": PROJECT, "graph_version": version})}
                for n in enrich["nodes"] if n["label"] == label]
        if rows:
            transactions += _run_batches(session, f"UNWIND $rows AS row MERGE (n:{label} {{id: row.id}}) SET n += row.props", rows, batch_size)
    rows = [{"id": node_id, "props": flat(props)}
            for node_id, props in graph.get("node_enrichments", {}).items()]
    if rows:
        transactions += _run_batches(session, "UNWIND $rows AS row MATCH (n:Organization {id: row.id}) SET n += row.props", rows, batch_size)
    for (relation, source, target), edges in sorted(edge_groups(graph).items()):
        rows = [{"left": e["source_id"], "right": e["target_id"], "edge_id": e["edge_id"],
                 "props": flat({**e["properties"], "project": PROJECT, "graph_version": version, "method_version": e["method_version"],
                                "evidence_kind": e["evidence_kind"], "evidence_ids": e["evidence_ids"],
                                "validation_status": e["validation_status"]})} for e in edges]
        transactions += _run_batches(session, edge_statement(relation, source, target), rows, batch_size)
    stored_nodes = {label: session.execute_read(_count, f"MATCH (n:{label} {{project: $project, graph_version: $version}}) RETURN count(n) AS n",
                                                {"project": PROJECT, "version": version}) for label in (*ENRICH_LABELS, "Organization")}
    stored_edges = {rel: session.execute_read(_count, f"MATCH ()-[r:{rel}]->() WHERE r.project = $project AND r.graph_version = $version RETURN count(r) AS n",
                                              {"project": PROJECT, "version": version}) for rel in RELATION_SPEC}
    expected_nodes = Counter(n["label"] for n in enrich["nodes"])
    expected_edges = Counter(e["relation"] for e in enrich["edges"])
    mismatches = [f"{k}: stored {v} != canonical {expected_nodes.get(k, 0)}" for k, v in stored_nodes.items() if v != expected_nodes.get(k, 0)]
    mismatches += [f"{k}: stored {v} != canonical {expected_edges.get(k, 0)}" for k, v in stored_edges.items() if v != expected_edges.get(k, 0)]
    if mismatches:
        raise ValueError("Neo4j/canonical enrichment counts disagree (" + "; ".join(mismatches) + ")")
    return {"enrichment_nodes_by_label": stored_nodes, "enrichment_edges_by_relation": {k: v for k, v in stored_edges.items() if v},
            "transactions": transactions}


def build(graph_path: Path, report_path: Path, *, batch_size: int = BATCH_SIZE, replace_enrichment: bool = False,
          public_manifest: Path | None = None) -> dict:
    if report_path.exists() or report_path.resolve() == graph_path.resolve():
        raise ValueError(f"choose a new report path: {report_path} already exists (or is the graph file); load reports are never overwritten")
    public_base_sha256 = None
    if public_manifest is None:
        if graph_path.suffix == ".gz":
            raise ValueError("pass --public-manifest to load a compressed public graph")
        data = graph_path.read_bytes()
        graph = json.loads(data)
        file_sha256 = digest(data)
        del data
        if "public_release" in graph:
            raise ValueError("pass the original compressed graph and --public-manifest to load a public release")
    else:
        graph, file_sha256, public_base_sha256 = read_public_graph(graph_path, public_manifest)
    errors = validate_enriched(graph, public_base_layer_sha256=public_base_sha256)
    if errors:
        raise ValueError("import blocked by enriched-graph errors: " + "; ".join(errors[:5]))
    load_dotenv(override=False)
    password = os.environ.get("NEO4J_PASSWORD")
    if not password:
        raise ValueError("NEO4J_PASSWORD must be configured in environment or ignored .env")
    uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
    check_enriched_target(uri)
    base, _ = split_layers(graph)
    artifact_type = PublicGraphArtifact if public_manifest is not None else GraphArtifact
    artifact = artifact_type.model_validate(base)
    try:
        with GraphDatabase.driver(uri, auth=(os.environ.get("NEO4J_USERNAME", "neo4j"), password), connection_timeout=15) as driver:
            driver.verify_connectivity()
            with driver.session(database=os.environ.get("NEO4J_DATABASE", "neo4j")) as session:
                stale = find_stale_enrichment(session, graph["graph_version"])
                removed = {"nodes": {}, "edges": {}}
                if stale["nodes"] or stale["edges"]:
                    if not replace_enrichment:
                        raise ValueError(f"the database holds an enrichment layer from another graph version (nodes {stale['nodes']}, edges {stale['edges']}); "
                                         "loading would mix versions. Nothing was written. Pass --replace-enrichment to delete only that layer first")
                    removed = remove_stale_enrichment(session, graph["graph_version"])
                for label in ("Researcher", "Organization", "Paper", "Topic", "Venue", *ENRICH_LABELS):
                    session.run(f"CREATE CONSTRAINT {label.lower()}_id IF NOT EXISTS FOR (n:{label}) REQUIRE n.id IS UNIQUE").consume()
                v4 = import_graph(session, artifact, batch_size=batch_size)
                added = import_enrichment(session, graph, batch_size=batch_size)
    except (Neo4jError, DriverError) as exc:
        raise ValueError(f"Neo4j import failed: {type(exc).__name__}: {str(getattr(exc, 'message', None) or exc)[:300]}") from None
    endpoint = urlsplit(uri)
    report = {"stage": "load-enriched", "graph_version": graph["graph_version"], "base_graph_version": graph["base_graph_version"],
              "input_sha256": file_sha256, "neo4j_endpoint": f"{endpoint.scheme}://{endpoint.hostname}:{endpoint.port}",
              "counts": enriched_counts(graph), "v4_layer_database": v4, "stale_enrichment_found": stale, "stale_enrichment_removed": removed,
              "enrichment_layer_database": added,
              "vector_index": "not created here; created with the embedding index (specification §6.2)",
              "semantic_accuracy": "not_measured_by_this_stage"}
    if public_manifest is not None:
        report["public_release"] = graph["public_release"]
    write_json(report_path, report)
    return report
