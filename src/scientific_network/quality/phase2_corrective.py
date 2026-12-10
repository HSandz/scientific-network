"""Replay the Phase 2.1 source-bound audit and candidate projection offline."""

import argparse
from collections import Counter, defaultdict
from functools import lru_cache
import json
from pathlib import Path
import re
import subprocess

from bs4 import BeautifulSoup

from scientific_network.collect.openalex_release import normalize_doi
from scientific_network.collect.storage import write_json
from scientific_network.quality.identity_audit import file_hash, unused
from scientific_network.quality.phase1 import json_lines, rates, record_input, require, write_csv
from scientific_network.quality.phase2 import CONFIG as PHASE2_CONFIG
from scientific_network.quality.phase2 import baseline, position_key, validate_proposals, write_artifacts
from scientific_network.quality.phase2_corrective_evidence import (
    affiliation_support, alias_key, organization_ids, publisher_claims, registry, sector_choice, source_ref,
)
from scientific_network.quality.phase2_metadata import wikidata_sources
from scientific_network.quality.phase2_papers import (
    OPENALEX, Sources, affiliation_support as historical_support, cite, openalex_position_check, plain,
    publisher_byline,
)
from scientific_network.quality.provenance import execution_receipt
from scientific_network.resolve.release import short_id


CONFIG = Path("configs/data-quality-phase2-corrective-v1.json")
PHASE2 = Path("data/processed/data-quality-phase2-v1-final")
METHOD = "deterministic-data-quality-phase2-corrective-v1"


def rows(path):
    return [row for _, row in json_lines(path)]


def triple(row):
    return row["paper_id"], row["researcher_id"], row["organization_id"]


def openalex_ref(work, index):
    source = work["openalex"]["source"]
    return {**cite(source, f"{source['locator']}.authorships[{index}]"),
            "path": str(OPENALEX / "objects" / source["raw_sha256"]), "request_id": source["request_id"]}


def corpus_diagnostic(works, raw_work, observations, orgs):
    groups = defaultdict(dict)
    families = []
    for paper, work in works.items():
        if not (work.get("openalex") or {}).get("source"):
            continue
        raw = raw_work(paper)
        for index, authorship in enumerate(raw["authorships"]):
            institutions = organization_ids(authorship)
            mapping = defaultdict(set)
            for item in authorship.get("affiliations") or []:
                name = plain(item.get("raw_affiliation_string"))
                mapping[name].update(f"organization:{short_id(i)}" for i in item.get("institution_ids") or [])
            mapped_ids = set().union(*mapping.values())
            flags = []
            raw_names = {plain(s) for s in authorship.get("raw_affiliation_strings") or []}
            vrain = ("organization:I4210131846" in institutions
                     and any("vrain" in s and "valencian research institute" in s for s in raw_names))
            augsburg = {"organization:I119916105", "organization:I179225836"} <= institutions.keys()
            if vrain or augsburg:
                families.append({"family": "VRAIN / IIIA-CSIC" if vrain else "Augsburg US / DE",
                                 "paper_id": paper, "official_position": index + 1,
                                 "raw_names": sorted(raw_names), "source_institution_ids": sorted(institutions),
                                 "source": openalex_ref(work, index),
                                 "frozen_observations": observations.get((paper, index + 1), [])})
            if mapped_ids and mapped_ids != institutions.keys():
                flags.append("source_institution_id_set_disagreement")
            for org, provider in institutions.items():
                if org in orgs and any(provider.get(k) and orgs[org]["properties"].get(k)
                    and provider[k] != orgs[org]["properties"][k] for k in ("ror", "country_code")):
                    flags.append("source_registry_identifier_or_country_disagreement")
            names = [alias_key(i.get("display_name") or "") for i in institutions.values()]
            if len(set(names)) < len(names):
                flags.append("near_alias_in_same_authorship")
            if any({f"organization:{short_id(i)}" for i in record.get("lineage", [])}
                   & (institutions.keys() - {org}) for org, record in institutions.items()):
                flags.append("parent_and_child_candidates")
            fallback, flags = frozenset(institutions), frozenset(flags)
            for name in mapping.keys() | raw_names:
                if name:
                    groups[name][paper, index + 1] = (mapping.get(name, set()), fallback, flags)

    diagnostics, ambiguous = [], {}
    for name, positions in groups.items():
        mapped_sets = {frozenset(ids) for ids, _, _ in positions.values() if ids}
        ids = set().union(*mapped_sets)
        considered = ids or set().union(*(fallback for _, fallback, _ in positions.values()))
        countries = {orgs[i]["properties"].get("country_code") for i in considered if i in orgs} - {None}
        flags = set().union(*(flags for _, _, flags in positions.values()))
        if len(mapped_sets) > 1:
            flags.add("same_raw_string_different_id_sets")
        if len(considered) > 1:
            flags.add("multiple_institution_ids")
        if len(countries) > 1:
            flags.add("competing_countries")
        if any(other in considered for org in considered if org in orgs
               for other in considered - {org} if other in orgs
               and alias_key(orgs[org]["name"]) == alias_key(orgs[other]["name"])):
            flags.add("near_alias_across_positions")
        if not flags:
            continue
        if len(mapped_sets) > 1 or {"near_alias_in_same_authorship", "near_alias_across_positions"} & flags:
            ambiguous[name] = sorted(considered)
        impacted = sorted({o["id"] for key in positions for o in observations.get(key, [])
                           if o["organization_id"] in considered})
        diagnostics.append({"normalized_raw": name, "flags": sorted(flags), "position_count": len(positions),
                            "paper_count": len({p for p, _ in positions}), "institution_ids": sorted(considered),
                            "countries": sorted(countries), "frozen_observation_count": len(impacted),
                            "frozen_observation_ids": impacted, "example_positions": sorted(positions)[:8]})
    diagnostics.sort(key=lambda x: (-x["frozen_observation_count"], -x["position_count"], x["normalized_raw"]))
    return diagnostics, ambiguous, families


def apply_affiliations(frozen, eligibility, decisions, additions, authorship, organizations):
    """Apply observation-level actions to a projection and check deterministic dependencies."""
    result = {triple(row) for row in frozen.values() if row["paper_id"] in eligibility}
    seen = set()
    for row in decisions:
        key = row["observation_id"]
        require(key not in seen and triple(frozen[key]) == tuple(row["original_triple"]),
                f"duplicate or mismatched frozen observation: {key}")
        seen.add(key)
        if row["action"] in {"retain", "review"}:
            continue
        original = triple(frozen[key])
        require(original in result and row["action"] in {"remove", "replace"}, f"ineligible frozen action: {key}")
        result.remove(original)
        if row["action"] == "replace":
            # A previously materialized correct observation already satisfies the replacement.
            replacement = row["replacement"]
            require(triple(replacement)[:2] == original[:2] and replacement["organization_id"] != original[2]
                    and replacement["organization_id"] in organizations
                    and authorship.get(position_key(replacement)) == original[1]
                    and replacement.get("evidence"), f"invalid replacement: {key}")
            result.add(triple(replacement))
    for row in additions:
        key = triple(row)
        require(key not in result and row["paper_id"] in eligibility and row["organization_id"] in organizations
                and authorship.get(position_key(row)) == row["researcher_id"], f"unsupported affiliation addition: {key}")
        result.add(key)
    return result


def sector_audit(prior, config, sources, orgs, graph):
    ledger, patches = [], []
    wikidata_types, _ = wikidata_sources(sources.inputs)
    for row in prior:
        org_id = row["organization_id"]
        key = org_id.removeprefix("organization:")
        assessment = config[key]
        prior_ror = next(x for x in row["source_metadata"] if x["provider"] == "ror")
        for item in row["source_metadata"]:
            if item["provider"] == "wikidata_p31":
                require(all(wikidata_types[item["qid"]].get(t) == item["source"].get(t) for t in item["types"]),
                        f"historical Wikidata statement could not be reproduced: {key}")
        official = []
        for root, request in sources.supplement[key]:
            if not request["route"].startswith("sector_"):
                continue
            body = sources.body(root, request["sha256"])
            match = next((x for x in assessment.get("evidence", []) if x["url"] == request["url"]), None)
            if match:
                page = plain(BeautifulSoup(body, "html.parser").get_text(" ", strip=True))
                require(all(plain(anchor) in page for anchor in match["anchors"]), f"sector locator mismatch: {key}")
                official.append({**match, "source": source_ref(root, request, match["locator"])})
            else:
                official.append({"source": source_ref(root, request, "page/status check"),
                                 "note": "no directly applicable legal classification established"})
        require(sum("anchors" in x for x in official) == len(assessment.get("evidence", [])), "missing sector evidence")
        roots = [Path(x["cache"]) for x in sources.requests if x["sha256"] == prior_ror["source"]["sha256"]]
        require(len(roots) == 1, f"missing ROR snapshot: {key}")
        ror = json.loads(sources.body(roots[0], prior_ror["source"]["sha256"]))
        require(ror["id"] == orgs[org_id]["properties"]["ror"] == prior_ror["ror"]
                and ror["types"] == prior_ror["types"] and ror["status"] == prior_ror["status"],
                f"ROR identity/status changed: {key}")
        direct_ror = [{"sector": "nonprofit", "direct": True, "same_entity": True, "applicable": True,
                       "source": {**prior_ror["source"], "path": str(roots[0] / "objects" / prior_ror["source"]["sha256"])}}
                      for kind in ror["types"] if kind == "nonprofit"]
        chosen = sector_choice(official + direct_ror, {**assessment, "inactive": ror["status"] != "active"})
        obs = [o for o in graph["affiliation_observations"] if o["organization_id"] == org_id]
        incident = sum(e["relation"] == "COLLABORATED_WITH" and org_id in (e["source_id"], e["target_id"])
                       for e in graph["edges"])
        evidence = {"prior_source_metadata": row["source_metadata"], "official_or_direct_registry": official + direct_ror,
                    "ror_status": ror["status"], "ror_relationships": ror["relationships"],
                    "supplementary_requests": [x for x in sources.requests if x["paper_id"] in {key, key + "_merger"}],
                    "temporal_scope": assessment.get("temporal_scope", "candidate organization metadata at snapshot"),
                    "reason": assessment["reason"]}
        require(orgs[org_id]["properties"]["sector"] == row["original_value"] == "unknown", "stale sector patch")
        ledger.append({"organization_id": org_id, "name": orgs[org_id]["name"], "original_sector": row["original_value"],
                       "phase2_sector": row["new_value"], "candidate_sector": chosen or "unknown",
                       "action": "accept" if chosen == row["new_value"] else "correct" if chosen else "withhold",
                       "frozen_papers": len({o["paper_id"] for o in obs}), "frozen_affiliation_observations": len(obs),
                       "fixed_frozen_incident_collaboration_edges": incident, **evidence})
        if chosen:
            patches.append({"organization_id": org_id, "property": "sector", "original_value": "unknown",
                            "new_value": chosen, "rule_id": "direct_legal_or_registry_sector_v2",
                            "depends_on": f"frozen-organization:{org_id}", "evidence": evidence})
    return ledger, patches


def metrics(positions, summary, graph, orgs, authors, phase2_triples, corrected_triples, old_patches, patches):
    frozen = {triple(row) for row in graph["affiliation_observations"]}
    eligible_papers = {p["paper_id"] for p in positions if p["candidate_matched"]}
    p1 = {t for t in frozen if t[0] in eligible_papers}
    scenarios = {"frozen_v4": frozen, "phase1": p1, "original_phase2": phase2_triples, "corrected": corrected_triples}
    recovered = {position_key(row): row["proposed_researcher_id"] for row in authors}
    collab = [(e["source_id"], e["target_id"]) for e in graph["edges"] if e["relation"] == "COLLABORATED_WITH"]
    corpus, strata = {}, defaultdict(dict)
    frozen_sectors = {key: n["properties"]["sector"] for key, n in orgs.items()}
    venues = {p["paper_id"]: f"{p['venue_id'].split(':')[-1].upper()} {p['year']}" for p in positions}
    for scenario, aff in scenarios.items():
        use_recovery = scenario in {"original_phase2", "corrected"}
        baseline_key = "baseline" if scenario == "frozen_v4" else "candidate"
        authorship = {position_key(p): p["v4_resolved_researcher_id"] for p in positions if
                      (p["v4_authored_edge_exists"] if baseline_key == "baseline" else p["candidate_retains_v4_authorship"])}
        if use_recovery:
            require(not authorship.keys() & recovered.keys(), "duplicate positions in projection")
            authorship.update(recovered)
        affiliated = {(p, r) for p, r, _ in aff}
        by_stratum = defaultdict(Counter)
        for (paper, _), researcher in authorship.items():
            by_stratum[venues[paper]]["resolved_authorship_positions"] += 1
            by_stratum[venues[paper]]["positions_with_affiliation_triples"] += (paper, researcher) in affiliated
        require(sum(x["positions_with_affiliation_triples"] for x in by_stratum.values()) == len(affiliated),
                "projected affiliation has no unique byline position")
        for paper, _, _ in aff:
            by_stratum[venues[paper]]["affiliation_triples"] += 1
        for paper, _ in recovered if use_recovery else ():
            by_stratum[venues[paper]]["recovered"] += 1
        for venue, item in summary["venue_year"].items():
            baseline_counts = item[baseline_key]["counts"]
            count = by_stratum[venue]
            for field in ("resolved_authorship_positions", "positions_with_affiliation_triples"):
                if not use_recovery:
                    require(baseline_counts[field] == count[field], f"baseline count mismatch {venue}: {field}")
            full = {**baseline_counts, **{key: count[key] for key in (
                "resolved_authorship_positions", "positions_with_affiliation_triples", "affiliation_triples")}}
            for key in ("positions_missing_provider_author_id", "matched_positions_missing_provider_author_id"):
                full[key] -= count["recovered"]
            full["positions_with_provider_author_id"] += count["recovered"]
            strata[venue][scenario] = {"counts": full, "rates": rates(full)}
        counts = Counter()
        for st in strata.values():
            counts.update(st[scenario]["counts"])
        cases = old_patches if scenario == "original_phase2" else patches if scenario == "corrected" else []
        sectors = {**frozen_sectors, **{x["organization_id"]: x["new_value"] for x in cases}}
        known = {org for org, sector in sectors.items() if sector != "unknown"}
        corpus[scenario] = {"counts": dict(counts), "rates": rates(counts),
                            "distinct_researchers_with_authorship": len(set(authorship.values())),
                            "organization_sector_counts": dict(Counter(sectors.values())),
                            "affiliation_known_sector": sum(o in known for _, _, o in aff),
                            "fixed_existing_affiliation_known_sector": sum(o in known for _, _, o in frozen),
                            "fixed_existing_affiliation_denominator": len(frozen),
                            "fixed_existing_collaboration_both_known": sum(a in known and b in known for a, b in collab),
                            "fixed_existing_collaboration_denominator": len(collab)}
    return corpus, dict(strata)


def run(config_path, output):
    unused(output)
    require(output.parent.resolve() == Path("data/processed").resolve()
            and output.name.startswith("data-quality-phase2-corrective-"), "use an unused versioned processed directory")
    inputs, _, summary, papers, works, positions, review, graph, orgs, researchers, frozen, sources = baseline(PHASE2_CONFIG)
    record_input(inputs, config_path, "Phase 2.1 configuration")
    config = json.loads(config_path.read_bytes())
    for path, expected in config["input_sha256"].items():
        record_input(inputs, Path(path), "Phase 2.1 pinned input", expected)
    supplementary = Sources(inputs, [Path(x) for x in config["supplementary_caches"]])
    sources.requests.extend(supplementary.requests)
    for key, entries in supplementary.supplement.items():
        sources.supplement[key].extend(entries)

    manifest = json.loads((PHASE2 / "candidate-change-manifest.json").read_bytes())
    eligible = papers.keys() - review
    require(len(manifest["eligibility"]) == len(papers) and all(
        x["eligible"] == (x["paper_id"] in eligible) and x["official_doi"] == papers[x["paper_id"]]["official_doi"]
        and x["phase1_reasons"] == json.loads(papers[x["paper_id"]]["candidate_reasons"])
        for x in manifest["eligibility"]), "Phase 2 final is not aligned with Phase 1 eligibility")
    require(not manifest["proposed_entity_mappings"] and manifest["enriched_graph"] == "enriched-cb371912e308",
            "unexpected enrichment changes")
    prior_authors = manifest["proposed_authorship_observations"]
    old_aff = rows(PHASE2 / "affiliation-candidate-triples.jsonl")
    old_patches = rows(PHASE2 / "organization-metadata-patches.jsonl")
    guard = rows(PHASE2 / "affiliation-recovery-ledger.jsonl")
    validate_proposals(papers, positions, old_aff, prior_authors, orgs, researchers)
    require(len(old_aff) == 29 and len(set(map(position_key, old_aff))) == 26 and len(old_patches) == 17
            and len(guard) == 525 and len(prior_authors) == 473
            and sum(a["decision_reason"] == "link_existing_researcher" for a in prior_authors) == 247
            and len({a["proposed_researcher_id"] for a in prior_authors
                     if a["proposed_researcher_id"] not in researchers}) == 217,
            "wrong Phase 2 final populations")
    require(prior_authors == rows(PHASE2 / "authorship-candidate-observations.jsonl"),
            "Phase 2 final authorship tables disagree")

    @lru_cache(maxsize=20)
    def raw_batch(sha):
        return json.loads(sources.body(OPENALEX, sha))

    @lru_cache(maxsize=48)
    def raw_work(paper):
        oa = works[paper]["openalex"]
        pointer = oa["source"]
        blob = raw_batch(pointer["raw_sha256"])
        locator = pointer["locator"]
        if locator != "$":
            m = re.fullmatch(r"results\[(\d+)\](?:@page\d+)?", locator)
            require(m, f"unsupported frozen work locator: {locator}")
            blob = blob["results"][int(m[1])]
        # Compare with the original provider DOI even on a Phase 1 quarantine paper.
        require(blob["id"] == oa["id"] and normalize_doi(blob.get("doi")) == normalize_doi(oa.get("doi"))
                and blob["authorships"] == oa["authorships"], f"raw authorship source mismatch: {paper}")
        return blob

    @lru_cache(maxsize=256)
    def claims_for(paper):
        return publisher_claims(works[paper], sources, config["paper_checks"].get(paper))

    @lru_cache(maxsize=32)
    def response_digest(sha):
        root = next(Path(r["cache"]) for r in sources.requests if r["sha256"] == sha)
        return json.loads(sources.body(root, sha))

    positions_by_key = {position_key(p): p for p in positions}
    authorship = {position_key(p): p["v4_resolved_researcher_id"] for p in positions
                  if p["candidate_retains_v4_authorship"]}
    for row in prior_authors:
        key = position_key(row)
        paper, position = key
        work = works[paper]
        source = next(x["source"] for x in row["external_identifier_evidence"] if x["namespace"] == "openalex")
        blob = response_digest(source["sha256"])
        if "results" in blob:
            match = re.fullmatch(r"results\[(\d+)\]\.authorships\[(\d+)\]\.author\.id", source["locator"])
            require(match and int(match[2]) == position - 1, "invalid recovered authorship source locator")
            blob = blob["results"][int(match[1])]
        else:
            require(source["locator"] == f"$.authorships[{position - 1}].author.id", "invalid recovered source locator")
        require(openalex_position_check(work, blob) is None
                and short_id(blob["authorships"][position - 1]["author"]["id"]) == row["proposed_provider_id"]
                and not raw_work(paper)["authorships"][position - 1]["author"]["id"], "recovered author source contradiction")
        authorship[key] = row["proposed_researcher_id"]

    v4_by_pair = {(p["paper_id"], p["v4_resolved_researcher_id"]): position_key(p) for p in positions
                  if p["v4_resolved_researcher_id"]}
    observations = defaultdict(list)
    frozen_index = {}
    for row in graph["affiliation_observations"]:
        observations[v4_by_pair[triple(row)[:2]]].append(row)
        frozen_index[row["id"]] = row
    require(len(frozen_index) == len(frozen), "duplicate frozen observation IDs")
    diagnostics, ambiguity, families = corpus_diagnostic(works, raw_work, observations, orgs)
    identities = registry(sources, orgs)
    rors, names = defaultdict(set), defaultdict(set)
    for key, org in orgs.items():
        rors[org["properties"].get("ror")].add(key)
        names[plain(org["name"])].add(key)

    def check_sources(key, locator, anchors):
        refs = []
        for root, request in sources.supplement[key]:
            page = plain(BeautifulSoup(sources.body(root, request["sha256"]), "html.parser").get_text(" ", strip=True))
            if all(plain(a) in page for a in anchors):
                refs.append(source_ref(root, request, locator))
        require(refs, f"missing supporting source: {key}")
        return refs

    context_sources = {key: check_sources(key, **spec) for key, spec in config["context_sources"].items()}
    for org_id, spec in config.get("registry_aliases", {}).items():
        identities[org_id]["names"].append(plain(spec["alias"]))
        identities[org_id]["alias_evidence"] = context_sources[spec["source_key"]]

    def binding(key):
        paper, position = key
        raw = raw_work(paper)["authorships"][position - 1]
        fields = claims_for(paper).get(position, [])
        return fields, affiliation_support(raw, fields, identities, rors, ambiguity)

    def proposal(key, organization_id, evidence, recovered=False):
        paper, position = key
        dependency = "recovered-authorship" if recovered else "frozen-authorship"
        refs = [f"paper-eligible:{paper}", f"{dependency}:{paper}:{position}", f"frozen-organization:{organization_id}"]
        return {"paper_id": paper, "official_position": position, "researcher_id": authorship[key],
                "organization_id": organization_id, "openalex_work_id": raw_work(paper)["id"],
                "openalex_source": openalex_ref(works[paper], position - 1), "evidence": evidence,
                "depends_on": refs, "action": "add"}

    old_ledger, additions = [], {}
    for prior in old_aff:
        key = position_key(prior)
        paper, position = key
        original = prior["organization_id"]
        old_refs = {x["source"]["sha256"]: x for x in prior["publisher_evidence"]}
        original_author = raw_work(paper)["authorships"][position - 1]
        reproduced = []
        for root, request in sources.official(works[paper]):
            if request["sha256"] not in old_refs:
                continue
            fields = publisher_byline(sources.body(root, request["sha256"]), request["route"], works[paper])
            require(fields and fields[position - 1][2] == old_refs[request["sha256"]]["source"]["locator"],
                    f"cannot reproduce original publisher position: {key}")
            support = historical_support(original_author, fields[position - 1][0], orgs, names, rors)
            require(original in support, f"cannot reproduce historical affiliation binding: {key}")
            reproduced.append(request["sha256"])
        require(set(reproduced) == old_refs.keys(), f"incomplete historical affiliation sources: {key}")
        fields, supported = binding(key)
        alternative = config["replacements"].get(original)
        corrected = original if original in supported else alternative if alternative in supported else None
        candidate = proposal(key, corrected, supported[corrected]) if corrected else None
        reason = ("registry_and_position_verified" if corrected == original else
                  "paper_geography_disambiguates_competing_institution" if corrected else
                  config["paper_checks"].get(paper, {}).get("withdrawal_reasons", {}).get(original)
                  or "position_or_organization_identity_insufficient")
        old_ledger.append({"original_proposal": prior, "original_status": "phase2_proposed",
                           "action": "retain" if corrected == original else "replace" if corrected else "withhold",
                           "reason": reason, "proposed_record": candidate,
                           "corrective_attribution": fields, "registry_evidence_original": identities.get(original),
                           "independent_context": config["paper_checks"].get(paper, {}).get("context", []),
                           "context_sources": [ref for c in config["paper_checks"].get(paper, {}).get("context", [])
                                               for ref in context_sources[c]]})
        if candidate:
            additions[triple(candidate)] = candidate

    guard_ledger, lead_ledger = [], []
    for population, ledger in ((guard, guard_ledger), (prior_authors, lead_ledger)):
        recovered = population is prior_authors
        for item in population:
            key = position_key(item)
            paper, position = key
            pos = positions_by_key[key]
            require(paper in eligible, "quarantined paper in candidate scope")
            leads = set(pos["mapped_v4_organization_ids"])
            practical = bool(leads & identities.keys()) and (not recovered or paper in config["paper_checks"])
            fields, verified = binding(key) if practical else ([], {})
            accepted = []
            for org, evidence in sorted(verified.items()):
                rec = proposal(key, org, evidence, recovered)
                if triple(rec) not in frozen:
                    additions.setdefault(triple(rec), rec)
                    accepted.append(org)
            reason = ("verified_paper_position_and_registry" if accepted else
                      "no_openalex_institution_ids" if not pos["institution_ids"] else
                      "no_frozen_organization_mapping" if not leads else
                      "publisher_geography_conflicts_with_frozen_leads" if fields and all(
                          field.get("country") and all(field["country"] != orgs[org]["properties"].get("country_code")
                                                       for org in leads) for field in fields) else
                      "no_certified_position_identity_binding" if practical else "no_bounded_independent_source_route")
            ledger.append({"paper_id": paper, "official_position": position, "official_name": pos["official_author_name"],
                           "source_institution_ids": pos["institution_ids"], "frozen_organization_leads": sorted(leads),
                           "original_openalex_source": openalex_ref(works[paper], position - 1),
                           "checked_independent_binding": practical, "position_attribution": fields,
                           "proposed_organization_ids": accepted, "reason": reason,
                           "original_status": "authorship_proposed" if recovered else item["decision_reason"]})
    require(sum(bool(x["frozen_organization_leads"]) for x in lead_ledger) == 462
            and sum(bool(x["source_institution_ids"]) for x in lead_ledger) == 463, "lead inventory changed")

    corrections = []
    known_cases = config["frozen_checks"]
    for paper, checks in known_cases.items():
        for position in checks["positions"]:
            key = paper, position
            fields, verified = binding(key)
            anatomy = raw_work(paper)["authorships"][position - 1]
            require(all(x in organization_ids(anatomy) for x in checks["organizations"]), "known source case changed")
            relevant = [row for row in observations[key] if row["organization_id"] in checks["organizations"]]
            require({o["organization_id"] for o in relevant} == set(checks["organizations"]), "known frozen case changed")
            correct = checks["retain"]
            require(correct in verified and checks["remove"] not in verified,
                    f"retained counterpart lacks distinct support: {key}")
            for row in relevant:
                org = row["organization_id"]
                action = "remove" if org == checks["remove"] else "retain"
                corrections.append({"observation_id": row["id"], "original_triple": list(triple(row)),
                                    "official_position": position, "action": action,
                                    "reason": checks["reason"] if action == "remove" else "independent_existing_counterpart",
                                    "original_evidence_ids": row["evidence_ids"],
                                    "openalex_source": openalex_ref(works[paper], position - 1),
                                    "position_attribution": fields, "organization_identity": identities[org],
                                    "retained_organization_evidence": verified[correct],
                                    "context_sources": [ref for c in checks.get("context", []) for ref in context_sources[c]]})
    known_ids = {row["observation_id"] for row in corrections}
    impact_review = []
    priority = [g for g in diagnostics if {
        "competing_countries", "source_institution_id_set_disagreement",
        "source_registry_identifier_or_country_disagreement",
    } & set(g["flags"])]
    for group in priority[:config["high_impact_group_limit"]]:
        inspected = []
        for key in map(tuple, group["example_positions"][:2]):
            paper, position = key
            fields = claims_for(paper).get(position, []) if paper in eligible else []
            inspected.append({"paper_id": paper, "official_position": position,
                              "source": openalex_ref(works[paper], position - 1), "attribution_fields": fields,
                              "provider_institutions": list(organization_ids(raw_work(paper)["authorships"][position - 1]).values()),
                              "decision": "review", "reason": "unresolved_group_diagnostic_requires_position_identity"})
            for row in observations.get(key, []):
                if row["id"] in known_ids or row["organization_id"] not in group["institution_ids"]:
                    continue
                known_ids.add(row["id"])
                corrections.append({"observation_id": row["id"], "original_triple": list(triple(row)),
                                    "official_position": position, "action": "review",
                                    "reason": "unresolved_group_diagnostic_requires_position_identity",
                                    "openalex_source": inspected[-1]["source"], "original_evidence_ids": row["evidence_ids"]})
        impact_review.append({**group, "inspected": inspected})

    sector_ledger, patches = sector_audit(old_patches, config["sector_assessments"], sources, orgs, graph)
    additions = sorted(additions.values(), key=triple)
    old_projected = apply_affiliations(frozen_index, eligible, [], old_aff, authorship, orgs)
    corrected = apply_affiliations(frozen_index, eligible, corrections, additions, authorship, orgs)
    corpus, strata = metrics(positions, summary, graph, orgs, prior_authors, old_projected, corrected, old_patches, patches)
    old_summary = json.loads((PHASE2 / "quality-summary.json").read_bytes())
    for name, measure in (("frozen_v4", "baseline"), ("phase1", "candidate"), ("original_phase2", "phase2")):
        require(all(corpus[name]["counts"][key] == value for key, value in old_summary["corpus"][measure]["counts"].items()),
                f"{name} count differs from Phase 2")
    additions_keys = set(map(triple, additions))
    change_summary = {
        "phase2_proposal_decisions": dict(Counter(x["action"] for x in old_ledger)),
        "copy_guard_target_reasons": dict(Counter(x["reason"] for x in guard_ledger)),
        "copy_guard_independent_checks": sum(x["checked_independent_binding"] for x in guard_ledger),
        "new_authorship_lead_reasons": dict(Counter(x["reason"] for x in lead_ledger)),
        "new_authorship_positions_with_affiliation": sum(bool(x["proposed_organization_ids"]) for x in lead_ledger),
        "frozen_observation_decisions": dict(Counter(x["action"] for x in corrections)),
        "sector_decisions": dict(Counter(x["action"] for x in sector_ledger)),
        "new_triples": len(additions),
        "new_triples_for_recovered_authorships": sum(x["depends_on"][1].startswith("recovered-authorship:") for x in additions),
        "old_proposals_absent": len(set(map(triple, old_aff)) - additions_keys),
        "additions_not_in_old_proposals": len(additions_keys - set(map(triple, old_aff))),
        "projected_triples_removed_vs_original_phase2": len(old_projected - corrected),
        "projected_triples_added_vs_original_phase2": len(corrected - old_projected),
        "diagnostic_groups": len(diagnostics),
        "known_family_source_positions": dict(Counter(x["family"] for x in families)),
        "diagnostic_group_flags": dict(Counter(f for g in diagnostics for f in g["flags"])),
        "bounded_high_impact_groups_reviewed": len(impact_review),
    }
    manifest.update(format="phase2-corrective-candidate-change-manifest-v1",
                    proposed_affiliation_triples=additions, proposed_organization_patches=patches,
                    frozen_affiliation_observation_decisions=corrections,
                    original_phase2_final_manifest_sha256=inputs[str(PHASE2 / "candidate-change-manifest.json")]["sha256"])
    manifest["build_contract"].update({
        "frozen_affiliation_actions": "Apply eligible remove/replace actions by frozen observation ID and exact original triple. Retain/review do not mutate.",
        "order_of_operations": ["Phase 1 eligibility", "authorship additions", "eligible frozen affiliation actions",
                                "new affiliation triples", "organization sector patches", "rederive dependent edges"],
        "enrichment": "Carry the unchanged enriched-v3 layer without entity type, identifier or relationship changes",
    })
    write_artifacts(output, {"affiliation-proposal-decisions": old_ledger, "affiliation-candidate-triples": additions,
                             "copy-guard-position-ledger": guard_ledger, "recovered-authorship-affiliation-ledger": lead_ledger,
                             "frozen-affiliation-observation-decisions": corrections, "affiliation-ambiguity-groups": diagnostics,
                             "known-affiliation-family-census": families,
                             "high-impact-group-review": impact_review, "organization-sector-decisions": sector_ledger,
                             "organization-metadata-patches": patches,
                             "supplementary-source-manifest": supplementary.requests},
                    {"candidate-change-manifest": manifest, "quality-summary": {
                        "method": METHOD, "semantic_correctness": "not_measured", "corpus": corpus, "venue_year": strata,
                        "changes": change_summary, "quarantined_papers": sorted(review)}})
    write_csv(output / "venue-year-coverage.csv", [
        {"venue_year": venue, "scenario": name, **row["counts"], **{k: x["rate"] for k, x in row["rates"].items()}}
        for venue, scenarios in strata.items() for name, row in scenarios.items()])
    for path, metadata in inputs.items():
        require(file_hash(path) == metadata["sha256"], f"input changed during offline processing: {path}")
    write_json(output / "input-manifest.json", {
        "method": METHOD, "inputs": dict(sorted(inputs.items())),
        "execution": execution_receipt("scientific_network.quality.phase2_corrective",
                                       configs=[config_path, PHASE2_CONFIG]),
        "pdf_text_runtime": subprocess.check_output(["pdftotext", "-v"], stderr=subprocess.STDOUT, text=True).splitlines()[0],
        "output_sha256": {path.name: file_hash(path) for path in sorted(output.iterdir())}})
    return change_summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=CONFIG)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.config, args.output), sort_keys=True))
