"""Build local-only candidate text, works and evidence packages from pinned D054 inputs."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
import json
import re

from scientific_network.collect.openalex_release import reconstruct_abstract
from scientific_network.collect.storage import write_json, write_jsonl
from scientific_network.enrich.textutil import paper_text
from scientific_network.quality.phase1 import json_lines, require
from scientific_network.quality.phase3 import BASE, CORRECTIVE, WORKS, load, verify
from scientific_network.quality.phase4_binding import BASE_GRAPH, BASE_SHA, BASE_VERSION, GRAPH, GRAPH_SHA, GRAPH_VERSION
from scientific_network.quality.phase3_enriched import TEXTS, check_text, spans
from scientific_network.quality.provenance import execution_receipt, sha256_file
from scientific_network.quality.phase2_papers import OPENALEX

METHOD = "phase4-sources-v1"
TEXT_READY = "candidate-local-restricted"


def hash_text(value):
    return sha256(value.encode("utf-8")).hexdigest()


def unique(rows, key):
    result = {}
    for row in rows:
        identifier = row[key]
        require(identifier not in result, f"duplicate {key}: {identifier}")
        result[identifier] = row
    return result


def project_paper(work, historical, decision, node):
    pid = work["paper_id"]
    roster, oa = work["roster"], work["openalex"] or {}
    title, source = roster["title"], oa.get("source") or {}
    eligible = decision["eligible"]
    require(node["name"] == title and node["properties"]["official_url"] == roster["official_url"]
            and decision["official_doi"] == work["doi"], f"official metadata differs: {pid}")
    if eligible:
        require(work["match"]["status"] == "matched" and decision["openalex_work_id"] == oa["id"]
                and node["properties"]["openalex_id"] == oa["id"].rsplit("/", 1)[-1]
                and decision["phase1_openalex_source"] == {
                    "sha256": source["raw_sha256"], "request_id": source["request_id"],
                    "locator": source["locator"]}, f"work source differs: {pid}")
    else:
        require("openalex_id" not in node["properties"], f"ineligible work in graph: {pid}")

    abstract = oa.get("abstract") or None
    original = historical["text"]
    official_input = paper_text(title, abstract)
    provider_title = oa.get("title") or title
    require(original in {official_input, paper_text(provider_title, abstract)},
            f"historical text cannot be reconciled: {pid}")
    canonical = official_input if eligible else title
    text = {"id": pid, "title": title, "text": canonical, "year": work["year"], "venue_id": work["venue_id"]}
    projection = {**{k: work[k] for k in ("paper_id", "year", "venue_id", "doi", "track")},
                  "official_title": title, "official_url": roster["official_url"],
                  "openalex": {"id": oa["id"], "abstract": abstract} if eligible else None}
    provenance = {
        "paper_id": pid, "version": METHOD, "official_url": roster["official_url"],
        "official_source_url": roster["source_url"], "official_locator": roster["source_locator"],
        "official_raw_sha256": roster["source_sha256"], "historical_text_sha256": hash_text(original),
        "candidate_text_sha256": hash_text(canonical), "eligible_work_id": oa["id"] if eligible else None,
        "source_type": "official_title_and_accepted_abstract" if eligible and abstract else "official_title",
        "reason": "accepted_work" if eligible else "work_ineligible",
        "work_raw_sha256": source.get("raw_sha256"), "work_locator": source.get("locator"),
        "work_request_id": source.get("request_id"),
    }
    variant = None
    if eligible and canonical != original:
        # The shared abstract maps one-to-one. Provider-title offsets remain in the historical snapshot.
        old_start = len(provider_title.strip()) + 1
        new_start = len(title.strip()) + 1
        shared = (abstract or "").strip()
        require(original[old_start:] == canonical[new_start:] == shared, f"abstract offsets differ: {pid}")
        variant = {"id": pid, "text": original, "sha256": hash_text(original),
                   "canonical_sha256": hash_text(canonical), "provider_title_maps_to_canonical": False,
                   "shared_abstract": {"extraction_start": old_start, "canonical_start": new_start,
                                       "length": len(shared)}}
    return text, projection, provenance, variant


def extracted_provenance(record, text, variant, source):
    pid = record["paper_id"]
    original = variant["text"] if variant else text["text"]
    official = source["eligible_work_id"] is None
    if official:
        require(record["source"] == "official_roster_title"
                and (record["source_url"], record["source_locator"], record["source_raw_sha256"])
                == (source["official_source_url"], source["official_locator"], source["official_raw_sha256"]),
                f"quarantined extraction locator differs: {pid}")
    normalized = {**record, "source": "openalex_abstract_or_title"} if official else record
    allowed, _ = check_text(normalized, original, text["title"], not official)
    require(allowed, f"ineligible extraction source: {pid}")
    return {"evidence_id": record["id"], "paper_id": pid, "text_sha256": record["text_sha256"],
            "snapshot": "extraction-title-variants.jsonl" if variant else "texts.jsonl",
            "spans": spans(record), "source_type": record["source"]}


def verify_accepted_raw(works, accepted, pins):
    by_digest = defaultdict(list)
    for pid in accepted:
        oa = works[pid]["openalex"]
        by_digest[oa["source"]["raw_sha256"]].append(oa)
    checked = {}
    for digest, records in sorted(by_digest.items()):
        path = OPENALEX / "objects" / digest
        require(pins[str(path)] == digest, "accepted raw source is unpinned")
        raw_bytes = path.read_bytes()
        require(sha256(raw_bytes).hexdigest() == digest, "accepted raw work source differs")
        response = json.loads(raw_bytes)
        for oa in records:
            locator = oa["source"]["locator"]
            match = re.fullmatch(r"results\[(\d+)\](?:@page\d+)?", locator)
            require(locator == "$" or match, "unrecognized accepted-work locator")
            raw = response if locator == "$" else response["results"][int(match[1])]
            require(raw["id"] == oa["id"] and raw["title"] == oa["title"]
                    and reconstruct_abstract(raw.get("abstract_inverted_index")) == oa["abstract"],
                    "accepted work text differs from raw source")
        checked[str(path)] = digest
    return checked


def build(output):
    receipt = GRAPH.parent / "input-manifest.json"
    change = CORRECTIVE / "candidate-change-manifest.json"
    pins = load(receipt)["inputs"]
    inputs = {str(p): pins[str(p)] for p in (WORKS, TEXTS, change, BASE)}
    inputs.update({str(GRAPH): GRAPH_SHA, str(BASE_GRAPH): BASE_SHA, str(receipt): sha256_file(receipt)})
    verify(inputs)
    from scientific_network.quality.phase4_ledger import AFFILIATION_BUILDER, frozen_affiliations, reconcile, write_indexes

    baseline = frozen_affiliations(BASE)
    graph = load(GRAPH)
    require((graph["graph_version"], graph["base_graph_version"], graph["base_graph_file_sha256"])
            == (GRAPH_VERSION, BASE_VERSION, BASE_SHA), "candidate graph lineage differs")
    require(tuple(len(graph[k]) for k in ("nodes", "edges", "evidence", "affiliation_observations"))
            == (50356, 243343, 160576, 56280), "candidate graph counts differ")
    nodes = unique(graph["nodes"], "id")
    edges = unique(graph["edges"], "edge_id")
    evidence = unique(graph["evidence"], "id")
    papers = {i: r for i, r in nodes.items() if r["label"] == "Paper"}
    def work_records():
        for _, row in json_lines(WORKS):
            if row["openalex"]:
                row["openalex"].pop("authorships", None)
                row["openalex"].pop("referenced_works", None)
            yield row

    works = unique(work_records(), "paper_id")
    history = unique((r for _, r in json_lines(TEXTS)), "id")
    manifest = load(change)
    decisions = unique(manifest["eligibility"], "paper_id")
    quarantine = {i for i, r in decisions.items() if not r["eligible"]}
    require(papers.keys() == decisions.keys() == works.keys() == history.keys()
            and len(papers) == 13617 and len(quarantine) == 19, "candidate paper population differs")
    texts, projections, ledger, variants = {}, {}, {}, {}
    for pid in sorted(papers):
        text, work, provenance, variant = project_paper(works[pid], history[pid], decisions[pid], papers[pid])
        texts[pid], projections[pid], ledger[pid] = text, work, provenance
        if variant:
            variants[pid] = variant
    require(len(variants) == 11 and sum(ledger[p]["candidate_text_sha256"] != ledger[p]["historical_text_sha256"]
                                       for p in quarantine) == 10, "text variant census differs")
    raw_pins = verify_accepted_raw(works, papers.keys() - quarantine, pins)
    inputs.update(raw_pins)

    lineage = [extracted_provenance(r, texts[r["paper_id"]], variants.get(r["paper_id"]), ledger[r["paper_id"]])
               for r in evidence.values() if r["kind"] == "extracted"]
    require(sum(r["paper_id"] in quarantine for r in lineage) == 2, "title-only extraction count differs")
    topic_title_only = 0
    active = set()
    for edge in edges.values():
        left, right = edge["source_id"], edge["target_id"]
        require(left in nodes and right in nodes, "foreign edge endpoint")
        active.update(edge["evidence_ids"])
        if edge["relation"] != "HAS_TOPIC":
            continue
        source_type = edge["properties"]["text_source"]
        require(source_type in {"title", "abstract"} and (left not in quarantine or source_type == "title"),
                f"ineligible topic input: {left}")
        topic_title_only += left in quarantine
        source_text = texts[left]["title"] if source_type == "title" else projections[left]["openalex"]["abstract"]
        for ref in edge["evidence_ids"]:
            record = evidence[ref]
            locator = re.search(r";(title|abstract)\[(\d+):(\d+)\]$", record["source_locator"])
            require(locator and locator[1] == source_type and source_text
                    and source_text.strip()[int(locator[2]):int(locator[3])] == record["excerpt"],
                    f"topic evidence span differs: {ref}")
            if left in quarantine:
                source = ledger[left]
                require(record["raw_sha256"] == source["official_raw_sha256"]
                        and record["source_url"] == source["official_source_url"]
                        and record["source_locator"] == source["official_locator"] + locator[0],
                        f"title topic source differs: {ref}")
    require(topic_title_only == 11, "quarantined topic edge count differs")

    proof, counts, source_pins = reconcile(graph, baseline, manifest, quarantine, nodes, edges, evidence, active, pins)
    inputs.update(source_pins)
    verify(inputs)
    output.mkdir(parents=True, exist_ok=False, mode=0o700)
    write_jsonl(output / "texts.jsonl", list(texts.values()))
    write_jsonl(output / "accepted-works.jsonl", list(projections.values()))
    write_jsonl(output / "text-provenance.jsonl", list(ledger.values()))
    write_jsonl(output / "extraction-title-variants.jsonl", list(variants.values()))
    write_jsonl(output / "extraction-evidence-provenance.jsonl", lineage)
    write_jsonl(output / "supplementary-provenance.jsonl", proof)
    write_jsonl(output / "source-quarantine.jsonl", [
        {**ledger[p], "decision_id": decisions[p]["decision_id"], "reasons": decisions[p]["phase1_reasons"],
         "rejected_ids": ([works[p]["openalex"]["id"]] +
                          [r["id"] for r in works[p]["openalex"].get("alternates", [])]) if works[p]["openalex"] else [],
         "review_candidate_ids": [r["id"] for r in works[p].get("review_candidates", [])],
         "historical_text_replaced": history[p]["text"] != texts[p]["text"]} for p in sorted(quarantine)])
    write_indexes(output, graph, evidence, GRAPH_SHA)
    verify(inputs)
    counts.update({"papers": len(papers), "accepted_works": len(papers) - len(quarantine),
                   "papers_with_approved_abstract": sum(r["source_type"] == "official_title_and_accepted_abstract"
                                                        for r in ledger.values()),
                   "quarantined_title_only": len(quarantine), "historical_text_replacements": 10,
                   "eligible_provider_title_variants": len(variants),
                   "accepted_raw_work_objects_checked": len(raw_pins),
                   "extracted_evidence_checked": len(lineage), "quarantined_title_extractions": 2,
                   "quarantined_title_topic_edges": topic_title_only,
                   "evidence_by_kind": dict(Counter(r["kind"] for r in evidence.values()))})
    write_json(output / "manifest.json", {
        "format": METHOD, "status": TEXT_READY, "graph_version": GRAPH_VERSION, "graph_sha256": GRAPH_SHA,
        "base_graph_version": BASE_VERSION, "base_graph_sha256": BASE_SHA,
        "inputs": inputs, "counts": counts, "execution": execution_receipt(__spec__.name, configs=(AFFILIATION_BUILDER,)),
        "output_sha256": {p.name: sha256_file(p) for p in sorted(output.iterdir())},
    })
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    print(build(parser.parse_args().output))
