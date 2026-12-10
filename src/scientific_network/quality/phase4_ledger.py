"""Candidate evidence reconciliation and runtime indexes."""
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime
import gzip
import json
from pathlib import Path
import runpy
import sqlite3

from scientific_network.quality.phase1 import require
from scientific_network.quality.phase3 import load
from scientific_network.quality.provenance import sha256_file
from scientific_network.resolve.release import _sha

AFFILIATION_BUILDER = Path("apps/research-explorer/backend/scripts/build_affiliation_index.py")
TRIPLE = ("paper_id", "researcher_id", "organization_id")


def triple(row):
    return tuple(row[k] for k in TRIPLE)


def frozen_affiliations(path):
    return {r["id"]: triple(r) for r in load(path)["affiliation_observations"]}


def reconcile(graph, baseline, manifest, quarantine, nodes, edges, evidence, active, pins):
    observations = {triple(r): r for r in graph["affiliation_observations"]}
    require(len(observations) == len({r["id"] for r in observations.values()}) == 56280,
            "affiliation triples or observation IDs are duplicated")
    excluded = {t for t in baseline.values() if t[0] in quarantine}
    removed = {baseline[d["observation_id"]] for d in manifest["frozen_affiliation_observation_decisions"]
               if d["action"] == "remove"}
    added = {triple(r): r for r in manifest["proposed_affiliation_triples"]}
    require((len(excluded), len(removed), len(added)) == (30, 7, 44)
            and not removed & excluded and not added.keys() & set(baseline.values())
            and observations.keys() == (set(baseline.values()) - excluded - removed) | added.keys(),
            "candidate affiliation triples differ from exact corrected set")
    authorships = {(e["target_id"], e["source_id"]): e for e in edges.values() if e["relation"] == "AUTHORED"}
    for (p, r, o), row in observations.items():
        require(nodes[p]["label"] == "Paper" and nodes[r]["label"] == "Researcher"
                and nodes[o]["label"] == "Organization" and (p, r) in authorships, "invalid affiliation endpoints")
        active.update(row["evidence_ids"])
    for node in nodes.values():
        active.update(node["properties"].get("sector_evidence_ids", []))
    require(active == evidence.keys(), "unattached or missing evidence")
    for row in evidence.values():
        require(set(row.get("support_edge_ids", [])) <= edges.keys()
                and all(p in nodes and nodes[p]["label"] == "Paper" for p in row.get("support_paper_ids", [])),
                "unresolved evidence support")

    by_digest = defaultdict(list)
    for path, digest in pins.items():
        if path.endswith(f"/objects/{digest}"):
            by_digest[digest].append(path)
    proof, checked = [], {}

    def confirm(source, role, listed):
        digest = source["sha256"]
        paths = [source["path"]] if "path" in source else by_digest[digest]
        ref = "evidence:phase3:" + _sha(role, digest, source["url"], source["locator"])[:24]
        require(ref in listed, f"missing {role} evidence reference")
        record = evidence[ref]
        path, _, locator = record["source_locator"].partition("#")
        require(path in paths and pins.get(path) == record["raw_sha256"] == digest
                and record["source_url"] == source["url"] and locator == source["locator"]
                and datetime.fromisoformat(record["retrieved_at"]) == datetime.fromisoformat(source["retrieved_at"]),
                f"{role} evidence locator or hash differs")
        if path not in checked:
            require(sha256_file(Path(path)) == digest, f"{role} raw source differs")
            checked[path] = digest
        proof.append({"evidence_id": ref, "role": role, "source": {**source, "path": path}})
        return ref

    for row in manifest["proposed_authorship_observations"]:
        key = row["paper_id"], row["proposed_researcher_id"]
        edge = authorships[key]
        require(edge["properties"]["byline_position"] == row["official_position"]
                and edge["properties"]["recovery"] == "supplementary_openalex", "recovered authorship differs")
        source, = (r["source"] for r in row["external_identifier_evidence"]
                   if r["namespace"] == "openalex" and r["identifier"] == row["proposed_provider_id"])
        confirm(source, "author_id", edge["evidence_ids"])
        proof[-1]["edge_id"] = edge["edge_id"]

    for key, row in added.items():
        observation = observations[key]
        refs = set()
        for claim in row["evidence"]:
            refs.add(confirm(claim["attribution"]["source"], "publisher_affiliation", observation["evidence_ids"]))
            proof[-1]["observation_id"] = observation["id"]
            refs.add(confirm(claim["organization_identity"]["source"], "institution_identity", observation["evidence_ids"]))
            proof[-1]["observation_id"] = observation["id"]
        require(refs == set(observation["evidence_ids"]), "unexpected affiliation proof reference")

    for patch in manifest["proposed_organization_patches"]:
        node = nodes[patch["organization_id"]]
        require(node["properties"]["sector"] == patch["new_value"], "sector patch value differs")
        listed = node["properties"]["sector_evidence_ids"]
        refs = set()
        for claim in patch["evidence"]["official_or_direct_registry"]:
            if claim.get("sector") == patch["new_value"] and all(claim[k] for k in ("direct", "applicable", "same_entity")):
                refs.add(confirm(claim["source"], "organization_sector", listed))
                proof[-1]["organization_id"] = node["id"]
        require(refs == set(listed), "unexpected sector proof reference")

    require({r["id"] for r in evidence.values() if r["id"].startswith("evidence:phase3:")}
            == {r["evidence_id"] for r in proof}, "unclassified supplementary evidence")
    return proof, {"evidence": len(evidence), "affiliations": len(observations), "affiliations_added": len(added),
                   "affiliations_removed": len(removed), "affiliations_ineligible": len(excluded),
                   "source_proofs_by_role": dict(Counter(r["role"] for r in proof)),
                   "unique_supplementary_raw_objects_checked": len(checked)}, checked


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def write_indexes(output, graph, evidence, graph_sha):
    affiliation_index = runpy.run_path(str(AFFILIATION_BUILDER))["build_from_graph"](graph, graph_sha)
    observed = {(p, r, o) for o, papers in affiliation_index["authorships"].items()
                for p, researchers in papers.items() for r in researchers}
    affiliations = graph["affiliation_observations"]
    require(observed == {triple(row) for row in affiliations}
            and affiliation_index["organizations"] ==
            {o: list(p) for o, p in affiliation_index["authorships"].items()}, "affiliation index differs")
    (output / "affiliations.json.gz").write_bytes(gzip.compress(compact(affiliation_index).encode(), mtime=0))
    with closing(sqlite3.connect(output / "ledger.sqlite")) as conn, conn:
        conn.executescript("""
            CREATE TABLE evidence (id TEXT PRIMARY KEY NOT NULL, payload TEXT NOT NULL);
            CREATE TABLE affiliations (seq INTEGER PRIMARY KEY, researcher_id TEXT NOT NULL,
                organization_id TEXT NOT NULL, paper_id TEXT NOT NULL, payload TEXT NOT NULL,
                UNIQUE (researcher_id, organization_id, paper_id));
            CREATE INDEX affiliation_org ON affiliations(organization_id);
            CREATE INDEX affiliation_paper ON affiliations(paper_id);
            CREATE TABLE metadata (key TEXT PRIMARY KEY NOT NULL, value TEXT NOT NULL);
            CREATE TABLE sector_evidence (
                organization_id TEXT NOT NULL, evidence_id TEXT NOT NULL REFERENCES evidence(id),
                PRIMARY KEY (organization_id, evidence_id));
        """)
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executemany("INSERT INTO evidence VALUES (?,?)",
                         ((eid, compact(row)) for eid, row in evidence.items()))
        conn.executemany("INSERT INTO affiliations VALUES (?,?,?,?,?)",
                         ((i, row["researcher_id"], row["organization_id"], row["paper_id"], compact(row))
                          for i, row in enumerate(affiliations)))
        conn.executemany("INSERT INTO metadata VALUES (?,?)",
                         [("graph_version", graph["graph_version"]), ("graph_sha256", graph_sha)])
        conn.executemany("INSERT INTO sector_evidence VALUES (?,?)",
                         ((n["id"], ref) for n in graph["nodes"] for ref in n["properties"].get("sector_evidence_ids", [])))
        require(conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
                and conn.execute("PRAGMA foreign_key_check").fetchone() is None, "SQLite integrity failure")
        for eid, payload in conn.execute("SELECT id,payload FROM evidence"):
            require(evidence[eid] == json.loads(payload), "SQLite evidence differs")
        rows = conn.execute("SELECT paper_id,researcher_id,organization_id,payload FROM affiliations ORDER BY seq")
        for expected, (*keys, payload) in zip(affiliations, rows, strict=True):
            require(tuple(keys) == triple(expected) and json.loads(payload) == expected, "SQLite affiliation differs")
