"""Source gates for the versioned Phase 2.1 offline candidate."""

from collections import defaultdict
from functools import lru_cache
import json
from pathlib import Path
import re
import subprocess
import unicodedata
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from scientific_network.collect.openalex_release import normalize_doi
from scientific_network.quality.phase1 import require
from scientific_network.quality.phase2_papers import cite, plain, publisher_byline
from scientific_network.resolve.release import short_id


def text_key(value):
    """Normalize typography in PDF text without accepting approximate names."""
    return plain(unicodedata.normalize("NFKC", value).replace("’", "'"))


def alias_key(value):
    # Diagnostic only. Reordered tokens and punctuation do not establish identity.
    return tuple(sorted(set(re.findall(r"\w+", plain(value).replace("'", ""))) - {"of", "the"}))


def source_ref(root, row, locator):
    return {**cite(row, locator), "path": str(root / "objects" / row["sha256"])}


def organization_ids(authorship):
    return {f"organization:{short_id(i['id'])}": i for i in authorship.get("institutions") or [] if i.get("id")}


def registry(sources, orgs):
    result = {}
    for org_id, org in orgs.items():
        entries = sources.supplement[org_id.removeprefix("organization:")]
        for root, row in entries:
            if row["route"] != "ror_organization":
                continue
            record = json.loads(sources.body(root, row["sha256"]))
            properties = org["properties"]
            countries = {x["geonames_details"]["country_code"] for x in record["locations"]}
            require(record["id"] == properties["ror"] and properties["country_code"] in countries,
                    f"registry disagrees with frozen organization: {org_id}")
            require(org_id not in result, f"multiple registry records: {org_id}")
            result[org_id] = {
                "ror": record["id"], "active": record["status"] == "active",
                "names": sorted({plain(n["value"]) for n in record["names"]}),
                "countries": sorted(countries), "relationships": record["relationships"],
                "source": source_ref(root, row, "$.id, $.status, $.names, $.locations, $.relationships"),
            }
    return result


def affiliation_support(authorship, claims, identities, ror_owners, ambiguity=None):
    """Bind only publisher-attributed fields to independently verified identities."""
    candidates = organization_ids(authorship)
    accepted = defaultdict(list)
    for claim in claims:
        name = plain(claim["name"])
        explicit = claim.get("ror")
        country = claim.get("country")
        possible = set()
        for org, record in candidates.items():
            identity = identities.get(org)
            if not identity or not identity["active"]:
                continue
            ror = identity["ror"]
            if ror_owners.get(ror) != {org} or record.get("ror") != ror:
                continue
            if record.get("country_code") not in identity["countries"]:
                continue
            if explicit:
                if explicit == ror and (not country or country in identity["countries"]):
                    possible.add(org)
                continue
            if name not in identity["names"] or (country and country not in identity["countries"]):
                continue
            competing = {
                other for other, other_source in candidates.items() if other != org
                and alias_key(name) in {alias_key(n) for n in [
                    other_source["display_name"], *identities.get(other, {}).get("names", [])]}
            } | (set((ambiguity or {}).get(name, ())) - {org})
            if all(country and other in identities and country not in identities[other]["countries"]
                   for other in competing):
                possible.add(org)
        if len(possible) == 1:
            org = possible.pop()
            accepted[org].append({"attribution": claim, "organization_identity": identities[org],
                                  "rule": "publisher_explicit_ror" if explicit else "publisher_registry_identity"})
    return dict(accepted)


def landing_doi(body, work):
    soup = BeautifulSoup(body, "html.parser")
    tag = soup.select_one('meta[name="citation_doi"]')
    if tag:
        return normalize_doi(tag.get("content")) == work["doi"]
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            article = json.loads(script.get_text())
        except json.JSONDecodeError:
            continue
        if isinstance(article, dict) and article.get("@type") == "ScholarlyArticle":
            identifier = article.get("identifier")
            if isinstance(identifier, dict) and plain(identifier.get("propertyID")) == "doi":
                return normalize_doi(identifier.get("value")) == work["doi"]
    return False


@lru_cache(maxsize=24)
def first_page(path):
    return text_key(subprocess.check_output(
        ["pdftotext", "-f", "1", "-l", "1", "-layout", str(path), "-"], text=True))


def publisher_claims(work, sources, rule=None):
    """Use first-page author markers when available, ahead of landing-page fields."""
    papers = defaultdict(list)
    official = sources.official(work)
    if rule and "pdf_sha256" in rule:
        matches = [(root, row) for root, row in official if row["sha256"] == rule["pdf_sha256"]
                   and row["route"] in {"aaai_pdf", "ijcai_pdf"}]
        require(len(matches) == 1, "missing or duplicate PDF source")
        root, row = matches[0]
        verified_doi = []
        for landing_root, landing in official:
            if not landing["route"].endswith("_landing") or landing["url"] != work["roster"]["official_url"]:
                continue
            body = sources.body(landing_root, landing["sha256"])
            if not landing_doi(body, work):
                continue
            soup = BeautifulSoup(body, "html.parser")
            pdf_url = row["url"].replace("/article/download/", "/article/view/")
            if any(urljoin(landing["url"], a["href"]) == pdf_url for a in soup.select("a[href]")):
                verified_doi.append(source_ref(landing_root, landing, "DOI metadata and linked publisher PDF"))
        require(verified_doi, f"missing DOI-aligned publisher PDF link: {work['paper_id']}")
        ref = source_ref(root, row, "first page, ordered byline and affiliation markers")
        page = first_page(Path(ref["path"]))
        byline = text_key(rule["byline"])
        require(byline in page and text_key(rule["title"]) in page
                and text_key(rule["title"]) == text_key(work["roster"]["title"])
                and rule["doi"] == work["doi"], f"PDF title, byline or DOI mismatch: {work['paper_id']}")
        require(len(rule["markers"]) == len(work["roster"]["authors"]), "incomplete PDF markers")
        offset = 0
        for position, (name, markers) in enumerate(zip(work["roster"]["authors"], rule["markers"]), 1):
            actual_name = rule.get("pdf_names", {}).get(str(position), name)
            match = re.search(re.escape(text_key(actual_name)), byline[offset:])
            require(match, f"PDF author order mismatch: {work['paper_id']} #{position}")
            offset += match.end()
            if markers:
                require(re.match(r"\s*" + re.escape(",".join(markers)) + r"(?![\d,])", byline[offset:]),
                        f"PDF marker mismatch: {work['paper_id']} #{position}")
            for marker in markers or ["shared"]:
                field = rule["fields"][marker]
                require(text_key(field["text"]) in page, "affiliation field missing in PDF")
                papers[position].append({**field, "source": {**ref, "marker": marker, "official_position": position},
                                         "doi_evidence": verified_doi})
        return dict(papers)

    for root, row in official:
        if row["route"] not in {"aaai_landing", "ijcai_landing", "crossref_work", "crossref_affiliation"}:
            continue
        fields = publisher_byline(sources.body(root, row["sha256"]), row["route"], work)
        for position, (affiliations, _, locator) in enumerate(fields or [], 1):
            for index, affiliation in enumerate(affiliations):
                if isinstance(affiliation, dict) and affiliation.get("name"):
                    papers[position].append({"name": affiliation["name"],
                                             "ror": affiliation.get("id") or affiliation.get("@id"),
                                             "source": source_ref(root, row, f"{locator}; affiliation[{index}]")})
    return dict(papers)


def sector_choice(authoritative, historical):
    """Classify only direct, same-entity, applicable legal/registry evidence."""
    if historical.get("inactive") or historical.get("scope_conflict"):
        return None
    applicable = {source["sector"] for source in authoritative
                  if source.get("direct") and source.get("same_entity") and source.get("applicable")
                  and source.get("sector") in {"academia", "industry", "nonprofit", "government"}}
    return next(iter(applicable)) if len(applicable) == 1 else None
