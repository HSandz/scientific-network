"""Evidence-bound metrics and offline graph candidates for D054."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path

from scientific_network.collect.openalex_release import normalize_doi
from scientific_network.collect.storage import write_json
from scientific_network.quality.phase1 import json_lines, paper_counts, rates, require, write_csv
from scientific_network.quality.phase2 import PHASE1, WORKS, position_key
from scientific_network.quality.phase2_corrective import PHASE2, triple
from scientific_network.quality.provenance import execution_receipt, sha256_file

PROCESSED = Path("data/processed")
CORRECTIVE = PROCESSED / "data-quality-phase2-corrective-v1"
BASE = PROCESSED / "release-graph-v4/graph.json"
ENRICHED = PROCESSED / "enriched-graph-v3/graph.json"
PHASE1_SUCCESSOR = PROCESSED / "data-quality-phase1-provenance-v3"
METHOD = "offline-data-quality-phase3-v1"
SCENARIOS = ("frozen_v4", "phase1", "original_phase2", "corrected")


def load(path):
    return json.loads(path.read_bytes())


def verify(pins):
    for path, expected in pins.items():
        require(sha256_file(Path(path)) == expected, f"pinned input differs: {path}")


def input_pins():
    pins = {}
    for directory, suffix in ((PHASE1, "-replay"), (PHASE2, "-replay"), (CORRECTIVE, "-replay"),
                              (PHASE1_SUCCESSOR, None)):
        manifest_path = directory / "input-manifest.json"
        receipt = load(manifest_path)
        pins[str(manifest_path)] = sha256_file(manifest_path)
        for path, item in receipt["inputs"].items():
            require(path not in pins or pins[path] == item["sha256"], f"conflicting input pins: {path}")
            pins[path] = item["sha256"]
        for name, digest in receipt["output_sha256"].items():
            pins[str(directory / name)] = digest
        if suffix:
            replay = directory.with_name(directory.name + suffix)
            require({p.name for p in replay.iterdir()} == {"input-manifest.json", *receipt["output_sha256"]},
                    f"unexpected replay inventory: {replay}")
            pins.update({str(replay / p.name): h for p, h in
                         [(manifest_path, pins[str(manifest_path)])] +
                         [(directory / n, h) for n, h in receipt["output_sha256"].items()]})
        if directory != PHASE1:
            code = receipt.get("execution", {}).get("source_modules_sha256", receipt.get("code_sha256", {}))
            pins.update(code)
    require(load(PHASE1 / "input-manifest.json")["output_sha256"] ==
            load(PHASE1_SUCCESSOR / "input-manifest.json")["output_sha256"],
            "Phase 1 historical and provenance-successor outputs disagree")
    verify(pins)
    return pins


def load_candidates(pins):
    prior = load(PHASE2 / "candidate-change-manifest.json")
    corrected = load(CORRECTIVE / "candidate-change-manifest.json")
    require(corrected["original_phase2_final_manifest_sha256"] == pins[str(PHASE2 / "candidate-change-manifest.json")]
            and corrected["phase1_input_manifest_sha256"] == prior["phase1_input_manifest_sha256"]
            == pins[str(PHASE1 / "input-manifest.json")], "candidate manifest inheritance differs")
    for key in ("eligibility", "proposed_authorship_observations", "base_graph", "enriched_graph", "proposed_entity_mappings"):
        require(prior[key] == corrected[key], f"candidate inheritance differs: {key}")
    require(not corrected["proposed_entity_mappings"], "unexpected entity mappings")
    return prior, corrected


def position_state(row, matched, researcher, recovered, organizations):
    historical_provider = row["provider_author_id"]
    current_provider = (recovered["proposed_provider_id"] if recovered else historical_provider) if matched else None
    status = "resolved" if researcher else row["v4_identity_status"] if matched else "unresolved"
    require(status in {"resolved", "ambiguous", "unresolved"} and (status == "resolved") == bool(researcher)
            and (not researcher or matched) and (not organizations or researcher), "inconsistent projected position")
    return {
        "matched": matched, "status": status, "researcher_id": researcher,
        "eligible_original_provider_id": historical_provider if matched else None,
        "provider_author_id": current_provider, "recovered_provider_id": recovered["proposed_provider_id"] if recovered else None,
        "source_institution_data": bool(matched and row["source_institution_data"]),
        "supplementary_institution_ids": recovered["institution_ids"] if recovered else [],
        "organization_ids": sorted(organizations),
    }


def tally_position(row, state):
    matched, affiliated = state["matched"], bool(state["organization_ids"])
    provider = bool(state["provider_author_id"])
    historical_provider = bool(state["eligible_original_provider_id"])
    institutions = state["source_institution_data"]
    supplementary = bool(state["supplementary_institution_ids"])
    resolved = state["status"] == "resolved"
    return {
        "official_author_positions": 1, "matched_author_positions": matched,
        "positions_with_provider_author_id": provider, "positions_missing_provider_author_id": not provider,
        "matched_positions_missing_provider_author_id": matched and not provider,
        "positions_with_eligible_original_provider_id": historical_provider,
        "matched_positions_missing_original_provider_author_id": matched and not historical_provider,
        "positions_with_recovered_provider_author_id": bool(state["recovered_provider_id"]),
        "positions_with_paper_raw_orcid": bool(matched and row["paper_raw_orcid"]),
        "positions_with_profile_orcid": bool(matched and row["profile_orcid_observed"]),
        "resolved_authorship_positions": resolved, "ambiguous_positions": state["status"] == "ambiguous",
        "unresolved_positions": state["status"] == "unresolved", "positions_without_resolved_author": not resolved,
        "positions_with_source_institution_data": institutions,
        "positions_with_mapped_institution_ids": bool(matched and row["mapped_v4_organization_ids"]),
        "positions_with_affiliation_triples": affiliated, "affiliation_triples": len(state["organization_ids"]),
        "positions_without_institution_data": not institutions,
        "positions_with_institutions_without_triples": institutions and not affiliated,
        "positions_with_supplementary_institutions": supplementary,
        "positions_with_any_source_institutions_without_triples": (institutions or supplementary) and not affiliated,
        "multi_institution_positions": matched and row["institution_count"] > 1,
        "positions_with_raw_affiliation_strings": matched and row["raw_affiliation_available"],
        "positions_with_duplicate_source_institution_assignments":
            matched and row["duplicate_source_institution_assignment"],
    }


def coverage_view(counts):
    resolved = counts["resolved_authorship_positions"]
    require(resolved + counts["ambiguous_positions"] + counts["unresolved_positions"]
            == counts["official_author_positions"]
            and counts["positions_without_resolved_author"] == counts["official_author_positions"] - resolved
            and counts["positions_with_affiliation_triples"] <= resolved <= counts["matched_author_positions"]
            and sum(counts[k] for k in ("matched_papers", "review_papers", "unmatched_papers"))
            == counts["official_papers"], "coverage conservation failed")
    aff = counts["positions_with_affiliation_triples"]
    return {"counts": dict(counts), "rates": {**rates(counts), "affiliation_coverage_among_authored":
            {"numerator": aff, "denominator": resolved, "rate": aff / resolved if resolved else None}}}


def projections(graph, works, prior, corrected, output):
    eligibility = {r["paper_id"]: r for r in corrected["eligibility"]}
    require(len(eligibility) == len(corrected["eligibility"]) == len(works) == 13617
            and eligibility.keys() == works.keys(), "official paper population mismatch")
    quarantine = {paper for paper, row in eligibility.items() if not row["eligible"]}
    require(len(quarantine) == 19, "unexpected work quarantine size")
    recovered = {position_key(r): r for r in corrected["proposed_authorship_observations"]}
    require(len(recovered) == len(corrected["proposed_authorship_observations"]) == 473, "recovery keys mismatch")

    frozen = {r["id"]: triple(r) for r in graph["affiliation_observations"]}
    require(len(frozen) == len(graph["affiliation_observations"]) == len(set(frozen.values())) == 56273,
            "invalid frozen affiliations")
    decisions = corrected["frozen_affiliation_observation_decisions"]
    require(Counter(d["action"] for d in decisions) == {"remove": 7, "retain": 7, "review": 20}
            and len({d["observation_id"] for d in decisions}) == len(decisions), "unexpected frozen actions")
    for decision in decisions:
        require(frozen[decision["observation_id"]] == tuple(decision["original_triple"]),
                "frozen decision identity mismatch")
    removed = {frozen[d["observation_id"]] for d in decisions if d["action"] == "remove"}
    phase1 = {t for t in frozen.values() if t[0] not in quarantine}
    require(len(phase1) == 56243 and removed <= phase1, "frozen affiliation eligibility mismatch")
    affiliations = (set(frozen.values()), phase1)
    for manifest, expected, removals in ((prior, 29, set()), (corrected, 44, removed)):
        additions = {triple(r) for r in manifest["proposed_affiliation_triples"]}
        require(len(additions) == len(manifest["proposed_affiliation_triples"]) == expected
                and not additions & phase1 and not any(t[0] in quarantine for t in additions),
                "affiliation addition collision or ineligibility")
        affiliations += ((phase1 - removals) | additions,)
    affiliation_indexes = []
    for triples in affiliations:
        by_pair = defaultdict(set)
        for paper, person, org in triples:
            by_pair[paper, person].add(org)
        affiliation_indexes.append(by_pair)

    authored = {(e["target_id"], e["properties"]["byline_position"]): e["source_id"]
                for e in graph["edges"] if e["relation"] == "AUTHORED"}
    require(len(authored) == sum(e["relation"] == "AUTHORED" for e in graph["edges"]) == 50437,
            "duplicate frozen authorship positions")
    scenarios = defaultdict(Counter)
    seen, seen_recoveries = set(), set()
    people = defaultdict(set)
    official_by_venue = {}
    baseline_dois = Counter(normalize_doi(w["openalex"]["doi"]) for w in works.values()
                            if w["match"]["status"] == "matched")
    with (PHASE1 / "paper-matching-report.csv").open() as stream:
        for row in csv.DictReader(stream):
            paper, stratum = row["paper_id"], row["venue_year"]
            work, match = works[paper], eligibility[paper]
            require(paper not in official_by_venue and match["eligible"] == (row["candidate_status"] == "matched")
                    and match["official_doi"] == row["official_doi"] == work["doi"]
                    and row["original_status"] == work["match"]["status"], "paper ledger disagreement")
            official_by_venue[paper] = stratum
            oa = work["openalex"] if work["match"]["status"] == "matched" else None
            for scenario in SCENARIOS:
                original = scenario == "frozen_v4"
                eligible = oa if original or match["eligible"] else None
                scenarios[stratum, scenario].update(paper_counts(
                    row["original_status" if original else "candidate_status"], eligible,
                    {"_doi": work["doi"], "authors": work["roster"]["authors"], "year": work["year"]},
                    json.loads(row["cached_candidates"]),
                    bool(original and eligible and baseline_dois[normalize_doi(eligible["doi"])] > 1)))
    require(official_by_venue.keys() == works.keys(), "incomplete paper ledger")

    with (output / "projected-position-ledger.jsonl").open("x") as stream:
        for _, row in json_lines(PHASE1 / "author-position-quality-ledger.jsonl"):
            paper, n = key = position_key(row)
            work = works[paper]
            byline = work["roster"]["authors"]
            require(key not in seen and 1 <= n <= len(byline) and byline[n - 1] == row["official_author_name"]
                    and row["v4_resolved_researcher_id"] == authored.get(key), "official position mismatch")
            seen.add(key)
            view = {"paper_id": paper, "official_position": n, "venue_year": official_by_venue[paper],
                    "original_provider_author_id": row["provider_author_id"], "scenarios": {}}
            recovery = recovered.get(key)
            if recovery:
                require(not authored.get(key) and not row["provider_author_id"] and paper not in quarantine
                        and recovery["official_name"] == row["official_author_name"], "invalid recovery transition")
                seen_recoveries.add(key)
            for i, scenario in enumerate(SCENARIOS):
                matched = row["baseline_matched"] if i == 0 else paper not in quarantine
                proposal = recovery if i >= 2 else None
                person = proposal["proposed_researcher_id"] if proposal else authored.get(key) if matched else None
                state = position_state(row, matched, person, proposal, affiliation_indexes[i].get((paper, person), ()))
                scenarios[official_by_venue[paper], scenario].update(tally_position(row, state))
                if person:
                    people[scenario].add(person)
                view["scenarios"][scenario] = state
            stream.write(json.dumps(view, sort_keys=True) + "\n")

    require(len(seen) == sum(len(w["roster"]["authors"]) for w in works.values()) == 65507
            and seen_recoveries == recovered.keys(), "missing official or recovered positions")
    totals, strata = defaultdict(Counter), defaultdict(dict)
    for (stratum, scenario), counts in sorted(scenarios.items()):
        totals[scenario].update(counts)
        strata[stratum][scenario] = coverage_view(counts)
    require(len(strata) == 10, "expected ten venue-year strata")
    corpus = {s: coverage_view(totals[s]) for s in SCENARIOS}
    for i, scenario in enumerate(SCENARIOS):
        corpus[scenario]["distinct_researchers_with_authorship"] = len(people[scenario])
        require(totals[scenario]["affiliation_triples"] == len(affiliations[i]), "unbound affiliation observation")
    expected = {"official_author_positions": 65507, "matched_author_positions": 65445,
                "resolved_authorship_positions": 50887, "ambiguous_positions": 8726, "unresolved_positions": 5894,
                "positions_without_resolved_author": 14620, "positions_with_institutions_without_triples": 14988,
                "positions_with_affiliation_triples": 48275, "affiliation_triples": 56280}
    require(all(totals["corrected"][k] == n for k, n in expected.items())
            and len(people["corrected"]) == 32402, f"independent corpus target mismatch: {totals['corrected']}")
    ijcai = strata["IJCAI 2024"]["corrected"]["counts"]
    require((ijcai["resolved_authorship_positions"], ijcai["unresolved_positions"],
             ijcai["positions_without_resolved_author"]) == (2390, 1195, 1490), "IJCAI 2024 target mismatch")

    summary = {"method": METHOD, "semantic_correctness": "not_measured", "corpus": corpus, "venue_year": dict(strata),
               "definitions": {
                   "boundary": "Official byline rows; v4 factual edges and versioned projected actions determine graph coverage.",
                   "identity_status": "Resolved by an accepted authored edge, ambiguous by the eligible frozen ORCID conflict, unresolved otherwise.",
                   "positions_with_provider_author_id": "Eligible original ID or accepted supplementary ID; can include ambiguous positions.",
                   "original_provider_fields": "Phase 1 snapshot retained separately; eligible counts exclude review works.",
                   "orcid_counts": "Eligible original source claims only; no new ORCID assignment implied.",
                   "source_institution_data": "Institution availability from the eligible original work snapshot. Supplementary ID leads are separate.",
                   "positions_with_any_source_institutions_without_triples": "Original or supplementary source has institutions and final graph position has no triple.",
                   "affiliated_positions": "Resolved byline positions with at least one distinct accepted affiliation triple.",
                   "paper_counts": "Phase 1 raw match and candidate check records; rejected matches do not remove official papers.",
                   "rates": "Exact integer numerators and denominators are carried in each rate. Zero denominator yields null.",
               }}
    write_json(output / "quality-summary.json", summary)
    write_csv(output / "venue-year-coverage.csv", [
        {"venue_year": stratum, "scenario": scenario, **view["counts"],
         **{f"{key}_{field}": value for key, parts in view["rates"].items() for field, value in parts.items()}}
        for stratum, scenarios_by_name in sorted(strata.items()) for scenario, view in sorted(scenarios_by_name.items())])
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    pins = input_pins()
    prior, corrected = load_candidates(pins)
    runtime = execution_receipt(__spec__.name)
    graph = load(BASE)
    works = {r["paper_id"]: r for _, r in json_lines(WORKS)}
    args.output.mkdir(parents=False, exist_ok=False)
    projections(graph, works, prior, corrected, args.output)
    verify({**pins, **runtime["source_modules_sha256"], "uv.lock": runtime["dependency_lock_sha256"]})
    write_json(args.output / "input-manifest.json", {"inputs": pins, "execution": runtime, "output_sha256":
               {p.name: sha256_file(p) for p in sorted(args.output.iterdir())}})
    print(args.output)


if __name__ == "__main__":
    main()
