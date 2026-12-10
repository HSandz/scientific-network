"""Deterministic organization and enrichment diagnostics for Phase 2."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

from scientific_network.enrich.quality import type_conflicts
from scientific_network.quality.phase1 import json_lines, record_input, require
from scientific_network.quality.phase2_papers import RAW, cite, plain
from scientific_network.resolve.release import short_id

WIKIDATA = Path("data/interim/enrichment-v1/org-wikidata.json")
HISTORICAL_TYPES = Path("reports/enrichment-v3/type-conflicts.json")
LINKS = Path("data/interim/enrichment-v3/link/links.jsonl")
COUNTRIES = Path("/usr/share/iso-codes/json/iso_3166-1.json")
TYPES = {"Method", "Task", "Dataset"}


def sector_choice(evidence, policy):
    votes_by_source = defaultdict(set)
    for entry in evidence:
        if entry["eligible"]:
            mapping = policy[entry["provider"]]
            votes_by_source[entry["provider"]].update(mapping[plain(value)] for value in entry["types"]
                                                       if plain(value) in mapping)
    votes = set().union(*votes_by_source.values())
    if votes == {"academia"} and votes_by_source["wikidata_p31"] and not (
            votes_by_source["openalex"] or votes_by_source["ror"]):
        return None, "wikidata_education_type_requires_registry_confirmation"
    if len(votes) == 1:
        return next(iter(votes)), "unambiguous_structured_organization_type"
    return None, "conflicting_structured_types" if votes else "no_unambiguous_eligible_sector_type"


def wikidata_sources(inputs):
    root = RAW / "enrichment-v1"
    manifest = root / "fetch-manifest.jsonl"
    record_input(inputs, manifest, "Wikidata request provenance")
    types, identifiers = defaultdict(dict), defaultdict(dict)
    for _, row in json_lines(manifest):
        if row["source"] != "wikidata_sparql":
            continue
        query = row["params"]["query"]
        if "?typeLabel" not in query and "P10283" not in query:
            continue
        sha = row["sha256"]
        require(re.fullmatch(r"[0-9a-f]{64}", sha), "invalid Wikidata object hash")
        path = root / sha[:2] / (sha + ".json")
        record_input(inputs, path, "raw Wikidata SPARQL response", sha)
        bindings = json.loads(path.read_bytes())["results"]["bindings"]
        for i, b in enumerate(bindings):
            qid = short_id(b["item"]["value"])
            source = cite(row, f"results.bindings[{i}]")
            if "typeLabel" in b:
                types[qid].setdefault(b["typeLabel"]["value"], source)
            if "oa" in b:
                identifiers[b["ror"]["value"], qid].setdefault(b["oa"]["value"], source)
    return types, identifiers


def organization_audit(base, orgs, retained, affiliations, works, sources, policy, country_path=COUNTRIES):
    inputs = sources.inputs
    wikidata = json.loads(WIKIDATA.read_bytes())
    matches = wikidata["matches"]
    types, identifier_sources = wikidata_sources(inputs)
    record_input(inputs, country_path, "ISO 3166-1 alpha-2 validation set")
    countries = {r["alpha_2"] for r in json.loads(country_path.read_bytes())["3166-1"]}
    rors, qids = defaultdict(set), defaultdict(set)
    oa_metadata = defaultdict(dict)
    works_path = "data/interim/release-v1/works.jsonl"
    for line, (paper, work) in enumerate(works.items(), 1):
        if work["match"]["status"] != "matched":
            continue
        for i, author in enumerate(work["openalex"]["authorships"]):
            for j, institution in enumerate(author.get("institutions") or []):
                org = "organization:" + (short_id(institution.get("id")) or "")
                if org in orgs:
                    key = (institution.get("type"), institution.get("ror"), institution.get("country_code"))
                    oa_metadata[org].setdefault(key, {"path": works_path, "sha256": inputs[works_path]["sha256"],
                        "locator": f"line {line}.openalex.authorships[{i}].institutions[{j}]", "paper_id": paper})
    supports, original_counts, candidate_counts, incident = defaultdict(set), Counter(), Counter(), Counter()
    for o in base["affiliation_observations"]:
        org = o["organization_id"]
        original_counts[org] += 1
        supports[org].add(o["paper_id"])
        candidate_counts[org] += o["paper_id"] in retained
    for o in affiliations:
        candidate_counts[o["organization_id"]] += 1
    collaboration = [e for e in base["edges"] if e["relation"] == "COLLABORATED_WITH"]
    for e in collaboration:
        incident.update((e["source_id"], e["target_id"]))
    original = {key: n["properties"]["sector"] for key, n in orgs.items()}
    for key, n in orgs.items():
        if ror := n["properties"].get("ror"):
            rors[ror].add(key)
        if wd := matches.get(key):
            qids[wd["qid"]].add(key)
    order = sorted(orgs, key=lambda o: (original[o] != "unknown", -len(supports[o]), -original_counts[o], -incident[o], o))
    decisions, conflicts, patches = [], [], []
    invalid_countries = {key for key, org in orgs.items()
                         if org["properties"].get("country_code") and org["properties"]["country_code"] not in countries}
    for rank, key in enumerate(order, 1):
        n, wd = orgs[key], matches.get(key, {})
        props = n["properties"]
        ror, oa = props.get("ror"), props["openalex_id"]
        qid = wd.get("qid")
        evidence, issues = [], []
        disagreement = bool(wd.get("openalex_ids") and oa not in {short_id(x) for x in wd["openalex_ids"]})
        rd = ror.rsplit("/", 1)[-1] if ror else None
        ror_ok = bool(ror and len(rors[ror]) == 1)
        if not ror_ok:
            issues.append("duplicate_ror" if ror else "missing_ror")
        if qid and len(qids[qid]) > 1:
            issues.append("qid_shared_across_frozen_organizations")
        if qid and rd != wd.get("ror"):
            issues.append("wikidata_ror_disagreement")
        if disagreement:
            issues.append("wikidata_different_institution_id" if any(re.fullmatch(r"[Ii]\d+", short_id(x) or "")
                        for x in wd["openalex_ids"]) else "wikidata_non_institution_openalex_id")
        if key in invalid_countries:
            issues.append("invalid_frozen_country_code")
        for (kind, provider_ror, country), ref in sorted(oa_metadata[key].items(), key=lambda x: str(x[0])):
            evidence.append({"provider": "openalex", "types": [kind] if kind else [], "ror": provider_ror,
                             "country_code": country, "eligible": ror_ok and provider_ror == ror, "source": ref})
        if qid:
            declared = set(wd.get("types", []))
            require(declared <= types[qid].keys(), f"missing Wikidata type provenance: {qid}")
            evidence.append({"provider": "wikidata_p31", "types": sorted(declared), "qid": qid, "ror": wd["ror"],
                             "eligible": ror_ok and rd == wd["ror"] and len(qids[qid]) == 1 and not disagreement,
                             "source": {value: types[qid][value] for value in sorted(declared)}})
        for root, row in sources.supplement[key]:
            if row["route"] != "ror_organization":
                continue
            record = json.loads(sources.body(root, row["sha256"]))
            ror_match = ror_ok and record.get("id") == ror and record.get("status") == "active"
            evidence.append({"provider": "ror", "types": record.get("types", []), "ror": record.get("id"),
                             "status": record.get("status"), "external_ids": record.get("external_ids", []),
                             "locations": record.get("locations", []), "eligible": ror_match,
                             "source": cite(row, "$.types")})
            if not ror_match:
                issues.append("ror_response_inactive_or_identifier_mismatch")
            ror_qids = {value for block in record.get("external_ids", []) if block["type"] == "wikidata"
                        for value in block["all"]}
            if len(ror_qids) > 1:
                issues.append("ror_lists_multiple_wikidata_qids")
            if qid and ror_qids and qid not in ror_qids:
                issues.append("ror_wikidata_qid_disagreement")
        proposal, reason = sector_choice(evidence, policy)
        if props["sector"] == "unknown" and proposal:
            patches.append({"organization_id": key, "property": "sector", "original_value": "unknown",
                            "new_value": proposal, "rule_id": reason, "source_metadata": evidence})
        elif props["sector"] != "unknown":
            if proposal and proposal != props["sector"]:
                issues.append("structured_type_disagrees_with_frozen_sector")
            proposal, reason = None, "classified_frozen_sector_retained" if not issues else "classified_frozen_sector_review"
        if issues:
            locators = identifier_sources[rd, qid]
            require(set(wd.get("openalex_ids", [])) <= locators.keys(), f"missing Wikidata identifier provenance: {qid}")
            conflicts.append({"organization_id": key, "issues": issues, "frozen": props,
                              "wikidata": wd, "source_locators": locators,
                              "ror_evidence": [e for e in evidence if e["provider"] == "ror"],
                              "proposed_crosswalk_change": None})
        decisions.append({"organization_id": key, "priority_rank": rank, "original_sector": props["sector"],
                          "proposed_sector": proposal, "decision_reason": reason, "original_provider": props,
                          "supported_papers": len(supports[key]), "affiliation_observations": original_counts[key],
                          "incident_collaboration_edges": incident[key], "source_metadata": evidence,
                          "identifier_issues": issues})
    after = {**original, **{p["organization_id"]: p["new_value"] for p in patches}}

    def metrics(sectors, observations):
        known = {key for key, value in sectors.items() if value != "unknown"}
        return {"sectors": dict(Counter(sectors.values())), "unknown": len(sectors) - len(known),
                "known": len(known), "organizations": len(sectors),
                "affiliation_observations_with_known_sector": sum(observations[k] for k in known),
                "affiliation_observations": sum(observations.values()),
                "collaborations_with_known_sectors": sum(e["source_id"] in known and e["target_id"] in known
                                                         for e in collaboration),
                "existing_collaboration_edges": len(collaboration)}

    retained_counts = Counter(o["organization_id"] for o in base["affiliation_observations"] if o["paper_id"] in retained)
    disagreement_codes = {"wikidata_non_institution_openalex_id", "wikidata_different_institution_id"}
    before_disagreements = sum(bool(disagreement_codes.intersection(row["issues"])) for row in conflicts)
    require(before_disagreements == 202, "historical OpenAlex/Wikidata discrepancy count changed")
    summary = {"baseline": metrics(original, original_counts), "phase1": metrics(original, retained_counts),
               "phase2": metrics(after, candidate_counts), "organizations_evaluated": len(decisions),
               "unknown_sector_target": sum(v == "unknown" for v in original.values()),
               "reclassified": len(patches),
               "unresolved_classification_conflicts": sum(
                   d["decision_reason"] == "conflicting_structured_types" for d in decisions),
               "unknown_sector_decisions": dict(Counter(d["decision_reason"] for d in decisions if d["original_sector"] == "unknown")),
               "duplicate_ror_ids": {r: sorted(ids) for r, ids in rors.items() if len(ids) > 1},
               "duplicate_qids": {q: sorted(ids) for q, ids in qids.items() if len(ids) > 1},
               "conflicting_ror_to_qid": wikidata["conflicts"],
               "supplementary_ror_wikidata_conflicts": sum(
                   bool({"ror_lists_multiple_wikidata_qids", "ror_wikidata_qid_disagreement"}.intersection(r["issues"]))
                   for r in conflicts),
               "invalid_country_codes": len(invalid_countries),
               "openalex_wikidata_disagreements_before": before_disagreements,
               "openalex_wikidata_disagreements_after": before_disagreements,
               "collaboration_denominator": "existing frozen v4 edges in all columns",
               "temporal_limitation": "Organization types describe the source snapshots, not historical sectors per paper."}
    return decisions, conflicts, patches, summary


def canonical_qid(value):
    m = re.fullmatch(r"(?:https://www\.wikidata\.org/(?:wiki|entity)/)?[Qq]([1-9]\d*)", value or "")
    return f"Q{m[1]}" if m else None


def entity_format_patch(node, link, group_size):
    props = node["properties"]
    value = props.get("wikidata_qid")
    canonical = canonical_qid(value)
    if (group_size == 1 and canonical and value != canonical and node["id"] == f"{node['label'].lower()}:{canonical}"
            and link.get("linked") and link.get("wikibase_item") == canonical
            and link.get("revision_id") == props.get("wikipedia_revision_id") and link.get("revision_id")):
        return {"old": value, "new": canonical, "rule_id": "external_identifier_format_only"}
    return None


def entity_audit(graph, inputs):
    historical = json.loads(HISTORICAL_TYPES.read_bytes())
    current = type_conflicts(graph)
    require(current["conflicts"] == historical["conflicts"] and len(current["conflicts"]) == 63,
            "frozen enrichment conflict inventory differs")
    record_input(inputs, LINKS, "prior entity-link decisions")
    mention_path = Path("data/interim/enrichment-v1/e2/mentions.jsonl")
    record_input(inputs, mention_path, "original extraction mention spans")
    nodes = {n["id"]: n for n in graph["nodes"] if n["label"] in TYPES}
    evidence = {e["id"]: e for e in graph["evidence"]}
    incident, groups, by_qid, link_rows = defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list)
    for line, link in json_lines(LINKS):
        if link.get("linked") and canonical_qid(link.get("wikibase_item")):
            key = (link["id"].split(":", 1)[0], link["wikibase_item"], link.get("revision_id"))
            link_rows[key].append((line, link))
    for node in nodes.values():
        p = node["properties"]
        groups["normalized_key", p["key"]].append(node["id"])
        groups["normalized_name", plain(node["name"])].append(node["id"])
        if q := canonical_qid(p.get("wikidata_qid")):
            by_qid[q].append(node["id"])
            groups["external_id", q].append(node["id"])
    for edge in graph["edges"]:
        for node_id in {edge["source_id"], edge["target_id"]} & nodes.keys():
            incident[node_id].append({"edge_id": edge["edge_id"], "relation": edge["relation"],
                                      "source_id": edge["source_id"], "target_id": edge["target_id"],
                                      "evidence_ids": edge["evidence_ids"]})
    refs = {eid for edges in incident.values() for edge in edges for eid in edge["evidence_ids"]}
    require(refs <= evidence.keys(), "entity evidence reference not resolvable")
    spans = defaultdict(list)
    for eid in sorted(refs):
        row = evidence[eid]
        if {"paper_id", "start", "end", "surface"} <= row.keys():
            spans[row["paper_id"], row["start"], row["end"], row["surface"]].append(eid)
    span_locators = {}
    for line, mention in json_lines(mention_path):
        key = (mention["paper_id"], mention.get("start"), mention.get("end"), mention.get("text"))
        for eid in spans.get(key, []):
            span_locators.setdefault(eid, []).append(line)
    inventory, decisions, mappings = [], [], []
    for (kind, value), ids in sorted(groups.items()):
        if len(ids) < 2:
            continue
        labels = {nodes[k]["label"] for k in ids}
        external = {nodes[k]["properties"].get("wikidata_qid") for k in ids} - {None}
        shared_q = len(external) == 1 and all(nodes[k]["properties"].get("wikidata_qid") in external for k in ids)
        if len(labels) > 1 and (kind == "external_id" or shared_q):
            reason = "shared_assigned_qid_role_nodes_retained"
        elif len(external) > 1:
            reason = "same_surface_distinct_assigned_identifiers"
        else:
            reason = "insufficient_evidence_for_role_or_identity_change"
        inventory.append({"group_kind": kind, "value": value, "types": sorted(labels), "node_ids": sorted(ids),
                          "members": [nodes[k] for k in sorted(ids)], "reason": reason})
        decisions.append({"group_kind": kind, "value": value, "node_ids": sorted(ids), "decision": "retain",
                          "reason": reason, "incident_relationships": {k: incident[k] for k in sorted(ids)},
                          "evidence_spans": {eid: {"record": evidence[eid], "original_mention_lines": span_locators.get(eid, [])}
                                             for eid in sorted({eid for k in ids for e in incident[k] for eid in e["evidence_ids"]})}})
    invalid = 0
    for node in nodes.values():
        p = node["properties"]
        original = p.get("wikidata_qid")
        if not original or re.fullmatch(r"Q[1-9]\d*", original):
            continue
        invalid += 1
        q = canonical_qid(original)
        support = link_rows[node["label"].lower(), q, p.get("wikipedia_revision_id")]
        patch = entity_format_patch(node, support[0][1], len(by_qid[q])) if len(support) == 1 else None
        decision = {"entity_id": node["id"], "role": node["label"], "original_qid": original,
                    "decision": "normalize_format" if patch else "retain",
                    "reason": patch["rule_id"] if patch else "identifier_format_without_unique_source_confirmation",
                    "incident_relationships": incident[node["id"]]}
        decisions.append(decision)
        if patch:
            mappings.append({**decision, **patch, "target_entity_id": node["id"], "source": {
                "path": str(LINKS), "sha256": inputs[str(LINKS)]["sha256"], "line": support[0][0]}})
    duplicates = {label: sum(sum(nodes[k]["label"] == label for k in ids) > 1 for ids in by_qid.values())
                  for label in sorted(TYPES)}
    cross_qids = sum(len({nodes[k]["label"] for k in ids}) > 1 for ids in by_qid.values())
    summary = {"entities_evaluated": len(nodes), "historical_cross_type_key_conflicts": len(current["conflicts"]),
               "duplicate_normalized_key_groups": sum(len(ids) > 1 for (kind, _), ids in groups.items() if kind == "normalized_key"),
               "duplicate_normalized_name_groups": sum(len(ids) > 1 for (kind, _), ids in groups.items() if kind == "normalized_name"),
               "same_type_duplicate_qids_by_type": duplicates, "duplicate_canonical_qid_role_groups": sum(duplicates.values()),
               "cross_type_shared_qids": cross_qids, "invalid_qid_formats": invalid, "format_patches": len(mappings),
               "conflicts_resolved_with_deterministic_evidence": len(mappings),
               "cross_type_keys_retained_with_shared_assigned_qid": sum(
                   d["group_kind"] == "normalized_key" and d["reason"] == "shared_assigned_qid_role_nodes_retained"
                   for d in inventory),
               "legitimate_multi_role_semantics": "not_measured", "unresolved_type_conflicts": len(current["conflicts"]),
               "orphans": sum(not incident[k] for k in nodes), "new_duplicate_relationships": 0,
               "original_evidence_refs_preserved": len(refs), "original_evidence_refs": len(refs),
               "original_extraction_spans_with_exact_mention_match": len(span_locators),
               "original_extraction_spans_examined": sum(map(len, spans.values()))}
    return inventory, decisions, mappings, summary
