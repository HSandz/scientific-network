"""Audit and project Phase 2 candidate changes without materializing a graph."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path

from scientific_network.collect.openalex_release import valid_openalex_id
from scientific_network.collect.storage import write_json, write_jsonl
from scientific_network.quality.identity_audit import file_hash
from scientific_network.quality.phase1 import ENRICHED, V4_FREEZE, V4_QUEUE, index_records, json_lines
from scientific_network.quality.phase1 import position_counts, rates, record_input, require, validate_official_position, write_csv
from scientific_network.quality.phase2_papers import Sources, affiliation_recovery, identity_recovery

CONFIG = Path("configs/data-quality-phase2-v1.json")
PHASE1 = Path("data/processed/data-quality-phase1-v2")
WORKS = Path("data/interim/release-v1/works.jsonl")
GUARD = Path("data/processed/release-graph-v1/review-queue.jsonl")


def position_key(row):
    return row["paper_id"], row["official_position"]


def verify_positions(positions, works, papers):
    seen, counts = set(), defaultdict(Counter)
    require(papers.keys() == works.keys(), "Phase 1 paper identities differ from frozen works")
    for p in positions:
        paper, n = position_key(p)
        names = works[paper]["roster"]["authors"]
        retained = papers[paper]["candidate_status"] == "matched"
        validate_official_position(names, n, p["official_author_name"], (paper, n), seen)
        require(p["official_doi"] == works[paper]["doi"]
                and p["candidate_matched"] is retained
                and p["candidate_retains_v4_authorship"] == bool(retained and p["v4_resolved_researcher_id"])
                and p["candidate_retains_v4_affiliation"] == bool(retained and p["v4_affiliation_organization_ids"]),
                f"duplicate, misaligned or ineligible Phase 1 position: {(paper, n)}")
        seen.add((paper, n))
        key = p["venue_id"].removeprefix("venue:").upper() + f" {p['year']}"
        for state in ("baseline", "candidate"):
            counts[key, state].update(position_counts(p, state))
    require(len(seen) == sum(len(w["roster"]["authors"]) for w in works.values()), "incomplete official positions")
    return counts


def baseline(config_path):
    inputs = {}
    record_input(inputs, config_path, "Phase 2 inputs and policy")
    config = json.loads(config_path.read_bytes())
    for path, expected in config["input_sha256"].items():
        record_input(inputs, Path(path), "Phase 2 pinned input", expected)
    old = json.loads((PHASE1 / "input-manifest.json").read_bytes())
    for path, row in old["inputs"].items():
        record_input(inputs, Path(path), row["role"], row["sha256"])
    summary = json.loads((PHASE1 / "quality-summary.json").read_bytes())
    with (PHASE1 / "paper-matching-report.csv").open(encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    papers = {row["paper_id"]: row for row in rows}
    require(len(papers) == len(rows) == 13617, "wrong official paper population")
    review = {paper for paper, row in papers.items() if row["candidate_status"] != "matched"}
    require(len(review) == 19 and review == set(summary["candidate_review_paper_ids"])
            and len(summary["changed_paper_ids"]) == 8 and set(summary["changed_paper_ids"]) <= review,
            "Phase 1 quarantine changed")
    works = {paper: row for paper, (_, row) in index_records(WORKS, "paper_id").items()}
    positions = [row for _, row in json_lines(PHASE1 / "author-position-quality-ledger.jsonl")]
    counts = verify_positions(positions, works, papers)
    require(len(positions) == 65507 and len(counts) == 20, "wrong official position population")
    for (stratum, state), fields in counts.items():
        require(all(summary["venue_year"][stratum][state]["counts"][key] == value for key, value in fields.items()),
                f"Phase 1 summary differs from ledgers: {stratum} {state}")
    freeze = json.loads(V4_FREEZE.read_bytes())
    base = json.loads(Path(freeze["graph_path"]).read_bytes())
    require(base["graph_version"] == "release-d3c788c3114a", "unexpected base graph")
    graph_positions = {(e["target_id"], e["properties"]["byline_position"]): e["source_id"]
                       for e in base["edges"] if e["relation"] == "AUTHORED"}
    require(graph_positions == {position_key(p): p["v4_resolved_researcher_id"] for p in positions
                                if p["v4_resolved_researcher_id"]}, "frozen authorship differs from Phase 1 ledger")
    frozen = {(o["paper_id"], o["researcher_id"], o["organization_id"]) for o in base["affiliation_observations"]}
    ledger_triples = {(p["paper_id"], p["v4_resolved_researcher_id"], org)
                      for p in positions for org in p["v4_affiliation_organization_ids"]}
    require(ledger_triples == frozen and len(frozen) == len(base["affiliation_observations"]),
            "frozen affiliation triples differ from Phase 1 ledger")
    orgs = {n["id"]: n for n in base["nodes"] if n["label"] == "Organization"}
    researchers = {n["id"]: n for n in base["nodes"] if n["label"] == "Researcher"}
    require(len(orgs) == 2047, "wrong frozen organization population")
    sources = Sources(inputs, [Path(path) for path in config["supplementary_caches"]])
    return inputs, config, summary, papers, works, positions, review, base, orgs, researchers, frozen, sources


def audit_papers(papers, works, positions, orgs, researchers, frozen, sources):
    guards = {row["paper_id"]: {**row, "source": {"path": str(GUARD),
                                               "sha256": sources.inputs[str(GUARD)]["sha256"], "line": line}}
              for line, row in json_lines(GUARD) if row["kind"] == "paper_level_affiliation_copy"}
    official = {paper: {"url": r["official_source_url"], "sha256": r["official_source_sha256"],
                        "locator": r["official_source_locator"], "roster_line": int(r["official_roster_line"])}
                for paper, r in papers.items()}
    aff_ledger, aff = affiliation_recovery(positions, works, orgs, guards, sources, frozen, official)
    require(len(aff_ledger) == 525, "changed affiliation target population")
    blocked = {row["author_id"] for _, row in json_lines(V4_QUEUE)}
    diag, missing, id_ledger, authors, id_conflicts = identity_recovery(
        positions, works, sources, researchers, blocked, official)
    require(len(id_ledger) == 1668 and len(missing) == 790, "changed IJCAI 2024 target population")
    return aff_ledger, aff, diag, missing, id_ledger, authors, id_conflicts


def validate_proposals(papers, positions, aff, authors, orgs, researchers):
    by_position = {position_key(p): p for p in positions}
    affiliation_keys, identity_keys = set(), set()
    authored_pairs = {(p["paper_id"], p.get("v4_resolved_researcher_id")) for p in positions
                      if p.get("candidate_retains_v4_authorship")}
    for row in aff:
        key = position_key(row)
        p = by_position.get(key, {})
        triple = row["researcher_id"], row["paper_id"], row["organization_id"]
        require(p.get("candidate_retains_v4_authorship") and papers[key[0]]["candidate_status"] == "matched"
                and not p["candidate_retains_v4_affiliation"] and triple not in affiliation_keys
                and p["v4_resolved_researcher_id"] == triple[0] and triple[2] in orgs
                and triple[2] in p["mapped_v4_organization_ids"] and row.get("publisher_evidence")
                and row.get("openalex_source"), f"unsupported, duplicate or quarantined affiliation: {key}")
        affiliation_keys.add(triple)
    for row in authors:
        key = position_key(row)
        p = by_position.get(key, {})
        identifier = row["proposed_provider_id"]
        researcher = row["proposed_researcher_id"]
        require(p.get("candidate_matched") and papers[key[0]]["candidate_status"] == "matched"
                and not p["provider_author_id"] and not p["candidate_retains_v4_authorship"] and key not in identity_keys
                and valid_openalex_id(identifier, "A") and (key[0], researcher) not in authored_pairs
                and researcher == f"researcher:openalex:{identifier}"
                and (researcher in researchers) == (row["decision_reason"] == "link_existing_researcher")
                and any(e["namespace"] == "openalex" and e["identifier"] == identifier and e.get("source")
                        for e in row["external_identifier_evidence"]), f"unsupported or quarantined identity: {key}")
        identity_keys.add(key)
        authored_pairs.add((key[0], researcher))


def projections(summary, positions, aff, authors):
    from copy import deepcopy

    by_position = {position_key(p): p for p in positions}
    akeys, bkeys = set(map(position_key, aff)), set(map(position_key, authors))
    after = deepcopy(summary["corpus"]["candidate"]["counts"])
    scenarios = {key: deepcopy(item["candidate"]["counts"]) for key, item in summary["venue_year"].items()}
    for keys, metrics in ((akeys, {"positions_with_affiliation_triples": 1}),
                          (bkeys, {"resolved_authorship_positions": 1, "positions_missing_provider_author_id": -1,
                                   "matched_positions_missing_provider_author_id": -1,
                                   "positions_with_provider_author_id": 1})):
        for position in sorted(keys):
            row = by_position[position]
            stratum = row["venue_id"].removeprefix("venue:").upper() + f" {row['year']}"
            for metric, value in metrics.items():
                scenarios[stratum][metric] += value
                after[metric] += value
    published_metrics = ("official_papers", "matched_papers", "review_papers", "accepted_doi_mismatches",
                         "accepted_year_mismatches", "official_author_positions", "matched_author_positions",
                         "resolved_authorship_positions", "positions_missing_provider_author_id",
                         "matched_positions_missing_provider_author_id", "positions_with_affiliation_triples")

    def view(counts):
        return {"counts": {metric: counts[metric] for metric in published_metrics}, "rates": rates(counts)}

    for key in published_metrics:
        require(sum(stratum[key] for stratum in scenarios.values()) == after[key],
                f"projected strata fail to reconcile: {key}")
    corpus = {k: view(summary["corpus"][k]["counts"]) for k in ("baseline", "candidate")}
    strata = {key: {k: view(item[k]["counts"]) for k in ("baseline", "candidate")}
              for key, item in summary["venue_year"].items()}
    for key, counts in scenarios.items():
        strata[key]["phase2"] = view(counts)
    return {**corpus, "phase2": view(after)}, strata


def write_artifacts(output, tables, documents):
    output.mkdir(parents=True)
    for name, rows in tables.items():
        write_jsonl(output / f"{name}.jsonl", rows)
    for name, document in documents.items():
        write_json(output / f"{name}.json", document)


def run(config_path, output):
    from scientific_network.enrich.graph5 import split_layers, validate_enriched
    from scientific_network.quality.identity_audit import unused
    from scientific_network.quality.phase2_metadata import entity_audit, organization_audit
    from scientific_network.quality.provenance import execution_receipt

    unused(output)
    processed = Path("data/processed").resolve()
    require(output.resolve().parent == processed and output.name.startswith("data-quality-phase2-"),
            "use an unused data/processed/data-quality-phase2-* directory")
    inputs, config, summary, papers, works, positions, review, base, orgs, researchers, frozen, sources = baseline(config_path)
    a, aff, diagnosis, by_paper, b, authors, identity_conflicts = audit_papers(
        papers, works, positions, orgs, researchers, frozen, sources)
    org_decisions, org_conflicts, org_patches, org_summary = organization_audit(
        base, orgs, papers.keys() - review, aff, works, sources, config["sector_policy"])
    enriched = json.loads(ENRICHED.read_bytes())
    structural_errors = validate_enriched(enriched)
    # Compare the carried records independently of JSON object key order.
    carried, _ = split_layers(enriched)
    require(not structural_errors and enriched["graph_version"] == "enriched-cb371912e308"
            and enriched["enrichment_version"] == "enrichment-v3" and enriched["base_graph_version"] == base["graph_version"]
            and all(carried[k] == base[k] for k in ("nodes", "edges", "evidence", "affiliation_observations")),
            f"enriched graph structural or ancestry disagreement: {structural_errors[:5]}")
    entity_conflicts, entity_decisions, mappings, entity_summary = entity_audit(enriched, inputs)
    validate_proposals(papers, positions, aff, authors, orgs, researchers)
    require(len({p["organization_id"] for p in org_patches}) == len(org_patches)
            and all(orgs[p["organization_id"]]["properties"][p["property"]] == p["original_value"]
                    and p["source_metadata"] for p in org_patches), "invalid or duplicate organization patch")
    corpus, strata = projections(summary, positions, aff, authors)
    position_by_key = {position_key(p): p for p in positions}
    aff_covered = set(map(position_key, aff))
    author_covered = set(map(position_key, authors))
    require(not aff_covered & author_covered, "overlapping identity and affiliation changes require reconciliation")
    shared = Counter((x["paper_id"], x["organization_id"]) for x in aff)
    per_position = Counter(map(position_key, aff))
    a_summary = {"initial_targets": 525, "investigated": len(a), "objectively_recoverable_positions": len(aff_covered),
                 "positions_with_proposed_changes": len(aff_covered), "positions_still_withheld": len(a) - len(aff_covered),
                 "new_unique_triples": len(aff), "newly_covered_author_positions": len(aff_covered),
                 "positions_with_multiple_verified_organizations": sum(n > 1 for n in per_position.values()),
                 "paper_organization_pairs_explicitly_shared_across_positions": sum(n > 1 for n in shared.values()),
                 "unsupported_candidate_triples": 0, "duplicate_candidate_triples": 0,
                 "reasons": dict(Counter(x["decision_reason"] for x in a)),
                 "diagnostic_flags": {flag: sum(row["diagnostics"][flag] for row in a) for flag in a[0]["diagnostics"]},
                 "projected_coverage_among_resolved": {
                     "numerator": corpus["phase2"]["counts"]["positions_with_affiliation_triples"],
                     "denominator": corpus["phase2"]["counts"]["resolved_authorship_positions"]},
                 "projected_coverage": {k: v for k, v in corpus["phase2"]["rates"].items() if k.startswith("affiliation")},
                 "venue_year_new_coverage": dict(sorted(Counter(
                     f"{position_by_key[key]['venue_id']} {position_by_key[key]['year']}" for key in aff_covered).items()))}
    a_summary["projected_coverage_among_resolved"]["rate"] = (
        a_summary["projected_coverage_among_resolved"]["numerator"] / a_summary["projected_coverage_among_resolved"]["denominator"])
    recovered_any = sum(bool(x["external_identifier_evidence"]) for x in b)
    existing = sum(x["decision_reason"] == "link_existing_researcher" for x in authors)
    b_summary = {"initial_targets": 1668, "investigated": len(b), "positions_with_external_identifier_evidence": recovered_any,
                 "positions_with_accepted_external_identifiers": sum(
                     bool(x["proposed_provider_id"] or x["decision_reason"] == "paper_specific_orcid_only") for x in b),
                 "positions_safely_linked_existing": existing, "positions_supporting_new_identities": len(authors) - existing,
                 "unique_new_researcher_ids": len({x["proposed_researcher_id"] for x in authors
                                                 if x["proposed_researcher_id"] not in researchers}),
                 "remaining_missing_provider_ids": len(b) - len(authors), "conflict_ledger_positions": len(identity_conflicts),
                 "conflicting_identifier_positions": sum(x["decision_reason"] in {
                     "conflicting_position_identifiers", "conflicting_or_malformed_orcid", "orcid_crosswalk_not_unique",
                     "conflicting_position_orcids"} or any(c["rejection"] == "previous_provider_ids_disagree"
                       for c in x["source_checks"]) for x in b),
                 "duplicate_position_count": len(authors) - len(author_covered),
                 "unsupported_identity_assignments": 0,
                 "projected_ijcai2024_authorship": strata["IJCAI 2024"]["phase2"]["rates"]["authorship_coverage"],
                 "projected_overall_authorship": corpus["phase2"]["rates"]["authorship_coverage"],
                 "identity_recoveries_with_existing_source_institution_ids": sum(bool(x["institution_ids"]) for x in authors),
                 "identity_recoveries_with_mapped_affiliation_opportunities": sum(
                     bool(position_by_key[position_key(x)]["mapped_v4_organization_ids"]) for x in authors),
                 "verified_affiliation_improvements_from_identity": 0,
                 "reasons": dict(Counter(x["decision_reason"] for x in b))}
    pilot_requests = [r for r in sources.requests if r["cache"].endswith("-identity-pilot")]
    piloted = {r["paper_id"] for r in pilot_requests if r["paper_id"] in papers}
    pilot_rows = [x for x in b if x["paper_id"] in piloted]
    b_summary["supplementary_pilot"] = {"papers": len(piloted), "target_positions": len(pilot_rows),
        "requests": len(pilot_requests), "usable_status_200": sum(r["status"] == 200 for r in pilot_requests),
        "positions_with_paper_specific_orcid": sum(any(e["namespace"] == "orcid" for e in x["external_identifier_evidence"])
                                                 for x in pilot_rows),
        "positions_with_pilot_openalex_identifier": sum(any(e.get("route") == "openalex_identity"
                                 for e in x["external_identifier_evidence"]) for x in pilot_rows),
        "objectively_recoverable_from_pilot_openalex": sum(bool(x["proposed_provider_id"] and any(
            e.get("route") == "openalex_identity" for e in x["external_identifier_evidence"])) for x in pilot_rows)}
    tables = {"affiliation-recovery-ledger": a, "affiliation-candidate-triples": aff, "author-id-recovery-ledger": b,
              "authorship-candidate-observations": authors, "identity-conflict-ledger": identity_conflicts,
              "organization-sector-decisions": org_decisions, "organization-identifier-conflicts": org_conflicts,
              "organization-metadata-patches": org_patches, "entity-conflict-inventory": entity_conflicts,
              "entity-normalization-decisions": entity_decisions, "entity-candidate-mapping": mappings}
    eligibility = [{"paper_id": paper, "decision_id": f"paper-eligible:{paper}",
                    "eligible": row["candidate_status"] == "matched", "phase1_status": row["candidate_status"],
                    "phase1_reasons": json.loads(row["candidate_reasons"]), "official_doi": row["official_doi"],
                    "openalex_work_id": row["evaluated_work_id"] or None,
                    "phase1_openalex_source": {"sha256": row["raw_sha256"], "request_id": row["request_id"],
                                              "locator": row["raw_locator"]} if row["raw_sha256"] else None}
                   for paper, row in sorted(papers.items())]
    manifest = {
        "format": "phase2-candidate-change-manifest-v1",
        "purpose": "offline candidate projection, no graph version assigned",
        "base_graph": base["graph_version"], "enriched_graph": enriched["graph_version"],
        "phase1_input_manifest_sha256": inputs[str(PHASE1 / "input-manifest.json")]["sha256"],
        "source_provenance": "input-manifest.json",
        "eligibility": eligibility,
        "proposed_authorship_observations": authors,
        "proposed_affiliation_triples": [{**x, "depends_on": [f"paper-eligible:{x['paper_id']}",
              f"frozen-authorship:{x['paper_id']}:{x['official_position']}", f"frozen-organization:{x['organization_id']}"]} for x in aff],
        "proposed_organization_patches": [{**x, "depends_on": f"frozen-organization:{x['organization_id']}"} for x in org_patches],
        "proposed_entity_mappings": [{**x, "depends_on": f"enriched-entity:{x['entity_id']}"} for x in mappings],
        "build_contract": {"eligibility_filters_work_dependent_records_only": True,
            "keep_official_paper_and_byline_denominators": True,
            "record_granularity": ["paper-byline position", "paper/researcher/organization"],
            "authorship_support_new_researcher_rule": "Create at most one node per supported new OpenAlex researcher ID",
            "derived_edges": "A future builder must rederive dependent edges from accepted eligible observations",
            "entity_role_and_relationship_types_preserved": True,
            "unverified_affiliation_opportunities_are_excluded": True},
    }
    acquisition = Counter((x["route"], x["status"], x["error"]) for x in sources.requests)
    aggregate = {"method": config["method"], "corpus": corpus, "venue_year": strata, "affiliation": a_summary,
                 "identity": b_summary, "organization": org_summary, "entity": entity_summary,
                 "quarantined_papers": len(review), "semantic_correctness": "not_measured",
                 "acquisition": [{"route": route, "status": status, "error": error, "count": count}
                                 for (route, status, error), count in sorted(acquisition.items(), key=lambda x: str(x[0]))]}
    write_artifacts(output, tables, {
        "affiliation-recovery-summary": a_summary, "ijcai2024-missingness-analysis": diagnosis,
        "author-id-recovery-summary": b_summary, "organization-sector-mapping-policy": config["sector_policy"],
        "organization-quality-summary": org_summary, "entity-normalization-summary": entity_summary,
        "candidate-change-manifest": manifest, "quality-summary": aggregate})
    write_csv(output / "ijcai2024-missingness-by-paper.csv", by_paper)
    write_csv(output / "affiliation-unresolved.csv", [{"paper_id": x["paper_id"], "official_position": x["official_position"],
              "reason": x["decision_reason"], "institution_ids": x["institution_ids"], "source": x["source"]}
              for x in a if not x["proposed_state"]])
    write_csv(output / "venue-year-coverage.csv", [{"venue_year": key, "scenario": scenario, **data["counts"],
              **{rate: row["rate"] for rate, row in data["rates"].items()}}
              for key, st in strata.items() for scenario, data in st.items()])
    write_jsonl(output / "supplementary-source-manifest.jsonl", sources.requests)
    for path, metadata in inputs.items():
        require(file_hash(path) == metadata["sha256"], f"input changed during candidate generation: {path}")
    write_json(output / "input-manifest.json", {
        "inputs": dict(sorted(inputs.items())),
        "execution": execution_receipt("scientific_network.quality.phase2", "scientific_network.quality.phase2_acquire",
                                       configs=[config_path, *map(Path, json.loads(V4_FREEZE.read_bytes())["config_hashes"])]),
        "output_sha256": {path.name: file_hash(path) for path in sorted(output.iterdir())}})
    return aggregate


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=CONFIG)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.config, args.output)
    print(json.dumps({"affiliations": result["affiliation"]["new_unique_triples"],
                      "authorships": result["identity"]["investigated"] - result["identity"]["remaining_missing_provider_ids"],
                      "organizations": result["organization"]["reclassified"],
                      "entity_patches": result["entity"]["format_patches"]}))
