"""Replay release matching and audit official author positions using frozen local files."""

import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import re

from scientific_network.collect import openalex_release as release
from scientific_network.collect.storage import digest, read_config, write_json
from scientific_network.contracts import GraphArtifact
from scientific_network.graph.validate import validate_graph
from scientific_network.quality.identity_audit import file_hash, unused
from scientific_network.quality.provenance import execution_receipt
from scientific_network.resolve.release import name_match, short_id

METHOD = "deterministic-data-quality-v1"
CONFIG = Path("configs/release-v1.yaml")
V4_FREEZE = Path("reports/release-v4/content-freeze-v4.json")
V4_QUEUE = Path("data/processed/release-graph-v4/review-queue.jsonl")
ENRICHED_SUMMARY = Path("reports/enrichment-v3/graph-summary.json")
ENRICHED = Path("data/processed/enriched-graph-v3/graph.json")
OFFICIAL_CACHE = Path("data/raw/five-year-source-cache-v1/objects")
SHA = re.compile(r"[0-9a-f]{64}")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def json_lines(path):
    with path.open(encoding="utf-8") as stream:
        for line, text in enumerate(stream, 1):
            if text.strip():
                yield line, json.loads(text)


def index_records(path, key):
    records = {}
    for line, row in json_lines(path):
        identifier = row[key]
        require(identifier not in records, f"duplicate {key} in {path}: {identifier}")
        records[identifier] = (line, row)
    return records


def source_pointer(source):
    if source:
        return {key: source[key] for key in ("request_id", "raw_sha256", "locator")}
    return None


def record_input(inputs, path, role, expected=None):
    actual = file_hash(path)
    require(expected is None or actual == expected, f"frozen hash mismatch: {path}")
    inputs[str(path)] = {"sha256": actual, "role": role, "expected_sha256": expected}


class FrozenCache:
    """Read-only adapter for the acquisition Fetcher. Cache misses fail closed."""

    def __init__(self, root, inputs):
        self.root, self.inputs = root, inputs
        self.used = set()
        for path in sorted((root / "requests").glob("*.json")):
            record_input(inputs, path, "OpenAlex request descriptor")
        for path in sorted((root / "objects").iterdir()):
            require(SHA.fullmatch(path.name), f"invalid cache object name: {path}")
            record_input(inputs, path, "OpenAlex response body", path.name)

    def get(self, url, *, params, secret_params):
        descriptor = {"url": url, "params": params}
        request_id = digest(json.dumps(descriptor, sort_keys=True).encode())
        path = self.root / "requests" / f"{request_id}.json"
        require(str(path) in self.inputs, f"missing frozen request: {request_id}")
        raw = path.read_bytes()
        require(digest(raw) == self.inputs[str(path)]["sha256"], f"request changed: {request_id}")
        record = json.loads(raw)
        require(record["request_id"] == request_id and record["url"] == url and record["params"] == params
                and record["status"] == 200 and SHA.fullmatch(record["sha256"]),
                f"inconsistent source descriptor: {request_id}")
        body = (self.root / "objects" / record["sha256"]).read_bytes()
        require(digest(body) == record["sha256"], f"source changed: {request_id}")
        self.used.add(str(path))
        return body, record


def validate_official_position(names, position, name, key, seen):
    require(type(position) is int and 1 <= position <= len(names)
            and name == names[position - 1] and key not in seen,
            f"invalid or duplicate graph author position: {key}")


def graph_indexes(graph, scope):
    errors = validate_graph(graph)
    require(not errors, f"frozen graph structural errors ({len(errors)}): {errors[:8]}")
    core = {node.id: node.properties for node in graph.nodes
            if node.label == "Paper" and node.properties["is_core"]}
    require(core.keys() == scope.keys(), "frozen graph and official paper references differ")
    for paper, props in core.items():
        require(props["year"] == scope[paper][1]["year"], f"inconsistent graph paper year: {paper}")
    accepted, authorships = {}, set()
    for edge in graph.edges:
        if edge.relation != "AUTHORED":
            continue
        position = edge.properties.get("byline_position")
        require(edge.target_id in scope, f"authorship outside official roster: {edge.target_id}")
        names = scope[edge.target_id][1]["authors"]
        key = (edge.target_id, position)
        validate_official_position(names, position, edge.properties.get("roster_name"), key, accepted)
        require(edge.validation_status == "accepted", f"unaccepted graph author position: {key}")
        accepted[key] = edge.source_id
        authorships.add((edge.target_id, edge.source_id))
    organizations = {n.id for n in graph.nodes if n.label == "Organization"}
    mapped = {n.properties["openalex_id"]: n.id for n in graph.nodes if n.label == "Organization"}
    require(len(organizations) == len(mapped) and all(release.valid_openalex_id(i, "I") for i in mapped),
            "invalid or duplicate organization provider IDs")
    triples = defaultdict(set)
    for obs in graph.affiliation_observations:
        key = (obs.paper_id, obs.researcher_id)
        require(key in authorships and obs.organization_id in organizations
                and obs.organization_id not in triples[key], f"invalid or duplicate affiliation: {obs.id}")
        triples[key].add(obs.organization_id)
    return accepted, mapped, triples


def reconcile_original(row, original, hits):
    paper = row["paper_id"]
    require(original["doi"] == row["_doi"] and original["venue_id"] == row["venue_id"]
            and original["year"] == row["year"] and original["track"] == row["track"]
            and original["roster"] == {field: row.get(field) for field in release.ROSTER_FIELDS},
            f"frozen works roster metadata differs: {paper}")
    status, oa = original["match"]["status"], original["openalex"]
    require(status in {"matched", "review", "not_found"} and (status == "not_found") == (not hits)
            and (status != "matched" or oa), f"inconsistent original decision: {paper}")
    if oa:
        same = [(work, release._source_view(record, locator)) for work, record, locator in hits
                if release._source_view(record, locator) == oa["source"]]
        require(len(same) == 1, f"no unique cached object for frozen work: {paper}")
        raw, _ = same[0]
        require(all(oa.get(key) == raw.get(key) for key in ("id", "doi", "title", "publication_year", "type"))
                and oa["authorships"] == (raw.get("authorships") or [])
                and oa["referenced_works"] == (raw.get("referenced_works") or [])
                and oa["landing_page_url"] == (release._landing_page(raw) or None)
                and oa["abstract"] == release.reconstruct_abstract(raw.get("abstract_inverted_index")),
                f"frozen work differs from its raw response: {paper}")
        require(Counter(x["id"] for x in oa.get("alternates", []))
                == Counter(work["id"] for work, record, locator in hits
                           if release._source_view(record, locator) != oa["source"]),
                f"frozen alternate IDs differ: {paper}")
    elif hits:
        views = [{"id": work.get("id"), "title": work.get("title"), "type": work.get("type"),
                  "landing_page_url": release._landing_page(work) or None, "author_ids": release._author_ids(work)}
                 for work, _, _ in hits]
        require(views == original["review_candidates"], f"frozen review records differ: {paper}")


def position_record(row, number, original, retained, researcher, mapped, triples, conflicts):
    paper, name = row["paper_id"], row["authors"][number - 1]
    author = original["authorships"][number - 1] if original else {}
    profile = author.get("author") or {}
    provider = profile.get("id")
    require(not provider or release.valid_openalex_id(provider, "A"), f"invalid author ID: {paper}:{number}")
    ids = [item.get("id") for item in author.get("institutions") or []]
    ids += [value for item in author.get("affiliations") or [] for value in item.get("institution_ids") or []]
    require(all(not value or release.valid_openalex_id(value, "I") for value in ids),
            f"invalid institution ID: {paper}:{number}")
    inst = sorted({short_id(value) for value in ids if value})
    inst_objects = [short_id(item["id"]) for item in author.get("institutions") or [] if item.get("id")]
    affiliations = [(item.get("raw_affiliation_string"), short_id(value))
                    for item in author.get("affiliations") or [] for value in item.get("institution_ids") or [] if value]
    duplicate_assignments = len(inst_objects) != len(set(inst_objects)) or len(affiliations) != len(set(affiliations))
    triple_ids = sorted(triples.get((paper, researcher), ()))
    mapped_ids = sorted(mapped[i] for i in inst if i in mapped)
    require(set(triple_ids).issubset(mapped_ids), f"affiliation absent from byline source: {paper}:{number}")
    if researcher:
        require(provider and researcher == f"researcher:openalex:{short_id(provider)}"
                and name_match(name, author, True), f"v4 author differs from source position: {paper}:{number}")
    if researcher:
        status, reason = "resolved", "frozen_v4_authorship"
    elif not original:
        status, reason = "unresolved", "paper_not_matched"
    elif short_id(provider) in conflicts:
        status, reason = "ambiguous", "frozen_v4_conflicting_profile_orcid"
    elif not provider:
        status, reason = "unresolved", "missing_provider_author_id"
    else:
        status, reason = "unresolved", "no_frozen_v4_authorship"
    return {
        "paper_id": paper, "venue_id": row["venue_id"], "year": row["year"], "official_position": number,
        "official_author_name": name, "official_doi": row["_doi"],
        "baseline_matched": bool(original), "candidate_matched": retained,
        "openalex_work_id": original["id"] if original else None,
        "openalex_doi": original["doi"] if original else None,
        "openalex_author_count": len(original["authorships"]) if original else None,
        "openalex_source": source_pointer(original["source"]) if original else None,
        "openalex_authorship_locator": f"authorships[{number - 1}]" if original else None,
        "provider_author_id": provider, "raw_author_name": author.get("raw_author_name"),
        "name_compatible": bool(name_match(name, author, True)) if original else None,
        "paper_raw_orcid": author.get("raw_orcid"),
        "profile_orcid_observed": sorted({value for value in [profile.get("orcid"), *(profile.get("observed_orcids") or [])]
                                          if value}),
        "institution_ids": inst, "institution_count": len(inst),
        "source_institution_data": bool(author.get("institutions") or any(ids)),
        "raw_affiliation_available": bool(any(author.get("raw_affiliation_strings") or [])
                                          or any(a.get("raw_affiliation_string") for a in author.get("affiliations") or [])),
        "duplicate_source_institution_assignment": duplicate_assignments,
        "mapped_v4_organization_ids": mapped_ids, "v4_affiliation_organization_ids": triple_ids,
        "v4_resolved_researcher_id": researcher, "v4_authored_edge_exists": bool(researcher),
        "candidate_retains_v4_authorship": bool(retained and researcher),
        "candidate_retains_v4_affiliation": bool(retained and triple_ids),
        "v4_identity_status": status, "v4_identity_reason": reason,
        "candidate_identity_status": status if retained else "unresolved",
        "candidate_identity_reason": reason if retained else "paper_not_matched",
    }


def paper_counts(status, oa, row, checks, duplicate):
    authorships = oa.get("authorships") if oa else None
    accepted = status == "matched"
    exact = bool(oa and release.normalize_doi(oa["doi"]) == row["_doi"])
    return Counter({
        "official_papers": 1, "matched_papers": accepted, "unmatched_papers": status == "not_found",
        "review_papers": status == "review", "exact_doi_matches": accepted and exact,
        "accepted_doi_mismatches": bool(accepted and oa["doi"] and not exact),
        "duplicate_accepted_doi_papers": duplicate,
        "papers_with_duplicate_doi_candidates": sum(c["doi_verification"]["state"] == "exact_doi" for c in checks) > 1,
        "accepted_author_count_mismatches": accepted and len(authorships) != len(row["authors"]),
        "accepted_year_mismatches": accepted and oa["publication_year"] != row["year"],
        "papers_with_candidate_author_count_mismatch": any("author_count_mismatch" in c["reasons"] for c in checks),
        "papers_with_candidate_year_mismatch": any("publication_year_mismatch" in c["reasons"] for c in checks),
        "papers_with_candidate_doi_mismatch": any("doi_disagreement" in c["reasons"] for c in checks),
        "papers_without_any_openalex_response": not checks,
        "papers_with_missing_openalex_metadata": not checks or all(c["missing_metadata"] for c in checks),
    })


def position_counts(record, scenario):
    candidate = scenario == "candidate"
    matched = record[f"{scenario}_matched"]
    resolved = record["candidate_retains_v4_authorship" if candidate else "v4_authored_edge_exists"]
    affiliated = bool(matched and record["v4_affiliation_organization_ids"])
    identity = record["candidate_identity_status" if candidate else "v4_identity_status"]
    provider = bool(matched and record["provider_author_id"])
    institution_data = matched and record["source_institution_data"]
    return Counter({
        "official_author_positions": 1, "matched_author_positions": matched,
        "positions_with_provider_author_id": provider,
        "positions_missing_provider_author_id": not provider,
        "matched_positions_missing_provider_author_id": matched and not provider,
        "positions_with_paper_raw_orcid": bool(matched and record["paper_raw_orcid"]),
        "positions_with_profile_orcid": bool(matched and record["profile_orcid_observed"]),
        "resolved_authorship_positions": resolved, "ambiguous_positions": identity == "ambiguous",
        "unresolved_positions": identity == "unresolved", "positions_without_resolved_author": not resolved,
        "positions_with_source_institution_data": institution_data,
        "positions_with_mapped_institution_ids": bool(matched and record["mapped_v4_organization_ids"]),
        "positions_with_affiliation_triples": affiliated, "positions_without_institution_data": not institution_data,
        "positions_with_institutions_without_triples": institution_data and not affiliated,
        "multi_institution_positions": matched and record["institution_count"] > 1,
        "positions_with_raw_affiliation_strings": matched and record["raw_affiliation_available"],
        "positions_with_duplicate_source_institution_assignments":
            matched and record["duplicate_source_institution_assignment"],
    })


def rates(counts):
    denominators = {
        "exact_doi_match_rate": ("exact_doi_matches", "official_papers"),
        "exact_doi_rate_among_accepted": ("exact_doi_matches", "matched_papers"),
        "authorship_coverage": ("resolved_authorship_positions", "official_author_positions"),
        "authorship_coverage_among_matched": ("resolved_authorship_positions", "matched_author_positions"),
        "affiliation_coverage": ("positions_with_affiliation_triples", "official_author_positions"),
        "affiliation_coverage_among_matched": ("positions_with_affiliation_triples", "matched_author_positions"),
    }
    return {label: {"numerator": counts[n], "denominator": counts[d], "rate": counts[n] / counts[d] if counts[d] else None}
            for label, (n, d) in denominators.items()}


def csv_row(writer, row):
    writer.writerow({key: json.dumps(value, ensure_ascii=False, sort_keys=True) if isinstance(value, (dict, list))
                     else value for key, value in row.items()})


def write_csv(path, rows):
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            csv_row(writer, row)


def write_report(output, summary):
    total = summary["corpus"]
    lines = [
        "# Deterministic data quality Phase 1", "",
        "The candidate reapplies work matching to the frozen OpenAlex cache. Candidate authorship and affiliation "
        "counts project the frozen v4 edges and triples onto retained work matches. "
        "The replay does not create new graph edges or identity decisions.", "",
        "## Corpus comparison", "",
        "| Metric | Frozen baseline | Candidate | Change |", "| --- | ---: | ---: | ---: |",
    ]
    fields = {
        "matched_papers": "Accepted OpenAlex works", "review_papers": "Papers in review",
        "unmatched_papers": "Unmatched papers without a cached candidate",
        "accepted_doi_mismatches": "Accepted DOI disagreements",
        "duplicate_accepted_doi_papers": "Papers sharing an accepted DOI",
        "accepted_author_count_mismatches": "Accepted author-count disagreements",
        "accepted_year_mismatches": "Accepted year disagreements",
        "official_author_positions": "Official author positions",
        "resolved_authorship_positions": "Resolved authorship positions",
        "positions_with_affiliation_triples": "Positions with affiliation triples",
    }
    for key, label in fields.items():
        before, after = (total[s]["counts"][key] for s in ("baseline", "candidate"))
        lines.append(f"| {label} | {before:,} | {after:,} | {after - before:+,} |")
    for key in total["baseline"]["rates"]:
        before, after = (total[s]["rates"][key] for s in ("baseline", "candidate"))
        label = key.replace("_", " ").capitalize().replace("doi", "DOI")
        values = [f"{item['numerator']:,}/{item['denominator']:,} ({item['rate']:.4%})" for item in (before, after)]
        lines.append(f"| {label} | {values[0]} | {values[1]} | {(after['rate'] - before['rate']) * 100:+.4f} pp |")
    lines += ["", "## Venue and year", "",
              "Authorship and affiliation use all official positions as the denominator. "
              "Matched-position rates and all counts are in the coverage CSV and summary JSON.", "",
              "| Venue and year | Matched papers baseline → candidate / official | Author positions | "
              "Authorship baseline → candidate | Affiliation baseline → candidate |",
              "| --- | ---: | ---: | ---: | ---: |"]
    for key, stratum in summary["venue_year"].items():
        b, c = (stratum[s]["counts"] for s in ("baseline", "candidate"))
        n = c["official_author_positions"]
        lines.append(f"| {key} | {b['matched_papers']:,} → {c['matched_papers']:,}/{c['official_papers']:,} | "
                     f"{n:,} | {b['resolved_authorship_positions']:,} → {c['resolved_authorship_positions']:,}/{n:,} | "
                     f"{b['positions_with_affiliation_triples']:,} → {c['positions_with_affiliation_triples']:,}/{n:,} |")
    lines += ["", "## Evidence and interpretation", "",
              "- Exact DOI confirmation requires an accepted normalized DOI equal to the official DOI. "
              "Duplicate accepted DOI counts are papers in a non-unique returned-DOI group. "
              "Duplicate candidate counts are papers with multiple cached records for the official DOI.",
              "- Author-count and year disagreements are reported separately for accepted works and any cached candidate. "
              "Response absence and incomplete matching metadata have separate counts.",
              "- Source institution data covers institution objects or IDs on the cached authorship. "
              "Mapped IDs join to frozen v4 organization nodes. Raw affiliation text and existing affiliation triples "
              "have separate counts. Repeated mappings are reported at the author position and deduplicated for coverage.",
              "- Profile ORCID observations are copied as source fields. Ambiguous positions are unresolved v4 "
              "positions flagged by its frozen conflicting-ORCID review queue. Unresolved positions count other "
              "absences of a resolved author. Positions without a resolved author include both categories. "
              "Missingness indicators overlap and cannot be summed.",
              "- Reviewed works need exact proceedings DOI metadata on a uniquely attributable OpenAlex record, "
              "a reconciled proceedings byline for count gaps, and proceedings/version-date evidence for year differences. "
              "Unresolved identities require paper-specific evidence. Affiliation gaps require position-specific evidence.",
              "- Semantic correctness, precision, recall, identity correctness, and affiliation correctness "
              "are **not_measured**. No independent reference labels were used.", ""]
    lines += ["## Work review reasons", "",
              "| Reason | Frozen baseline | Candidate |", "| --- | ---: | ---: |"]
    original, candidate = (summary["review_reasons"][scenario] for scenario in ("baseline", "candidate"))
    for reason in sorted(original.keys() | candidate.keys()):
        lines.append(f"| `{reason}` | {original.get(reason, 0)} | {candidate.get(reason, 0)} |")
    lines += ["", "Reasons in the table are decision-level. The paper CSV also records every failed check "
              "on each returned candidate, including unselected alternates.", ""]
    (output / "data-quality-report.md").write_text("\n".join(lines), encoding="utf-8")


def replay(output):
    unused(output)
    require(output.resolve().is_relative_to(Path("data/processed").resolve()), "use an unused data/processed directory")
    inputs = {}
    for path, role in ((V4_FREEZE, "frozen v4 receipt"), (V4_QUEUE, "frozen v4 identity review queue"),
                       (ENRICHED_SUMMARY, "enriched graph receipt")):
        record_input(inputs, path, role)
    freeze = json.loads(V4_FREEZE.read_bytes())
    enriched = json.loads(ENRICHED_SUMMARY.read_bytes())
    require(freeze["graph_version"] == "release-d3c788c3114a"
            and enriched["graph_version"] == "enriched-cb371912e308"
            and enriched["base_graph_file_sha256"] == freeze["graph_sha256"], "unexpected freeze versions or ancestry")
    record_input(inputs, CONFIG, "frozen acquisition config", freeze["config_hashes"][str(CONFIG)])
    config = read_config(CONFIG)
    works_path = Path(config["paths"]["works"])
    graph_path = Path(freeze["graph_path"])
    for path, role, expected in (
        (works_path, "frozen work decisions", freeze["source_inputs"]["works"]["sha256"]),
        (graph_path, "frozen v4 graph", freeze["graph_sha256"]),
        (ENRICHED, "frozen enriched graph, preservation check only", enriched["graph_sha256"]),
        (Path(config["roster"]["manifest"]), "official roster v10", config["roster"]["sha256"]),
    ):
        record_input(inputs, path, role, expected)
    cache = FrozenCache(Path(config["paths"]["cache_dir"]), inputs)
    rows = release.load_scope(config)
    wanted = {r["paper_id"] for r in rows}
    roster_lines = {row["paper_id"]: line for line, row in json_lines(Path(config["roster"]["manifest"]))
                    if row["paper_id"] in wanted and row.get("status") == config["scope"]["roster_status"]}
    scope = {row["paper_id"]: (roster_lines[row["paper_id"]], row) for row in rows}
    for sha in sorted({row["source_sha256"] for row in rows}):
        require(isinstance(sha, str) and SHA.fullmatch(sha), "invalid proceedings source hash")
        record_input(inputs, OFFICIAL_CACHE / sha, "official proceedings response", sha)
    require(all(row.get("source_url") and row.get("source_locator") for row in rows), "missing official source locator")
    original = index_records(works_path, "paper_id")
    require(original.keys() == scope.keys(), "work decisions and roster paper references differ")
    baseline_dois = Counter(release.normalize_doi(row["openalex"]["doi"]) for _, row in original.values()
                            if row["match"]["status"] == "matched")
    graph = GraphArtifact.model_validate_json(graph_path.read_bytes())
    require(graph.graph_version == freeze["graph_version"], "v4 graph and freeze version differ")
    accepted, mapped, triples = graph_indexes(graph, scope)
    del graph
    conflicts = index_records(V4_QUEUE, "author_id")
    require(all(row["kind"] == "author_id_conflicting_orcids" and release.valid_openalex_id(key, "A")
                for key, (_, row) in conflicts.items()), "invalid frozen identity review queue")
    settings = config["openalex"]
    fetcher = release.Fetcher(cache, settings["base_url"], "", settings["select"], "")
    found, retries = release.collect_candidates(rows, fetcher, settings["batch_size"], settings["singleton_retry"])
    title_accept = config["matching"]["title_similarity_accept"]
    decisions = release.review_duplicate_assignments([
        release.evaluate_match(row, [hit[0] for hit in found.get(row["_doi"], ())], title_accept)
        for row in rows
    ])
    candidate_dois = Counter(match["doi_verification"]["returned_doi"] for match in decisions if match["status"] == "matched")
    require(all(n == 1 for n in candidate_dois.values()), "candidate contains duplicate accepted DOI")
    coverage, missingness = defaultdict(Counter), defaultdict(Counter)
    changed, reviews, paper_reports = [], [], []
    ledger_count = 0

    output.mkdir(parents=True)
    with (output / "author-position-quality-ledger.jsonl").open("x", encoding="utf-8") as ledger:
        for row, match in zip(rows, decisions):
            paper, doi = row["paper_id"], row["_doi"]
            stratum = row["venue_id"].removeprefix("venue:").upper() + f" {row['year']}"
            original_line, old = original[paper]
            hits = found.get(doi, [])
            reconcile_original(row, old, hits)
            original_status = old["match"]["status"]
            oa = old["openalex"] if original_status == "matched" else None
            retained = match["status"] == "matched"
            if retained:
                chosen, source, locator = hits[match["chosen"]]
                require(not match["reasons"] and oa is not None and oa["source"] == release._source_view(source, locator)
                        and len(oa["authorships"]) == len(row["authors"]),
                        f"candidate selects new authorship evidence; v4 projection cannot reuse it: {paper}")
            checks = []
            for work, source, locator in hits:
                check = release.validate_candidate(row, work, title_accept)
                checks.append({**check, "openalex_id": work.get("id"), "openalex_doi": work.get("doi"),
                               "landing_page_url": release._landing_page(work) or None,
                               "missing_metadata": any(not work.get(k) for k in
                                                       ("id", "doi", "title", "authorships", "publication_year")),
                               "canonical_work_sha256": digest(json.dumps(work, ensure_ascii=False, sort_keys=True,
                                                                         separators=(",", ":")).encode()),
                               "raw_sha256": source["sha256"], "request_id": source["request_id"], "locator": locator})
            details = checks[match["chosen"]] if match["chosen"] is not None else {}
            original_work = old["openalex"] or {}
            report = {
                "paper_id": paper, "venue_year": stratum, "official_doi": doi, "official_year": row["year"],
                "official_author_count": len(row["authors"]), "original_works_line": original_line,
                "official_roster_line": scope[paper][0], "official_source_sha256": row["source_sha256"],
                "official_source_locator": row["source_locator"], "official_source_url": row["source_url"],
                "original_status": original_status, "original_reasons": old["match"]["reasons"],
                "original_work_id": original_work.get("id"), "original_openalex_doi": original_work.get("doi"),
                "original_openalex_year": original_work.get("publication_year"),
                "original_openalex_author_count": len(original_work["authorships"]) if original_work else None,
                "original_title_similarity": old["match"].get("title_similarity"),
                "original_source": source_pointer(original_work.get("source")),
                "candidate_status": match["status"], "candidate_reasons": match["reasons"],
                "candidate_acceptance_basis": "validated_official_landing_page" if retained and len(hits) > 1
                else "validated_single_candidate" if retained else None,
                "candidate_flags": match["flags"], "evaluated_work_id": details.get("openalex_id"),
                "openalex_doi": details.get("openalex_doi"), "openalex_year": details.get("year_openalex"),
                "openalex_author_count": details.get("author_count_openalex"),
                "title_similarity": details.get("title_similarity"), "raw_sha256": details.get("raw_sha256"),
                "request_id": details.get("request_id"), "raw_locator": details.get("locator"), "cached_candidates": checks,
            }
            paper_reports.append(report)
            if original_status != match["status"]:
                changed.append(paper)
            if not retained:
                reviews.append(paper)
            coverage[stratum, "baseline"].update(paper_counts(
                original_status, oa, row, checks, bool(oa and baseline_dois[release.normalize_doi(oa["doi"])] > 1)))
            coverage[stratum, "candidate"].update(paper_counts(match["status"], oa if retained else None, row, checks, False))
            for number in range(1, len(row["authors"]) + 1):
                position = position_record(row, number, oa, retained, accepted.get((paper, number)), mapped, triples, conflicts)
                position.update(
                    official_roster_line=scope[paper][0], original_works_line=original_line,
                    baseline_work_status=original_status, baseline_work_reasons=old["match"]["reasons"],
                    candidate_work_status=match["status"], candidate_work_reasons=match["reasons"],
                )
                ledger.write(json.dumps(position, ensure_ascii=False, sort_keys=True) + "\n")
                ledger_count += 1
                for scenario, match_status in (("baseline", original_status), ("candidate", match["status"])):
                    coverage[stratum, scenario].update(position_counts(position, scenario))
                    missingness[stratum, scenario]["identity:" + position[
                        "v4_identity_reason" if scenario == "baseline" else "candidate_identity_reason"]] += 1
                    missingness[stratum, scenario]["work_status:" + match_status] += 1

    totals = defaultdict(Counter)
    strata = defaultdict(dict)
    coverage_csv, missingness_csv = [], []
    absence_metrics = (
        "papers_with_missing_openalex_metadata", "papers_without_any_openalex_response",
        "positions_missing_provider_author_id", "matched_positions_missing_provider_author_id",
        "ambiguous_positions", "unresolved_positions", "positions_without_resolved_author",
        "positions_without_institution_data", "positions_with_institutions_without_triples",
        "positions_with_duplicate_source_institution_assignments",
    )
    for (stratum, scenario), counts in sorted(coverage.items()):
        totals[scenario].update(counts)
        strata[stratum][scenario] = {"counts": dict(counts), "rates": rates(counts)}
        coverage_csv.append({"venue_year": stratum, "scenario": scenario, **counts,
                             **{f"{key}_{field}": value for key, parts in rates(counts).items() for field, value in parts.items()}})
        reasons = missingness[stratum, scenario]
        reasons.update({key: counts[key] for key in absence_metrics})
        for key, count in sorted(reasons.items()):
            denominator = (counts["official_papers"] if key.startswith("papers_")
                           else counts["matched_author_positions"] if key.startswith("matched_positions_")
                           else counts["official_author_positions"])
            missingness_csv.append({"venue_year": stratum, "scenario": scenario, "indicator": key, "count": count,
                                    "denominator": denominator, "rate": count / denominator if denominator else None})
    require(len(strata) == 10 and ledger_count == sum(len(row["authors"]) for row in rows)
            and totals["baseline"]["resolved_authorship_positions"] == len(accepted)
            and totals["candidate"]["matched_papers"] + totals["candidate"]["review_papers"]
            + totals["candidate"]["unmatched_papers"] == len(rows), "inconsistent final coverage totals")
    summary = {
        "method": METHOD, "matcher": release.METHOD_VERSION, "graph_version": freeze["graph_version"],
        "title_threshold": title_accept, "singleton_retries": retries, "replayed_requests": len(cache.used),
        "candidate_is_v4_projection": True, "changed_paper_ids": changed, "candidate_review_paper_ids": reviews,
        "review_reasons": {scenario: dict(sorted(Counter(
            reason for row in paper_reports if row[f"{column}_status"] == "review"
            for reason in row[f"{column}_reasons"]).items()))
            for scenario, column in (("baseline", "original"), ("candidate", "candidate"))},
        "corpus": {key: {"counts": dict(counts), "rates": rates(counts)} for key, counts in sorted(totals.items())},
        "venue_year": dict(strata),
        "not_measured": {
            "semantic_accuracy": "No independent bibliographic reference labels.",
            "authorship_precision_and_recall": "No independent position-level identity gold labels.",
            "affiliation_precision_and_recall": "No independent position-level affiliation gold labels.",
        },
    }
    write_csv(output / "paper-matching-report.csv", paper_reports)
    write_csv(output / "venue-year-coverage.csv", coverage_csv)
    write_csv(output / "missingness-breakdown.csv", missingness_csv)
    write_json(output / "quality-summary.json", summary)
    write_report(output, summary)
    for path, record in inputs.items():
        require(file_hash(path) == record["sha256"], f"frozen input changed during replay: {path}")
    write_json(output / "input-manifest.json", {
        "method": METHOD, "graph_version": freeze["graph_version"], "enriched_graph_version": enriched["graph_version"],
        "inputs": dict(sorted(inputs.items())),
        "code_sha256": {str(Path(path).relative_to(Path.cwd())): file_hash(path) for path in (__file__, release.__file__)},
        "execution_receipt": execution_receipt(
            "scientific_network.quality.phase1",
            configs=[CONFIG, *(Path(p) for p in freeze["config_hashes"])]),
        "output_sha256": {path.name: file_hash(path) for path in sorted(output.iterdir())},
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="unused versioned directory under data/processed")
    replay(parser.parse_args().output)


if __name__ == "__main__":
    main()
