"""Independently reconcile candidate relationship and evidence sets."""
import argparse
from collections import Counter, defaultdict
from itertools import combinations
from math import fsum, isclose
from pathlib import Path

from scientific_network.collect.storage import write_json
from scientific_network.enrich.graph5 import split_layers
from scientific_network.quality.phase1 import require
from scientific_network.quality.phase3 import load, verify
from scientific_network.quality.provenance import execution_receipt, sha256_file


def reconcile_base(graph):
    nodes = {n["id"]: n for n in graph["nodes"]}
    records = {e["id"]: e for e in graph["evidence"]}
    edges = {(e["relation"], e["source_id"], e["target_id"]): e for e in graph["edges"]}
    ids = {e["edge_id"] for e in graph["edges"]}
    require(len(nodes) == len(graph["nodes"]) and len(records) == len(graph["evidence"])
            and len(edges) == len(ids) == len(graph["edges"]), "duplicate semantic key or graph identifier")
    byline, topics, organizations = defaultdict(dict), defaultdict(dict), defaultdict(lambda: defaultdict(set))
    aff_evidence, aff_papers = defaultdict(set), defaultdict(set)
    referenced = set()
    quarantined = {i for i, n in nodes.items() if n["properties"].get("unresolved_author_reason") == "phase3_work_quarantine"}
    require(len(quarantined) == 19, "unexpected quarantine size")
    for rel, a, b in edges:
        edge = edges[rel, a, b]
        refs = edge["evidence_ids"]
        require(a in nodes and b in nodes and a != b and edge["graph_version"] == graph["graph_version"]
                and bool(refs) and len(refs) == len(set(refs)) and all(ref in records for ref in refs),
                "invalid base edge reference")
        referenced.update(refs)
        if rel == "AUTHORED":
            require(b not in quarantined and a not in byline[b], "authorship on ineligible work")
            byline[b][a] = edge["edge_id"]
        elif rel == "HAS_TOPIC":
            require(a not in quarantined or edge["properties"]["text_source"] == "title", "topic from ineligible work")
            topics[a][b] = edge["edge_id"]
        elif rel == "CITES":
            require(a not in quarantined and b not in quarantined, "citation touches quarantined work")
    triple_ids, triples = set(), set()
    for o in graph["affiliation_observations"]:
        paper, person, org = o["paper_id"], o["researcher_id"], o["organization_id"]
        refs = o["evidence_ids"]
        require(paper not in quarantined and person in byline[paper] and org in nodes and nodes[org]["label"] == "Organization"
                and o["id"] not in triple_ids and (paper, person, org) not in triples
                and all(records[i]["kind"] == "observed" for i in refs), "invalid factual affiliation")
        triple_ids.add(o["id"])
        triples.add((paper, person, org))
        organizations[paper][org].add(person)
        aff_evidence[person, org].update(refs)
        aff_papers[person, org].add(paper)
        referenced.update(refs)
    require({(a, b) for r, a, b in edges if r == "AFFILIATED_WITH"} == aff_papers.keys(),
            "affiliation aggregate key set mismatch")
    for (person, org), papers in aff_papers.items():
        edge = edges["AFFILIATED_WITH", person, org]
        require(set(edge["evidence_ids"]) == aff_evidence[person, org]
                and edge["properties"]["support_paper_count"] == len(papers), "affiliation aggregate support mismatch")

    expected = defaultdict(dict)
    for paper, people in byline.items():
        official = nodes[paper]["properties"]["official_author_count"]
        for left, right in combinations(sorted(people), 2):
            expected["COAUTHORED_WITH", left, right][paper] = (
                {people[left], people[right]}, 1.0 / (official - 1))
        orgs = organizations[paper]
        eligible_org_pairs = {}
        for left, right in combinations(sorted(orgs), 2):
            left_people, right_people = orgs[left], orgs[right]
            left_eligible = {p for p in left_people if right_people - {p}}
            right_eligible = {p for p in right_people if left_people - {p}}
            if left_eligible and right_eligible:
                eligible_org_pairs[left, right] = ({people[p] for p in left_eligible | right_eligible}
                   | {edges["AFFILIATED_WITH", p, left]["edge_id"] for p in left_eligible}
                   | {edges["AFFILIATED_WITH", p, right]["edge_id"] for p in right_eligible})
        for (left, right), inputs in eligible_org_pairs.items():
            expected["COLLABORATED_WITH", left, right][paper] = inputs, 1.0 / len(eligible_org_pairs)
        for topic, topic_edge in topics[paper].items():
            for person, authored in people.items():
                expected["RESEARCHES_TOPIC", person, topic][paper] = {authored, topic_edge}, 0
            for org, members in orgs.items():
                support = {topic_edge} | {people[p] for p in members} | {
                    edges["AFFILIATED_WITH", p, org]["edge_id"] for p in members}
                expected["CONTRIBUTES_TO_TOPIC", org, topic][paper] = support, 0
    minimum = {"RESEARCHES_TOPIC": 2, "CONTRIBUTES_TO_TOPIC": 3}
    expected = {key: papers for key, papers in expected.items() if len(papers) >= minimum.get(key[0], 1)}
    actual = {key: edge for key, edge in edges.items() if edge["evidence_kind"] == "derived"}
    require(expected.keys() == actual.keys(), "missing or extra derived relations")
    totals = defaultdict(Counter)
    for key, papers in expected.items():
        edge = actual[key]
        refs = [records[i] for i in edge["evidence_ids"]]
        support_edges = set().union(*(inputs for inputs, _ in papers.values()))
        support_papers = {p for r in refs for p in r["support_paper_ids"]}
        require(support_papers == papers.keys()
                and support_edges == {e for r in refs for e in r["support_edge_ids"]}
                and edge["properties"]["support_count"] == len(papers), "derived support set differs")
        if key[0] in {"COAUTHORED_WITH", "COLLABORATED_WITH"}:
            require(isclose(edge["properties"]["fractional_weight"], fsum(w for _, w in papers.values()),
                            rel_tol=1e-12, abs_tol=1e-12), "incorrect derived support weight")
        totals[key[0]].update({"relations": 1, "paper_references": len(papers), "edge_references": len(support_edges)})
    referenced.update(i for n in nodes.values() for i in n["properties"].get("sector_evidence_ids", []))
    require(referenced == records.keys(), "orphan or unresolved base evidence")
    return {"nodes": len(nodes), "edges": len(edges), "evidence": len(records), "affiliation_triples": len(triples),
            "derived_support": {k: dict(v) for k, v in sorted(totals.items())}}


def reconcile_enriched(graph, base, base_sha):
    reloaded, layer = split_layers(graph)
    require(reloaded == base and graph["base_graph_file_sha256"] == base_sha, "base linkage differs")
    nodes = {n["id"] for n in graph["nodes"]}
    all_edge_ids = {e["edge_id"] for e in graph["edges"]}
    records = {e["id"]: e for e in layer["evidence"]}
    require(len(nodes) == len(graph["nodes"]) and len(all_edge_ids) == len(graph["edges"])
            and len(records) == len(layer["evidence"]), "duplicate enriched IDs")
    paper_entities = defaultdict(set)
    for e in layer["edges"]:
        if e["relation"] in {"USES_METHOD", "ADDRESSES_TASK", "USES_DATASET"}:
            paper_entities[e["source_id"]].add(e["target_id"])
    papers_by_entity = defaultdict(set)
    for paper, entities in paper_entities.items():
        for entity in entities:
            papers_by_entity[entity].add(paper)
    referenced = set()
    semantic = set()
    for e in layer["edges"]:
        key = e["relation"], e["source_id"], e["target_id"]
        rel, left, right = key
        require(left in nodes and right in nodes and left != right and key not in semantic
                and e["graph_version"] == graph["graph_version"], "invalid enrichment endpoint, key or version")
        semantic.add(key)
        refs = [records[i] for i in e["evidence_ids"]]
        referenced.update(e["evidence_ids"])
        if rel in {"APPLIED_TO", "EVALUATED_ON", "RELATED_TO"}:
            props = e["properties"]
            support = set(props["support_paper_ids"])
            require(len(support) == props["support_count"], "enrichment support count mismatch")
            eligible = papers_by_entity[left] & papers_by_entity[right]
            required_support = eligible if rel == "RELATED_TO" else {r["paper_id"] for r in refs}
            require(support == required_support and support <= eligible, "enrichment relation support differs")
        for record in refs:
            if record["kind"] == "extracted" and record.get("source") == "official_roster_title":
                require(record["source_raw_sha256"] and record["source_locator"], "missing official title trace")
    require(referenced == records.keys(), "orphan or unresolved enrichment evidence")
    return {"nodes": len(nodes), "edges": len(all_edge_ids), "enrichment_evidence": len(records),
            "exact_base_equivalence": True, "semantic_correctness": "not_measured"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--enriched", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    require(not args.output.exists(), "reconciliation receipt already exists")
    files = {}
    for root in (args.base, args.enriched):
        receipt = load(root / "input-manifest.json")
        files.update({str(root / name): digest for name, digest in receipt["output_sha256"].items()})
    verify(files)
    base_path, enriched_path = args.base / "graph.json", args.enriched / "graph.json"
    base = load(base_path)
    base_receipt = reconcile_base(base)
    enriched_receipt = reconcile_enriched(load(enriched_path), base, files[str(base_path)])
    verify(files)
    write_json(args.output, {"base_sha256": files[str(base_path)], "enriched_sha256": files[str(enriched_path)],
                            "base": base_receipt, "enriched": enriched_receipt,
                            "execution": execution_receipt(__spec__.name)})


if __name__ == "__main__":
    main()
