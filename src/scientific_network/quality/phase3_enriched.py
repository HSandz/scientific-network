"""Migrate frozen enrichment evidence onto the validated D054 base candidate."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path

from scientific_network.collect.storage import write_json, write_jsonl
from scientific_network.enrich.e3 import frozen_v4_validator
from scientific_network.enrich.finalize import finalize_entities
from scientific_network.enrich.graph5 import ENRICH_LABELS, MIN_SUPPORT, build_enriched_graph, enriched_counts, split_layers, validate_enriched
from scientific_network.enrich.part_of_rule import check_integrity
from scientific_network.enrich.relations import PAPER_RELATION
from scientific_network.enrich.textutil import acronym_map, expand
from scientific_network.quality.phase1 import json_lines, require
from scientific_network.quality.phase3 import BASE, ENRICHED, METHOD, WORKS, input_pins, load, load_candidates, verify
from scientific_network.quality.phase3_base import write_graph
from scientific_network.quality.provenance import execution_receipt, sha256_file
from scientific_network.resolve.release import _roster_evidence

ENRICH_CONFIG = Path("configs/enrichment-v3.json")
QUALITY_CONFIG = Path("configs/quality-release-v1.yaml")
TEXTS = Path("data/interim/enrichment-v1/texts.jsonl")
E2 = Path("data/interim/enrichment-v1/e2")
LINKS = Path("data/interim/enrichment-v3/link/links.jsonl")
ORG_FACTS = Path("data/interim/enrichment-v2/org-facts.json")
PAPER_EDGES = frozenset(PAPER_RELATION.values())
EXTRACTED_RELATIONS = {"APPLIED_TO", "EVALUATED_ON"}


def spans(record):
    if "head_span" in record and "tail_span" in record:
        return [record["head_span"], record["tail_span"]]
    return [[record["start"], record["end"]]]


def check_text(record, text, official_title, eligible):
    require(record["source"] == "openalex_abstract_or_title"
            and record["text_sha256"] == sha256(text.encode()).hexdigest(), "extraction text hash mismatch")
    offsets = spans(record)
    require(all(0 <= start < end <= len(text) for start, end in offsets), "invalid extraction offsets")
    if "surface" in record:
        start, end = offsets[0]
        surface = text[start:end]
        require(surface == record["surface"] or (eligible and expand(surface, acronym_map(text)) == record["surface"]),
                "extraction surface differs from its text span and documented acronym expansion")
    # Even a span in the title of an abstract-bearing extraction input depends on that larger context.
    official_only = text == official_title
    return eligible or official_only, "official_title" if official_only else "work_dependent_text"


def retained_relation(edge, evidence_ids, evidence, eligible_entities):
    relation, left, right = edge["relation"], edge["source_id"], edge["target_id"]
    props = edge["properties"]
    if relation == "RELATED_TO":
        papers = [p for p in props["support_paper_ids"] if {left, right} <= eligible_entities.get(p, set())]
        if len(papers) < MIN_SUPPORT[relation]:
            return None
        return {**edge, "properties": {**props, "support_count": len(papers), "support_paper_ids": papers}}
    records = [evidence[i] for i in evidence_ids if {left, right} <= eligible_entities.get(evidence[i]["paper_id"], set())]
    papers = sorted({r["paper_id"] for r in records})
    same_sentence = sum(r["same_sentence"] for r in records)
    if len(papers) >= MIN_SUPPORT[relation]:
        rule = "two_or_more_papers"
    elif len(papers) == 1 and same_sentence == len(records):
        rule = "single_paper_same_sentence"
    else:
        return None
    return {**edge, "evidence_ids": [r["id"] for r in records], "properties": {
        **props, "support_count": len(papers), "support_paper_ids": papers,
        "same_sentence_papers": same_sentence, "support_rule": rule}}


def migrate(layer, texts, source_by_paper, quarantine, config):
    evidence = {r["id"]: r for r in layer["evidence"]}
    require(len(evidence) == len(layer["evidence"]), "duplicate historical enrichment evidence")
    rejected, ledger = set(), []
    text_types = Counter()
    for record in layer["evidence"]:
        if record["kind"] != "extracted":
            require(record["kind"] in {"wikidata", "wikipedia"}, f"unexpected enrichment kind {record['kind']}")
            continue
        paper = record["paper_id"]
        source = source_by_paper[paper]
        allowed, source_type = check_text(record, texts[paper], source["title"], paper not in quarantine)
        text_types[source_type, allowed] += 1
        if paper not in quarantine:
            continue
        if allowed:
            evidence[record["id"]] = {**record, "source": "official_roster_title",
                                     "source_url": source["official_url"], "source_locator": source["official_locator"],
                                     "source_raw_sha256": source["official_sha256"]}
        else:
            rejected.add(record["id"])
        ledger.append({"record_type": "extracted_evidence", "record_id": record["id"], "paper_id": paper,
                       "action": "retain" if allowed else "withhold", "source_type": source_type,
                       "text_sha256": record["text_sha256"], "spans": spans(record),
                       "locator": source["official_locator"] if allowed else source["work_locator"],
                       "source_sha256": source["official_sha256"] if allowed else source["work_sha256"],
                       "original_work_status": source["original_status"]})

    paper_edges, original_touched = [], set()
    for edge in layer["edges"]:
        if edge["relation"] not in PAPER_EDGES:
            continue
        a, b = edge["source_id"], edge["target_id"]
        refs = [r for r in edge["evidence_ids"] if r not in rejected]
        if a in quarantine:
            ledger.append({"record_type": edge["relation"], "record_id": edge["edge_id"], "paper_id": a,
                           "entity_id": b, "action": "retain" if refs else "withhold",
                           "evidence_ids": edge["evidence_ids"], "retained_evidence_ids": refs})
            if refs != edge["evidence_ids"]:
                original_touched.add(b)
        if refs:
            # Historical paper edges contain exactly one selected mention record.
            require(len(refs) == 1, "paper/entity edge has ambiguous selected mention")
            paper_edges.append({**edge, "evidence_ids": refs})

    original_nodes = {n["id"]: n for n in layer["nodes"] if n["label"] in ENRICH_LABELS}
    count = Counter(e["target_id"] for e in paper_edges)
    min_papers = config["node_threshold_papers"]
    remove_nodes = {i for i in original_nodes if count[i] < min_papers}
    require(remove_nodes <= original_touched, "pre-existing entity support violates threshold")
    touched = original_touched - remove_nodes
    paper_edges = [e for e in paper_edges if e["target_id"] not in remove_nodes]
    paper_entities = defaultdict(set)
    for edge in paper_edges:
        paper_entities[edge["source_id"]].add(edge["target_id"])

    # Reproduce the old deterministic merge lookup from cached decisions. Recount affected surface forms
    # in original mention order with the frozen mapping, preserving entity IDs and accepted external links.
    surfaces = defaultdict(Counter)
    if touched:
        mentions = [r for _, r in json_lines(E2 / "mentions.jsonl")]
        embeds = {(kind, a): (kind, b) for kind, a, b in load(E2 / "merge-map.json")["pairs"]}
        pre_nodes = [r for _, r in json_lines(E2 / "entities.jsonl")]
        links = {r["id"]: r for _, r in json_lines(LINKS)}
        frozen_entities = finalize_entities(mentions, embeds, pre_nodes, links, min_papers=min_papers,
                                            enrichment_version=config["config_version"])
        require({n["id"]: n for n in frozen_entities["nodes"]} == original_nodes,
                "cached merge decisions do not reproduce the frozen entity inventory")
        lookup = frozen_entities["lookup"]
        for mention in mentions:
            if mention["status"] == "kept":
                entity = lookup.get((mention["type"], mention["key"]))
                if entity in touched and entity in paper_entities.get(mention["paper_id"], set()):
                    surfaces[entity][mention["text"]] += 1
    nodes = []
    for node in layer["nodes"]:
        identifier = node["id"]
        if identifier in remove_nodes:
            ledger.append({"record_type": node["label"], "record_id": identifier, "action": "withhold",
                           "remaining_papers": count[identifier], "reason": "below frozen distinct-paper threshold"})
        elif identifier in touched:
            require(surfaces[identifier], f"affected entity lacks surviving mention surfaces: {identifier}")
            props = {**node["properties"], "paper_count": count[identifier],
                     "surfaces": dict(surfaces[identifier].most_common(8))}
            name = min(surfaces[identifier], key=lambda n: (-surfaces[identifier][n], n))
            nodes.append({**node, "name": name, "properties": props})
        else:
            nodes.append(node)

    edges = list(paper_edges)
    for edge in layer["edges"]:
        relation, left, right = edge["relation"], edge["source_id"], edge["target_id"]
        if relation in PAPER_EDGES:
            if right in remove_nodes:
                ledger.append({"record_type": relation, "record_id": edge["edge_id"], "paper_id": left,
                               "action": "withhold", "reason": "entity below frozen distinct-paper threshold"})
            continue
        if relation in EXTRACTED_RELATIONS or relation == "RELATED_TO":
            refs = [r for r in edge["evidence_ids"] if r not in rejected]
            wanted = retained_relation(edge, refs, evidence, paper_entities)
            orig = edge["properties"]["support_paper_ids"]
            final = wanted["properties"]["support_paper_ids"] if wanted else []
            if wanted != edge:
                ledger.append({"record_type": relation, "record_id": edge["edge_id"],
                               "action": "rebuild" if wanted else "withhold",
                               "removed_support_paper_ids": sorted(set(orig) - set(final)),
                               "original_support_paper_ids": orig, "retained_support_paper_ids": final})
            if wanted:
                edges.append(wanted)
        else:
            require(relation in {"PART_OF", "MEMBER_OF"}, f"unclassified evidence dependency: {relation}")
            edges.append(edge)

    active_evidence = {ident for e in edges for ident in e["evidence_ids"]}
    require(active_evidence <= evidence.keys() and not rejected & active_evidence,
            "migration produced ineligible or dangling enrichment evidence")
    require(not any(e["source_id"] == e["target_id"] for e in edges) and len(edges) ==
            len({(e["relation"], e["source_id"], e["target_id"]) for e in edges}), "duplicate or loop enrichment edge")
    paper_evidence = {(r["paper_id"], r.get("surface")) for r in evidence.values() if r["id"] in rejected and "surface" in r}
    require({p for p, _ in paper_evidence} == {"paper:aaai:2021:16665", "paper:aaai:2023:26269"}
            and sum(r["record_type"] in PAPER_EDGES and "entity_id" in r for r in ledger) == 4,
            "quarantined extraction inventory differs from independent census")
    return {"nodes": nodes, "edges": edges, "evidence": [r for i, r in evidence.items() if i in active_evidence]}, ledger, text_types


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    require(not args.output.exists(), "enriched candidate output already exists")
    pins = input_pins()
    _, manifest = load_candidates(pins)
    base_manifest = load(args.base / "input-manifest.json")
    require(base_manifest["inputs"] == pins, "base candidate used different inputs")
    base_outputs = {str(args.base / name): h for name, h in base_manifest["output_sha256"].items()}
    verify(base_outputs)
    extra = (TEXTS, E2 / "mentions.jsonl", E2 / "entities.jsonl", E2 / "merge-map.json", LINKS, ORG_FACTS)
    pins.update({str(p): sha256_file(p) for p in extra})
    runtime = execution_receipt(__spec__.name, configs=(QUALITY_CONFIG, ENRICH_CONFIG))
    config = load(ENRICH_CONFIG)
    text_rows = {r["id"]: r["text"] for _, r in json_lines(TEXTS)}
    quarantine = {r["paper_id"] for r in manifest["eligibility"] if not r["eligible"]}
    source_by_paper, anomalies = {}, []
    for _, work in json_lines(WORKS):
        paper, oa = work["paper_id"], work["openalex"] or {}
        text = text_rows[paper]
        title = work["roster"]["title"]
        official = _roster_evidence(work)
        abstract = oa.get("abstract") or ""
        full = f"{title}\n{abstract}".split()
        if text.split() != full:
            require(oa.get("title") and text.split() == f"{oa['title']}\n{abstract}".split(),
                    f"cannot reconcile extraction source text: {paper}")
            anomalies.append({"paper_id": paper, "reason": "eligible provider title differs from official title",
                              "text_sha256": sha256(text.encode()).hexdigest()})
        if paper in quarantine and work["match"]["status"] != "matched" and abstract and text != title:
            anomalies.append({"paper_id": paper, "reason": "historical extraction text included unaccepted work abstract",
                              "text_sha256": sha256(text.encode()).hexdigest()})
        source = oa.get("source") or {}
        source_by_paper[paper] = {"title": title, "official_url": str(official.source_url),
                                "official_locator": official.source_locator, "official_sha256": official.raw_sha256,
                                "work_sha256": source.get("raw_sha256"), "work_locator": source.get("locator"),
                                "original_status": work["match"]["status"]}
    require(source_by_paper.keys() == text_rows.keys(), "incomplete historical extraction text inventory")
    historic = load(ENRICHED)
    frozen_layer, enrichment = split_layers(historic)
    frozen_base = load(BASE)
    require(frozen_layer == frozen_base and historic["base_graph_file_sha256"] == pins[str(BASE)],
            "frozen enrichment does not include the expected frozen base")
    del frozen_layer, frozen_base
    migrated, ledger, text_types = migrate(enrichment, text_rows, source_by_paper, quarantine, config)
    del text_rows, source_by_paper
    base_path = args.base / "graph.json"
    base = load(base_path)
    migrated["node_enrichments"] = historic["node_enrichments"]
    candidate = build_enriched_graph(base, migrated, base_file_sha256=base_outputs[str(base_path)],
                                    enrichment_version=historic["enrichment_version"], schema_version=historic["schema_version"])
    mapped_base, _ = split_layers(candidate)
    require(mapped_base == base, "candidate enrichment not exactly layered on new base")
    del mapped_base
    graph_old_version = historic["graph_version"]
    old_counts = enriched_counts(historic)
    del historic, enrichment
    errors = validate_enriched(candidate, base_validator=frozen_v4_validator(QUALITY_CONFIG))
    errors += check_integrity(candidate, load(ORG_FACTS), config["rules"]["part_of"])
    require(not errors, f"enriched structural validation failed: {errors[:10]}")
    args.output.mkdir()
    graph_path = args.output / "graph.json"
    write_graph(graph_path, candidate)
    write_jsonl(args.output / "quarantine-decisions.jsonl", ledger)
    write_json(args.output / "summary.json", {
        "method": METHOD, "graph_version": candidate["graph_version"], "previous_graph_version": graph_old_version,
        "graph_sha256": sha256_file(graph_path), "base_graph_version": candidate["base_graph_version"],
        "base_graph_file_sha256": candidate["base_graph_file_sha256"], "base_layer_sha256": candidate["base_layer_sha256"],
        "counts": enriched_counts(candidate), "previous_counts": old_counts, "exact_base_layer_equivalence": True,
        "enrichment_evidence_by_kind": dict(sorted(Counter(r["kind"] for r in migrated["evidence"]).items())),
        "validated_extraction_sources": {f"{kind}:{'allowed' if allowed else 'withheld'}": n
                                        for (kind, allowed), n in sorted(text_types.items())},
        "text_provenance_diagnostics": anomalies, "validation": errors,
        "semantic_correctness": "not_measured"})
    verify({**pins, **base_outputs, **runtime["configs_sha256"], **runtime["source_modules_sha256"],
            "uv.lock": runtime["dependency_lock_sha256"]})
    write_json(args.output / "input-manifest.json", {
        "inputs": pins, "execution": runtime, "base_output_sha256": base_manifest["output_sha256"],
        "output_sha256": {p.name: sha256_file(p) for p in sorted(args.output.iterdir())}})
    print(args.output)


if __name__ == "__main__":
    main()
