"""Position-bound source checks and candidate observations for Phase 2."""
from collections import Counter, defaultdict
from functools import lru_cache
import json
from pathlib import Path
import re
import unicodedata

from bs4 import BeautifulSoup

from scientific_network.collect.openalex_release import normalize_doi, valid_openalex_id
from scientific_network.quality.phase1 import SHA, json_lines, record_input, require
from scientific_network.resolve.release import authorship_institutions, short_id
from scientific_network.resolve.release_identity import valid_orcid

RAW = Path("data/raw")
OPENALEX = RAW / "openalex-release-v1"
CACHE_ROOTS = ("source-cache", "five-year-source-cache-v1", "five-year-source-cache-v7",
               "five-year-source-cache-v8", "identity-recovery-v5-release-v1", "openalex-release-v1")


def plain(value):
    return " ".join(unicodedata.normalize("NFC", value or "").casefold().split())


def aligned(official, supplied):
    names = list(map(plain, official))
    return bool(names and all(names) and len(set(names)) == len(names)
                and names == list(map(plain, supplied)))


class Sources:
    def __init__(self, inputs, supplements):
        self.inputs = inputs
        self.local = defaultdict(list)
        self.supplement = defaultdict(list)
        self.requests = []
        for name in CACHE_ROOTS:
            root = RAW / name
            for path in sorted((root / "requests").glob("*.json")):
                record_input(inputs, path, "historical request descriptor")
                row = json.loads(path.read_bytes())
                if row.get("url") and row.get("status") == 200 and row.get("sha256"):
                    self.local[row["url"]].append((root, row))
        for root in supplements:
            path = root / "requests.jsonl"
            record_input(inputs, path, "supplementary acquisition manifest")
            for _, row in json_lines(path):
                self.requests.append({**row, "cache": str(root)})
                if row["sha256"]:
                    self.body(root, row["sha256"])
                if row["status"] == 200 and not row["error"]:
                    require(row["sha256"], "successful response missing a source object hash")
                    self.supplement[row["paper_id"]].append((root, row))

    @lru_cache(maxsize=24)
    def body(self, root, sha):
        require(isinstance(sha, str) and SHA.fullmatch(sha), "invalid source SHA-256")
        path = root / "objects" / sha
        record_input(self.inputs, path, "source object", sha)
        return path.read_bytes()

    def official(self, work):
        roster = work["roster"]
        local = self.local[roster["official_url"]]
        return [(root, {**row, "route": work["venue_id"].split(":")[-1] + "_landing"}) for root, row in local
                if not row.get("params")] + self.supplement[work["paper_id"]]

    def exact_work(self, work):
        oa = work["openalex"]
        source = oa["source"]
        body = json.loads(self.body(OPENALEX, source["raw_sha256"]))
        locator = source["locator"]
        if locator == "$":
            record = body
        else:
            match = re.fullmatch(r"results\[(\d+)\](?:@page\d+)?", locator)
            require(match, f"unsupported source locator: {locator}")
            record = body["results"][int(match[1])]
        require(record["id"] == oa["id"] and normalize_doi(record["doi"]) == work["doi"]
                and record["authorships"] == oa["authorships"], "work mismatches raw authorship source")
        return record


def cite(row, locator):
    return {"url": row["url"], "retrieved_at": row["retrieved_at"],
            "sha256": row.get("sha256") or row["raw_sha256"], "locator": locator}


def publisher_byline(body, route, work):
    """Validate DOI and full ordered, unique byline before reading position fields."""
    if route.startswith("crossref_"):
        data = json.loads(body)["message"]
        rows = data.get("author", [])
        doi = data.get("DOI")
        names = [" ".join(filter(None, (a.get("given"), a.get("family")))) for a in rows]
        fields = [(a.get("affiliation", []), a.get("ORCID"), f"message.author[{i}]")
                  for i, a in enumerate(rows)]
    elif route in {"aaai_landing", "ijcai_landing"}:
        soup = BeautifulSoup(body, "html.parser")
        doi = soup.select_one('meta[name="citation_doi"]')
        doi = doi.get("content") if doi else None
        if route == "aaai_landing":
            rows = soup.select("section.item.authors ul.authors > li")
            names = [row.select_one(".name").get_text(" ", strip=True) if row.select_one(".name") else "" for row in rows]
            fields = [([{"name": a.get_text(" ", strip=True)} for a in row.select(".affiliation")],
                       None, f"section.item.authors ul.authors > li:nth-child({i + 1})")
                      for i, row in enumerate(rows)]
        else:
            articles = []
            for script in soup.select('script[type="application/ld+json"]'):
                try:
                    data = json.loads(script.get_text())
                except json.JSONDecodeError:
                    continue
                if isinstance(data, dict) and data.get("@type") == "ScholarlyArticle":
                    articles.append(data)
            if len(articles) != 1:
                return None
            article = articles[0]
            identifier = article.get("identifier")
            if isinstance(identifier, dict) and plain(identifier.get("propertyID")) == "doi":
                doi = doi or identifier.get("value")
            rows = article.get("author", [])
            names = [a.get("name") for a in rows]
            fields = []
            for i, a in enumerate(rows):
                affiliations = a.get("affiliation") or []
                if isinstance(affiliations, dict):
                    affiliations = [affiliations]
                fields.append((affiliations, a.get("orcid"), f"ScholarlyArticle.author[{i}]"))
    else:
        return None
    if normalize_doi(doi) != work["doi"] or not aligned(work["roster"]["authors"], names):
        return None
    return fields


def affiliation_support(authorship, affiliations, orgs, names, rors):
    """Bind an explicit whole organization name or unique ROR to an OA authorship field."""
    accepted = {}
    raw_bindings = defaultdict(set)
    for field in authorship.get("affiliations") or []:
        raw_bindings[plain(field.get("raw_affiliation_string"))].update(
            short_id(item) for item in field.get("institution_ids") or [])
    for i, affiliation in enumerate(affiliations):
        if not isinstance(affiliation, dict):
            continue
        name = plain(affiliation.get("name"))
        # A comma may express hierarchy or a geographic qualifier. Keep it intact.
        ror = affiliation.get("id") or affiliation.get("@id")
        for institution in authorship.get("institutions") or []:
            organization_id = "organization:" + (short_id(institution.get("id")) or "")
            org = orgs.get(organization_id)
            if not org:
                continue
            provider_ror, graph_ror = institution.get("ror"), org["properties"].get("ror")
            if provider_ror and graph_ror and provider_ror != graph_ror:
                continue
            explicit_id = bool(ror and ror == provider_ror == graph_ror and rors[ror] == {organization_id})
            explicit_name = (not ror and bool(name) and name == plain(institution.get("display_name"))
                             and names[name] == {organization_id})
            exact_raw = (not ror and bool(name) and raw_bindings[name] == {short_id(institution["id"])})
            if explicit_id or explicit_name or exact_raw:
                rule = ("publisher_author_ror" if explicit_id else "publisher_author_exact_institution"
                        if explicit_name else "publisher_author_exact_raw_single_institution")
                accepted[organization_id] = (i, rule)
    return accepted


def affiliation_recovery(positions, works, orgs, guards, sources, frozen, paper_sources):
    ledger, proposals = [], []
    names, rors = defaultdict(set), defaultdict(set)
    for org in orgs.values():
        names[plain(org["name"])].add(org["id"])
        rors[org["properties"].get("ror")].add(org["id"])
    for p in positions:
        if not (p["candidate_retains_v4_authorship"] and p["institution_ids"]
                and not p["candidate_retains_v4_affiliation"]):
            continue
        paper, i = p["paper_id"], p["official_position"] - 1
        work = works[paper]
        raw = sources.exact_work(work)
        a = raw["authorships"][i]
        source = work["openalex"]["source"]
        pointer = cite(source, f"{source['locator']}.authorships[{i}]")
        institution_ids = {x["id"] for x in authorship_institutions(a)}
        flags = {
            "historical_copy_guard": paper in guards,
            "missing_frozen_organization_mapping": len(p["mapped_v4_organization_ids"]) != len(p["institution_ids"]),
            "missing_raw_affiliation_string": not p["raw_affiliation_available"],
            "duplicate_institution_assignment": p["duplicate_source_institution_assignment"],
            "institution_fields_disagree": institution_ids != set(p["institution_ids"]),
            "multiple_source_institutions": len(p["institution_ids"]) > 1,
            "same_raw_strings_on_all_authors": len({tuple(x.get("raw_affiliation_strings") or [])
                                                     for x in raw["authorships"]}) == 1,
        }
        checked, support = [], {}
        for root, entry in sources.official(work):
            if entry["route"] not in {"aaai_landing", "ijcai_landing", "crossref_affiliation"}:
                continue
            fields = publisher_byline(sources.body(root, entry["sha256"]), entry["route"], work)
            if fields is None:
                checked.append({**cite(entry, "$"), "reason": "unverified_doi_or_byline"})
                continue
            affiliations, _, locator = fields[i]
            pub_source = cite(entry, locator)
            checked.append({**pub_source, "affiliations": affiliations})
            for org, (j, rule) in affiliation_support(a, affiliations, orgs, names, rors).items():
                support.setdefault(org, []).append({"rule_id": rule, "source": pub_source, "affiliation_index": j})
        candidates = []
        for org, proofs in sorted(support.items()):
            key = (paper, p["v4_resolved_researcher_id"], org)
            require(key not in frozen, f"duplicate frozen affiliation: {key}")
            proposal = {"paper_id": key[0], "researcher_id": key[1], "organization_id": key[2],
                        "official_position": i + 1, "openalex_work_id": raw["id"], "publisher_evidence": proofs,
                        "openalex_source": pointer}
            proposals.append(proposal)
            candidates.append(proposal)
        reason = ("explicit_publisher_attribution" if candidates else
                  "publisher_text_without_exact_organization_binding" if any(x.get("affiliations") for x in checked)
                  else "publisher_position_affiliation_unavailable")
        ledger.append({"paper_id": paper, "official_position": i + 1, "official_name": p["official_author_name"],
                       "official_source": paper_sources[paper], "openalex_work_id": raw["id"], "source": pointer,
                       "original_state": {"researcher_id": p["v4_resolved_researcher_id"], "affiliations": []},
                       "institution_ids": p["institution_ids"], "mapped_organization_ids": p["mapped_v4_organization_ids"],
                       "authorship": a, "other_authorships": [{"position": j + 1, "institutions": x.get("institutions"),
                           "raw_affiliation_strings": x.get("raw_affiliation_strings")}
                           for j, x in enumerate(raw["authorships"]) if j != i],
                       "guard_decision": guards.get(paper), "diagnostics": flags, "publisher_evidence": checked,
                       "decision_reason": reason, "proposed_state": candidates})
    keys = {(x["paper_id"], x["researcher_id"], x["organization_id"]) for x in proposals}
    require(len(keys) == len(proposals), "duplicate candidate affiliation triples")
    return ledger, proposals


def id_of(authorship):
    return (authorship.get("author") or {}).get("id")


def openalex_position_check(work, fresh):
    """Use the same DOI and work ID, and require unambiguous full byline alignment."""
    from scientific_network.collect.acquire import name_tokens

    old = work["openalex"]
    if fresh.get("id") != old["id"]:
        return "different_work_version"
    if normalize_doi(fresh.get("doi")) != work["doi"] or fresh.get("publication_year") != work["year"]:
        return "work_doi_or_year_disagreement"
    if plain(fresh.get("title")) != plain(old["title"]):
        return "work_title_disagreement"
    byline = [tuple(sorted(name_tokens(n))) for n in work["roster"]["authors"]]
    author_rows = fresh.get("authorships") or []
    supplied = [tuple(sorted(name_tokens(a.get("raw_author_name") or ""))) for a in author_rows]
    if not all(byline) or len(set(byline)) != len(byline) or byline != supplied:
        return "unaligned_or_ambiguous_byline"
    ids = [id_of(a) for a in author_rows if id_of(a)]
    if any(not valid_openalex_id(a, "A") for a in ids) or len(set(map(short_id, ids))) != len(ids):
        return "invalid_or_duplicate_provider_id"
    if any(id_of(a) and short_id(id_of(a)) != short_id(id_of(b))
           for a, b in zip(old["authorships"], author_rows)):
        return "previous_provider_ids_disagree"
    return None


def openalex_responses(sources, target_dois):
    """Index exact-DOI observations from the historical and supplementary caches."""
    by_doi = defaultdict(list)
    for url, entries in sources.local.items():
        if not url.startswith("https://api.openalex.org/works"):
            continue
        for root, entry in entries:
            blob = json.loads(sources.body(root, entry["sha256"]))
            for i, record in enumerate(blob.get("results", [blob])):
                doi = normalize_doi(record.get("doi"))
                if doi in target_dois:
                    by_doi[doi].append((record, cite(entry, f"results[{i}]" if "results" in blob else "$"), "historical"))
    for paper_entries in sources.supplement.values():
        for root, entry in paper_entries:
            if entry["route"] not in {"openalex_identity", "openalex_identity_batch"}:
                continue
            blob = json.loads(sources.body(root, entry["sha256"]))
            if "results" in blob:
                require(blob["meta"]["count"] == len(blob["results"]), "truncated identity acquisition batch")
            for i, record in enumerate(blob.get("results", [blob])):
                doi = normalize_doi(record.get("doi"))
                if doi in target_dois:
                    by_doi[doi].append((record, cite(entry, f"results[{i}]" if "results" in blob else "$"), entry["route"]))
    return by_doi


def observed_orcids(author):
    profile = author.get("author") or {}
    values = [author.get("raw_orcid"), profile.get("orcid"), *(profile.get("observed_orcids") or [])]
    parsed = {valid_orcid(value) for value in values if value}
    return parsed - {None}, None in parsed


def choose_provider(identifiers, blocked, orcids, malformed, owners, identifier_orcids):
    """Fail closed on provider conflicts and cross-namespace ownership ambiguity."""
    if len(identifiers) != 1:
        return None, "conflicting_position_identifiers" if identifiers else "provider_identifier_unavailable"
    identifier = next(iter(identifiers))
    values = orcids | identifier_orcids.get(identifier, set())
    if identifier in blocked or malformed or len(values) > 1:
        return None, "conflicting_or_malformed_orcid"
    if any(set(owners.get(value, ())) - {identifier} for value in values):
        return None, "orcid_crosswalk_not_unique"
    return identifier, None


def identity_recovery(positions, works, sources, researchers, blocked, paper_sources):
    by_paper = defaultdict(list)
    strata = defaultdict(Counter)
    for p in positions:
        key = f"{p['venue_id']} {p['year']}"
        stats = strata[key]
        stats["positions"] += 1
        stats["matched_positions"] += p["candidate_matched"]
        stats["missing_provider_id_on_matched"] += p["candidate_matched"] and not p["provider_author_id"]
        stats["resolved"] += p["candidate_retains_v4_authorship"]
        stats["affiliated"] += p["candidate_retains_v4_affiliation"]
        if p["venue_id"] == "venue:ijcai" and p["year"] == 2024:
            by_paper[p["paper_id"]].append(p)
    targets = {paper: [p for p in rows if p["candidate_matched"] and not p["provider_author_id"]]
               for paper, rows in by_paper.items()}
    alternatives = openalex_responses(sources, {works[paper]["doi"] for paper, ps in targets.items() if ps})
    identifier_orcids, owners = defaultdict(set), defaultdict(set)
    malformed_ids = set(blocked)
    for w in works.values():
        if w["match"]["status"] != "matched":
            continue
        for a in w["openalex"]["authorships"]:
            identifier = short_id(id_of(a))
            if not identifier:
                continue
            values, malformed = observed_orcids(a)
            if malformed:
                malformed_ids.add(identifier)
            identifier_orcids[identifier].update(values)
            for value in values:
                owners[value].add(identifier)
    eligible_alternatives = {}
    for paper, ps in targets.items():
        if not ps:
            continue
        work = works[paper]
        examined = [(record, ref, route, openalex_position_check(work, record))
                    for record, ref, route in alternatives[work["doi"]]]
        eligible_alternatives[paper] = examined
        for record, _, _, rejection in examined:
            if rejection:
                continue
            for a in record["authorships"]:
                identifier = short_id(id_of(a))
                if not identifier:
                    continue
                values, malformed = observed_orcids(a)
                if malformed:
                    malformed_ids.add(identifier)
                identifier_orcids[identifier].update(values)
                for value in values:
                    owners[value].add(identifier)
    missingness, paper_rows, ledger, observations, conflicts = Counter(), [], [], [], []
    batches, batch_positions, versions, field_shapes = Counter(), Counter(), Counter(), Counter()
    by_track = defaultdict(Counter)
    for paper, ps in sorted(targets.items()):
        work = works[paper]
        oa = work["openalex"] or {}
        source = oa.get("source", {})
        total = len(by_paper[paper])
        if source.get("request_id") and by_paper[paper][0]["candidate_matched"]:
            batch_positions[source["request_id"]] += total
        group = "whole_paper" if len(ps) == total else "partial_paper" if ps else "no_target"
        missingness[group] += 1
        track = by_track[work["track"]]
        track.update({"official_papers": 1, "positions": total, "target_positions": len(ps)})
        paper_rows.append({"paper_id": paper, "track": work["track"], "official_positions": total,
                           "matched": by_paper[paper][0]["candidate_matched"], "missing_positions": len(ps),
                           "pattern": group, "request_id": source.get("request_id"), "work_id": oa.get("id"),
                           "cached_alternates": len(oa.get("alternates", [])), "official_doi": work["doi"]})
        if not ps:
            continue
        raw = sources.exact_work(work)
        batches[source["request_id"]] += len(ps)
        versions[raw.get("type") or "missing"] += len(ps)
        pub = []
        for root, entry in sources.official(work):
            if entry["route"] not in {"crossref_identity", "ijcai_landing"}:
                continue
            fields = publisher_byline(sources.body(root, entry["sha256"]), entry["route"], work)
            if fields:
                pub.append((entry, fields))
        examined = eligible_alternatives[paper]
        for p in ps:
            i = p["official_position"] - 1
            a = raw["authorships"][i]
            require(not id_of(a), "provider ID missing only in local processing")
            pointer = cite(source, f"{source['locator']}.authorships[{i}]")
            field_shapes["null" if "id" in (a.get("author") or {}) else "absent"] += 1
            external = []
            raw_orcid = valid_orcid(a.get("raw_orcid"))
            if raw_orcid and aligned(work["roster"]["authors"], [b.get("raw_author_name") for b in raw["authorships"]]):
                external.append({"namespace": "orcid", "identifier": raw_orcid, "source": pointer})
            for entry, fields in pub:
                _, orcid, locator = fields[i]
                if valid_orcid(orcid):
                    external.append({"namespace": "orcid", "identifier": valid_orcid(orcid),
                                     "source": cite(entry, locator + ".ORCID")})
            checks = []
            ids = set()
            for record, ref, route, rejection in examined:
                check = {"work_id": record.get("id"), "source": ref, "route": route, "rejection": rejection,
                         "updated_date": record.get("updated_date"), "provider_id": None}
                if not rejection:
                    identifier = short_id(id_of(record["authorships"][i]))
                    if identifier:
                        ids.add(identifier)
                        check["provider_id"] = identifier
                        external.append({"namespace": "openalex", "identifier": identifier, "route": route,
                                         "source": {**ref, "locator": f"{ref['locator']}.authorships[{i}].author.id"}})
                checks.append(check)
            orcids = {e["identifier"] for e in external if e["namespace"] == "orcid"}
            identifier, rejection = choose_provider(ids, malformed_ids, orcids, False, owners, identifier_orcids)
            researcher_id = "researcher:openalex:" + identifier if identifier else None
            reason = rejection
            if identifier:
                reason = "link_existing_researcher" if researcher_id in researchers else "support_new_openalex_researcher"
            elif len(orcids) > 1 and not ids:
                reason = "conflicting_position_orcids"
            elif not ids and len(orcids) == 1:
                reason = "paper_specific_orcid_only"
            record = {"paper_id": paper, "official_position": i + 1, "official_name": p["official_author_name"],
                      "official_source": paper_sources[paper], "openalex_work_id": oa["id"], "original_source": pointer,
                      "original_provider_id": None, "original_researcher_id": None,
                      "raw_author_name": a.get("raw_author_name"), "raw_orcid": a.get("raw_orcid"),
                      "source_checks": checks, "external_identifier_evidence": external,
                      "proposed_provider_id": identifier, "proposed_researcher_id": researcher_id, "decision_reason": reason,
                      "institution_ids": p["institution_ids"], "depends_on": f"paper-eligible:{paper}"}
            ledger.append(record)
            if identifier:
                observations.append(record)
            if reason not in {"link_existing_researcher", "support_new_openalex_researcher",
                              "paper_specific_orcid_only", "provider_identifier_unavailable"} or any(
                                  c["rejection"] == "previous_provider_ids_disagree" for c in checks):
                conflicts.append(record)
    diagnostics = {"papers_by_missingness_pattern": dict(missingness),
                   "targets_by_original_request": dict(sorted(batches.items())),
                   "original_request_position_denominators": dict(sorted(batch_positions.items())),
                   "targets_by_selected_work_type": dict(versions),
                   "targets_by_raw_provider_id_field_shape": dict(field_shapes),
                   "by_track": dict(by_track), "comparison_strata": dict(sorted(strata.items())),
                   "targets_with_historical_additional_work_responses": sum(
                       any(source["sha256"] != r["openalex_source"]["raw_sha256"] and route == "historical"
                           for _, source, route in alternatives[r["official_doi"]])
                       for ps in targets.values() for r in ps)}
    return diagnostics, paper_rows, ledger, observations, conflicts
