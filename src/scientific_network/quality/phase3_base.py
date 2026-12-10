"""Materialize and validate the D054 base candidate from accepted observations."""
import argparse
from collections import Counter, defaultdict
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re

from scientific_network.collect.storage import write_json, write_jsonl
from scientific_network.contracts import AffiliationObservation, Edge, EvidenceRecord, GraphArtifact, Node
from scientific_network.graph.materialize import materialize
from scientific_network.graph.schema import edge_id
from scientific_network.graph.validate import graph_counts, validate_graph
from scientific_network.quality.phase1 import json_lines, require
from scientific_network.quality.phase2 import position_key
from scientific_network.quality.phase2_corrective import triple
from scientific_network.quality.phase2_papers import OPENALEX, openalex_position_check
from scientific_network.quality.phase3 import BASE, CORRECTIVE, METHOD, WORKS, input_pins, load, load_candidates, verify
from scientific_network.quality.provenance import execution_receipt, sha256_file
from scientific_network.resolve.release import _roster_evidence, _sha, _work_evidence, authorship_institutions, name_match, short_id
from scientific_network.resolve.release_identity import valid_orcid

ORG_WIKIDATA = Path("data/interim/enrichment-v1/org-wikidata.json")
OFFICIAL_PROPERTIES = {"year", "official_url", "pdf_url", "track", "is_core", "official_author_count", "doi"}


def write_graph(path, graph):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(graph, stream, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        stream.write("\n")


def source_record(source, role, pins, *, excerpt=None):
    path = source.get("path")
    require(path and pins.get(path) == source["sha256"], f"unpinned {role} source: {path}")
    locator = source["locator"]
    identifier = "evidence:phase3:" + _sha(role, source["sha256"], source["url"], locator)[:24]
    return EvidenceRecord(id=identifier, kind="observed", source_url=source["url"],
                          retrieved_at=source["retrieved_at"], raw_sha256=source["sha256"],
                          source_locator=f"{path}#{locator}", excerpt=excerpt)


def candidate_base(old, works, manifest, pins, version):
    eligible = {r["paper_id"] for r in manifest["eligibility"] if r["eligible"]}
    quarantine = works.keys() - eligible
    require(len(eligible) == 13598 and len(quarantine) == 19, "invalid candidate work population")
    edges, observations, ledger = [], [], []
    nodes = {n.id: n for n in old.nodes}
    ev = {r.id: r for r in old.evidence if r.kind != "derived"}
    original_ev_ids = set(ev)
    original_authorship = {}
    old_affiliations = {}
    original_observations = {o.id: o for o in old.affiliation_observations}
    removals = set()
    for decision in manifest["frozen_affiliation_observation_decisions"]:
        observation = original_observations[decision["observation_id"]]
        require([observation.paper_id, observation.researcher_id, observation.organization_id] ==
                decision["original_triple"], "frozen observation decision conflicts with source")
        if decision["action"] == "remove":
            removals.add(observation.id)
        else:
            require(decision["action"] in {"retain", "review"}, "unsupported affiliation action")
    require(len(removals) == 7, "invalid frozen removal count")

    mapping = defaultdict(set)
    work_ids = {}
    rejected_evidence = {}
    for paper, work in works.items():
        oa = work["openalex"]
        if oa and work["match"]["status"] == "matched":
            ids = {short_id(oa["id"]), *(short_id(a["id"]) for a in oa.get("alternates", []))}
            work_ids[paper] = ids
            for work_id in ids:
                mapping[work_id].add(paper)
        if paper in quarantine:
            node = nodes[paper]
            roster = work["roster"]
            official = {key: node.properties[key] for key in OFFICIAL_PROPERTIES}
            require(node.name == roster["title"] and official == {
                "year": work["year"], "official_url": roster["official_url"], "pdf_url": roster["pdf_url"],
                "track": work["track"], "is_core": True, "official_author_count": len(roster["authors"]),
                "doi": work["doi"]}, "frozen official metadata does not match roster")
            require(node.properties.keys() <= OFFICIAL_PROPERTIES | {"openalex_id", "topic_text", "unresolved_author_reason"},
                    f"unclassified dependency in paper properties: {paper}")
            nodes[paper] = node.model_copy(update={"properties": {**official, "topic_text": "title_only",
                                                                 "unresolved_author_reason": "phase3_work_quarantine"}})
            ledger.append({"record_type": "Paper", "record_id": paper, "action": "retain_official_only",
                           "roster_evidence_id": _roster_evidence(work).id, "original_status": work["match"]["status"],
                           "rejected_primary": oa["id"] if oa else None,
                           "rejected_alternates": sorted(a["id"] for a in oa.get("alternates", [])) if oa else [],
                           "rejected_raw_sha256": oa["source"]["raw_sha256"] if oa else None,
                           "rejected_abstract_available": bool(oa and oa.get("abstract")),
                           "original_topic_text": node.properties["topic_text"],
                           "reason": "official roster independent of rejected work match"})
            if oa:
                rejected_evidence[_work_evidence(work).id] = paper

    for edge in old.edges:
        rel, a, b = edge.relation, edge.source_id, edge.target_id
        if edge.evidence_kind == "derived":
            continue
        if rel == "AFFILIATED_WITH":
            old_affiliations[a, b] = edge
            continue
        if rel == "AUTHORED":
            original_authorship[b, a] = edge
            if b in quarantine:
                ledger.append({"record_type": rel, "record_id": edge.edge_id, "paper_id": b, "action": "withhold",
                               "reason": "authorship snapshot work ineligible", "evidence_ids": edge.evidence_ids})
                continue
        elif rel == "CITES":
            source = works[a]
            targets = {short_id(x) for x in source["openalex"]["referenced_works"]}
            supporting_ids = sorted(t for t in targets & work_ids[b] if mapping[t] == {b})
            require(supporting_ids and edge.evidence_ids == [_work_evidence(source).id],
                    f"frozen citation lacks independently reconciled baseline support: {edge.edge_id}")
            eligible_support = [t for t in supporting_ids if a in eligible and b in eligible]
            if not eligible_support:
                ledger.append({"record_type": rel, "record_id": edge.edge_id, "source_id": a, "target_id": b,
                               "action": "withhold", "evidence_ids": edge.evidence_ids,
                               "supporting_referenced_work_ids": supporting_ids,
                               "source_primary": source["openalex"]["id"], "source_work_ids": sorted(work_ids[a]),
                               "target_primary": works[b]["openalex"]["id"], "target_work_ids": sorted(work_ids[b]),
                               "reason": "citing snapshot or cited work identity ineligible"})
                continue
        elif rel == "HAS_TOPIC" and a in quarantine:
            work = works[a]
            source = edge.properties["text_source"]
            require(source in {"title", "abstract"}, "unsupported topic source type")
            refs = []
            for ref in edge.evidence_ids:
                record = ev[ref]
                match = re.search(r";(title|abstract)\[(\d+):(\d+)\]$", record.source_locator)
                text = work["roster"]["title"].strip() if source == "title" else work["openalex"]["abstract"].strip()
                require(match and match[1] == source and text[int(match[2]):int(match[3])] == record.excerpt,
                        f"unverifiable frozen topic span: {ref}")
                official = _roster_evidence(work)
                if source == "title":
                    ev[ref] = record.model_copy(update={"source_url": official.source_url,
                        "retrieved_at": official.retrieved_at, "raw_sha256": official.raw_sha256,
                        "source_locator": official.source_locator + match[0]})
                refs.append({"evidence_id": ref, "original_locator": record.source_locator,
                             "original_sha256": record.raw_sha256, "candidate_locator":
                             ev[ref].source_locator if source == "title" else None})
            ledger.append({"record_type": rel, "record_id": edge.edge_id, "paper_id": a, "source_type": source,
                           "action": "retain" if source == "title" else "withhold", "evidence": refs,
                           "reason": "verified exact official title" if source == "title" else "abstract snapshot ineligible"})
            if source == "abstract":
                continue
        elif rel == "PUBLISHED_IN":
            work = works[a]
            official = _roster_evidence(work)
            require(b == work["venue_id"] and edge.evidence_ids == [official.id]
                    and ev[official.id] == official, "publication evidence disagrees with official roster")
            if a in quarantine:
                ledger.append({"record_type": rel, "record_id": edge.edge_id, "paper_id": a, "action": "retain",
                               "evidence_ids": edge.evidence_ids, "reason": "official proceedings source"})
        require(not rejected_evidence.keys() & set(edge.evidence_ids), "accepted edge references rejected work")
        edges.append(edge.model_copy(update={"graph_version": version}))

    def add_edge(relation, a, b, evidence_ids, properties):
        edges.append(Edge(edge_id=edge_id(relation, a, b), relation=relation, source_id=a, target_id=b,
                          evidence_kind="observed", evidence_ids=evidence_ids, properties=properties,
                          method_version=METHOD, graph_version=version, validation_status="accepted"))

    @lru_cache(maxsize=16)
    def raw(path):
        return load(path)

    @lru_cache(maxsize=64)
    def original_snapshot(paper):
        oa = works[paper]["openalex"]
        source = oa["source"]
        path = OPENALEX / "objects" / source["raw_sha256"]
        require(pins.get(str(path)) == source["raw_sha256"], "missing historical work source pin")
        response = raw(path)
        locator = source["locator"]
        if locator != "$":
            match = re.fullmatch(r"results\[(\d+)\](?:@page\d+)?", locator)
            require(match, f"unrecognized original work locator: {locator}")
            response = response["results"][int(match[1])]
        require(response["id"] == oa["id"] and response["authorships"] == oa["authorships"],
                f"original work record differs: {paper}")
        return response

    supp = defaultdict(set)
    for stage in (Path("data/processed/data-quality-phase2-v1-final"), CORRECTIVE):
        for _, row in json_lines(stage / "supplementary-source-manifest.jsonl"):
            if row["sha256"] and row["status"] == 200 and not row["error"]:
                supp[row["sha256"], row["url"], row["retrieved_at"]].add(
                    str(Path(row["cache"]) / "objects" / row["sha256"]))
    position_map = {(paper, e.properties["byline_position"]): person
                    for (paper, person), e in original_authorship.items() if paper in eligible}
    require(len(position_map) == 50414, "eligible frozen authorship count mismatch")
    recovered_keys = set()
    new_profiles = defaultdict(list)
    new_positions = existing_positions = 0
    for row in manifest["proposed_authorship_observations"]:
        paper, position = key = position_key(row)
        person, provider = row["proposed_researcher_id"], row["proposed_provider_id"]
        index = position - 1
        work = works[paper]
        require(paper in eligible and key not in position_map and person == f"researcher:openalex:{provider}"
                and work["roster"]["authors"][index] == row["official_name"]
                and row["openalex_work_id"] == work["openalex"]["id"]
                and not original_snapshot(paper)["authorships"][index]["author"]["id"], "invalid recovered authorship")
        matching = [x for x in row["external_identifier_evidence"] if x["namespace"] == "openalex"]
        require(len(matching) == 1 and matching[0]["identifier"] == provider, "recovery ID evidence not unique")
        source = matching[0]["source"]
        paths = supp[source["sha256"], source["url"], source["retrieved_at"]]
        require(paths, "missing supplementary source descriptor")
        path = sorted(paths)[0]
        response = raw(Path(path))
        match = re.fullmatch(r"(\$|results\[(\d+)\])\.authorships\[(\d+)\]\.author\.id", source["locator"])
        require(match and int(match[3]) == index, "invalid supplementary author locator")
        fresh = response["results"][int(match[2])] if match[2] else response
        require(openalex_position_check(work, fresh) is None, "supplementary work/byline disagreement")
        author = fresh["authorships"][index]
        profile = author["author"]
        require(short_id(profile["id"]) == provider and author["raw_author_name"] == row["raw_author_name"],
                "supplementary author identity disagreement")
        official = _roster_evidence(work)
        require((str(official.source_url), official.raw_sha256, official.source_locator) ==
                (row["official_source"]["url"], row["official_source"]["sha256"], row["official_source"]["locator"]),
                "supplementary roster provenance disagreement")
        proof = source_record({**source, "path": path}, "author_id", pins)
        ev[proof.id] = proof
        add_edge("AUTHORED", person, paper, [official.id, proof.id], {
            "byline_position": position, "roster_name": row["official_name"],
            "name_match": name_match(row["official_name"], author, True), "recovery": "supplementary_openalex",
        })
        position_map[key] = person
        recovered_keys.add(key)
        if person not in nodes:
            new_positions += 1
            require(row["decision_reason"] == "support_new_openalex_researcher", "new identity lacks new-researcher decision")
            new_profiles[person].append((row["official_name"], proof.id))
        else:
            existing_positions += 1
            require(row["decision_reason"] == "link_existing_researcher", "existing identity reassignment")
    require((len(position_map), len(recovered_keys), existing_positions, new_positions, len(new_profiles)) ==
            (50887, 473, 247, 226, 217), "authorship recovery reconciliation failed")
    for person, names in sorted(new_profiles.items()):
        # Provider ID and official byline are certified. Supplementary profile fields carry no new identity decision.
        name, _ = min(names)
        nodes[person] = Node(id=person, label="Researcher", name=name,
            properties={"resolution_status": "resolved", "identity_method": "openalex_author_id",
                        "openalex_id": person.rsplit(":", 1)[-1]})
    people = set(position_map.values())
    require(len(people) == 32402, "wrong researched population")
    impacted_people = {person for paper, person in original_authorship if paper in quarantine}
    impacted_orgs = {o.organization_id for o in old.affiliation_observations if o.paper_id in quarantine or o.id in removals}
    names, orcids, organization_profiles = defaultdict(set), defaultdict(set), defaultdict(list)
    for paper in sorted(eligible):
        for author in works[paper]["openalex"]["authorships"]:
            profile = author["author"]
            person = f"researcher:openalex:{short_id(profile.get('id'))}"
            if person in impacted_people:
                names[person].update(n for n in (profile.get("display_name"), author.get("raw_author_name")) if n)
                if (orcid := valid_orcid(profile.get("orcid"))) is not None:
                    orcids[person].add(orcid)
            for institute in authorship_institutions(author):
                org = f"organization:{institute['id']}"
                if org in impacted_orgs:
                    organization_profiles[org].append(institute)
    for person in sorted(impacted_people):
        node = nodes[person]
        if person not in people:
            del nodes[person]
            ledger.append({"record_type": "Researcher", "record_id": person, "action": "withhold",
                           "reason": "no eligible authored positions"})
        else:
            properties = node.properties.copy()
            if properties.get("orcid") and properties["orcid"] not in orcids[person]:
                properties.pop("orcid")
            name = node.name if node.name in names[person] else min(names[person], default=properties["openalex_id"])
            if properties != node.properties or name != node.name:
                nodes[person] = node.model_copy(update={"properties": properties, "name": name})
                ledger.append({"record_type": "Researcher", "record_id": person, "action": "prune_profile",
                               "reason": "original profile field lacked eligible work provenance"})
    registry = load(ORG_WIKIDATA)["matches"]
    for org in sorted(impacted_orgs):
        node = nodes[org]
        profiles = organization_profiles[org]
        if not profiles:
            match = registry.get(org, {})
            require(node.properties.get("ror") and
                    match.get("ror") == node.properties["ror"].rsplit("/", 1)[-1] and match.get("label") == node.name,
                    f"isolated organization lacks independent identity evidence: {org}")
            ledger.append({"record_type": "Organization", "record_id": org, "action": "retain_without_affiliation",
                           "reason": "independent ROR-to-Wikidata organization match survives",
                           "source": {"path": str(ORG_WIKIDATA), "sha256": pins[str(ORG_WIKIDATA)],
                                      "locator": f"matches[{org}]", "wikidata_qid": match["qid"]}})
        else:
            for prop in ("ror", "country_code"):
                require(not node.properties.get(prop) or any(r.get(prop) == node.properties[prop] for r in profiles),
                        f"organization metadata lacks eligible {prop} support: {org}")

    by_pair = defaultdict(list)
    raw_strings = {}
    for observation in old.affiliation_observations:
        paper, person, org = observation.paper_id, observation.researcher_id, observation.organization_id
        if paper in quarantine or observation.id in removals:
            ledger.append({"record_type": "affiliation_observation", "record_id": observation.id, "paper_id": paper,
                           "researcher_id": person, "organization_id": org, "action": "withhold",
                           "evidence_ids": observation.evidence_ids, "reason":
                           "work ineligible" if paper in quarantine else "exact superseding frozen observation decision"})
            continue
        observations.append(observation)
        by_pair[person, org].append(observation)
        edge = original_authorship[paper, person]
        source = works[paper]["openalex"]["authorships"][edge.properties["byline_position"] - 1]
        institutions = {f"organization:{i['id']}": i for i in authorship_institutions(source)}
        require(org in institutions and not rejected_evidence.keys() & set(observation.evidence_ids),
                "retained triple lacks eligible aligned source")
        raw_strings[observation.id] = institutions[org]["raw_strings"]
    require(len(observations) == 56236, "retained affiliation count mismatch")
    added_recovered = 0
    for row in manifest["proposed_affiliation_triples"]:
        paper, person, org = triple(row)
        require(row["action"] == "add" and position_map[position_key(row)] == person
                and paper in eligible and nodes[org].label == "Organization"
                and row["openalex_work_id"] == works[paper]["openalex"]["id"]
                and pins.get(row["openalex_source"]["path"]) == row["openalex_source"]["sha256"],
                "affiliation addition cannot resolve its aligned author and organization")
        identifier = "affiliation:" + _sha(person, paper, org)[:24]
        require(identifier not in original_observations and identifier not in raw_strings,
                "duplicate affiliation addition")
        refs, names = set(), []
        for claim in row["evidence"]:
            attribution, identity = claim["attribution"], claim["organization_identity"]
            require(identity["active"] and identity["ror"] == nodes[org].properties["ror"],
                    "publisher affiliation registry disagrees with frozen organization")
            for source, role, excerpt in ((attribution["source"], "publisher_affiliation", attribution["name"]),
                                          (identity["source"], "institution_identity", None)):
                proof = source_record(source, role, pins, excerpt=excerpt)
                ev[proof.id] = proof
                refs.add(proof.id)
            names.append(attribution["name"])
        require(len(refs) >= 2, "missing separate publisher and institution evidence")
        observation = AffiliationObservation(id=identifier, researcher_id=person, paper_id=paper,
                                             organization_id=org, evidence_ids=sorted(refs))
        observations.append(observation)
        by_pair[person, org].append(observation)
        raw_strings[identifier] = names
        added_recovered += position_key(row) in recovered_keys
    require(len(observations) == 56280 and added_recovered == 20 and
            len({o.id for o in observations}) == 56280, "affiliation action reconciliation failed")
    for (person, org), group in sorted(by_pair.items()):
        inputs, strings = {}, {}
        for observation in sorted(group, key=lambda o: o.paper_id):
            inputs.update(dict.fromkeys(observation.evidence_ids))
            strings.update(dict.fromkeys(raw_strings[observation.id]))
        props = {"support_paper_count": len(group), "raw_affiliation_strings": list(strings)[:5]}
        previous = old_affiliations.get((person, org))
        if previous and previous.properties == props and previous.evidence_ids == list(inputs):
            edges.append(previous.model_copy(update={"graph_version": version}))
        else:
            add_edge("AFFILIATED_WITH", person, org, list(inputs), props)

    patches = manifest["proposed_organization_patches"]
    require(Counter(p["new_value"] for p in patches) == {"nonprofit": 4, "government": 1}
            and len({p["organization_id"] for p in patches}) == 5, "unexpected sector actions")
    for patch in patches:
        node = nodes[patch["organization_id"]]
        require(patch["property"] == "sector" and node.properties["sector"] == patch["original_value"] == "unknown",
                "organization patch no longer matches baseline")
        refs = []
        for claim in patch["evidence"]["official_or_direct_registry"]:
            if claim.get("sector") != patch["new_value"] or not (claim["applicable"] and claim["same_entity"] and claim["direct"]):
                continue
            source = claim["source"]
            if "path" not in source:
                candidates = [path for path, h in pins.items() if h == source["sha256"]
                              and str(path).endswith(f"/objects/{h}")]
                require(candidates, "sector source object missing")
                source = {**source, "path": min(candidates)}
            proof = source_record(source, "organization_sector", pins)
            ev[proof.id] = proof
            refs.append(proof.id)
        require(refs, "sector patch lacks direct source support")
        nodes[node.id] = node.model_copy(update={"properties": {**node.properties, "sector": patch["new_value"],
            "sector_original": patch["original_value"], "sector_evidence_ids": sorted(set(refs)),
            "sector_temporal_scope": patch["evidence"]["temporal_scope"]}})
    require(sum(n.label == "Organization" and n.properties["sector"] == "unknown" for n in nodes.values()) == 420,
            "unexpected unknown sector population")
    active = {i for e in edges for i in e.evidence_ids} | {i for o in observations for i in o.evidence_ids}
    active.update(i for n in nodes.values() for i in n.properties.get("sector_evidence_ids", []))
    require(not rejected_evidence.keys() & active and active <= ev.keys(), "unresolved or ineligible base evidence")
    for ref in sorted(original_ev_ids - active):
        record = ev[ref]
        if ref in rejected_evidence:
            ledger.append({"record_type": "evidence", "record_id": ref, "paper_id": rejected_evidence[ref],
                           "action": "withhold", "raw_sha256": record.raw_sha256, "source_locator": record.source_locator,
                           "reason": "rejected work evidence removed"})
    graph = GraphArtifact(graph_version=version, is_synthetic=False, nodes=sorted(nodes.values(), key=lambda n: n.id),
                          edges=edges, evidence=[ev[i] for i in sorted(active)],
                          affiliation_observations=sorted(observations, key=lambda o: o.id))
    return materialize(graph), ledger


def graph_diff(old, new):
    result = {}
    for name, key, kind in (("nodes", "id", "label"), ("edges", "edge_id", "relation"),
                            ("evidence", "id", "kind"), ("affiliation_observations", "id", None)):
        before = {getattr(r, key): r for r in getattr(old, name)}
        after = {getattr(r, key): r for r in getattr(new, name)}
        removed, added, changed, unchanged = Counter(), Counter(), Counter(), Counter()
        for i in before.keys() - after.keys():
            removed[getattr(before[i], kind) if kind else name] += 1
        for i in after.keys() - before.keys():
            added[getattr(after[i], kind) if kind else name] += 1
        for i in before.keys() & after.keys():
            a, b = before[i], after[i]
            if name == "edges":
                a = a.model_copy(update={"graph_version": b.graph_version})
            target = unchanged if a == b else changed
            target[getattr(b, kind) if kind else name] += 1
        result[name] = {k: dict(sorted(v.items())) for k, v in
                        (("removed", removed), ("added", added), ("changed", changed), ("unchanged", unchanged))}
    return result


def reconcile_positions(candidate, quality):
    authored = {(e.target_id, e.properties["byline_position"]): e.source_id
                for e in candidate.edges if e.relation == "AUTHORED"}
    affiliated = defaultdict(set)
    for o in candidate.affiliation_observations:
        affiliated[o.paper_id, o.researcher_id].add(o.organization_id)
    expected_authored, expected_affiliated = {}, {}
    for _, row in json_lines(quality / "projected-position-ledger.jsonl"):
        state = row["scenarios"]["corrected"]
        if person := state["researcher_id"]:
            expected_authored[position_key(row)] = person
            if state["organization_ids"]:
                expected_affiliated[row["paper_id"], person] = set(state["organization_ids"])
    require(authored == expected_authored and affiliated == expected_affiliated,
            "materialized authorships or affiliations differ from projected states")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--quality", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    require(not args.output.exists(), "base candidate output already exists")
    pins = input_pins()
    _, manifest = load_candidates(pins)
    quality_receipt = load(args.quality / "input-manifest.json")
    require(quality_receipt["inputs"] == pins, "candidate projected metrics have different pinned inputs")
    metrics = {str(args.quality / name): h for name, h in quality_receipt["output_sha256"].items()}
    verify(metrics)
    runtime = execution_receipt(__spec__.name)
    version = "release-phase3-candidate-" + hashlib.sha256(json.dumps(
        [pins[str(BASE)], pins[str(CORRECTIVE / "candidate-change-manifest.json")], runtime],
        sort_keys=True).encode()).hexdigest()[:24]
    old = GraphArtifact.model_validate_json(BASE.read_bytes())
    works = {r["paper_id"]: r for _, r in json_lines(WORKS)}
    candidate, ledger = candidate_base(old, works, manifest, pins, version)
    del works
    reconcile_positions(candidate, args.quality)
    errors = validate_graph(candidate, require_derived=True)
    require(not errors, f"base candidate structural validation failed: {errors[:10]}")
    args.output.mkdir()
    graph_path = args.output / "graph.json"
    write_graph(graph_path, candidate.model_dump(mode="json"))
    write_jsonl(args.output / "quarantine-decisions.jsonl", ledger)
    write_json(args.output / "summary.json", {"method": METHOD, "graph_version": version,
         "base_graph_version": old.graph_version, "graph_sha256": sha256_file(graph_path),
         "counts": graph_counts(candidate), "evidence_by_kind": dict(sorted(Counter(r.kind for r in candidate.evidence).items())),
         "affiliation_observations": len(candidate.affiliation_observations),
         "diff": graph_diff(old, candidate), "validation": errors, "semantic_correctness": "not_measured"})
    verify({**pins, **metrics, **runtime["source_modules_sha256"], "uv.lock": runtime["dependency_lock_sha256"]})
    write_json(args.output / "input-manifest.json", {"inputs": pins, "execution": runtime,
        "projected_output_sha256": quality_receipt["output_sha256"],
        "output_sha256": {p.name: sha256_file(p) for p in sorted(args.output.iterdir())}})
    print(args.output)


if __name__ == "__main__":
    main()
