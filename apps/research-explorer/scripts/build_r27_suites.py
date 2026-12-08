"""Freeze R27 capability-paraphrase-v1 (30) and capability-confirm-v5 (12) from read-only Neo4j."""
import argparse
import json
import os
from pathlib import Path
import random

from dotenv import load_dotenv
from neo4j import GraphDatabase, READ_ACCESS


def _org_id(session, name_or_prefix: str) -> str:
    row = session.run("MATCH (o:Organization {name: $n}) RETURN o.id AS id", n=name_or_prefix).single()
    if row is None:
        row = session.run(
            "MATCH (o:Organization) WHERE toLower(o.name) STARTS WITH toLower($n) "
            "RETURN o.id AS id ORDER BY o.id LIMIT 1",
            n=name_or_prefix,
        ).single()
    assert row is not None, f"Organization not found: {name_or_prefix}"
    return row["id"]


def _count_papers(session, affiliations, triples, *, country=None, sector=None, venue=None,
                  year_min=None, year_max=None, org_id=None, author_position=None,
                  team_size=None, team_size_min=None, team_size_max=None,
                  multi_country=False, co_sector=None) -> int:
    where = []
    params = {
        "country": country,
        "sector": sector,
        "venue": venue,
        "year_min": year_min,
        "year_max": year_max,
        "org_id": org_id,
        "team_size": team_size,
        "team_size_min": team_size_min,
        "team_size_max": team_size_max,
    }
    if venue:
        where.append("EXISTS { MATCH (p)-[:PUBLISHED_IN]->(v:Venue {id: $venue}) }")
    if year_min is not None:
        where.append("toInteger(p.year) >= $year_min")
    if year_max is not None:
        where.append("toInteger(p.year) <= $year_max")
    if team_size is not None:
        where.append("toInteger(p.official_author_count) = $team_size")
    if team_size_min is not None:
        where.append("toInteger(p.official_author_count) >= $team_size_min")
    if team_size_max is not None:
        where.append("toInteger(p.official_author_count) <= $team_size_max")
    base_where = ("WHERE " + " AND ".join(where)) if where else ""
    pids = [r["id"] for r in session.run(f"MATCH (p:Paper) {base_where} RETURN p.id AS id", **params)]
    pid_set = set(pids)
    if country or sector or org_id:
        matched = set()
        if country:
            rows = session.run(
                "UNWIND $affs AS a MATCH (o:Organization {id: a[0]}) WHERE a[1] IN $pids AND o.country_code = $country RETURN DISTINCT a[1] AS pid",
                affs=affiliations, pids=pids, country=country,
            )
            matched = {r["pid"] for r in rows}
            pid_set &= matched
            pids = sorted(pid_set)
        if sector:
            rows = session.run(
                "UNWIND $affs AS a MATCH (o:Organization {id: a[0]}) WHERE a[1] IN $pids AND o.sector = $sector RETURN DISTINCT a[1] AS pid",
                affs=affiliations, pids=pids, sector=sector,
            )
            pid_set &= {r["pid"] for r in rows}
            pids = sorted(pid_set)
        if org_id and not author_position:
            pid_set &= {pid for oid, pid in affiliations if oid == org_id and pid in pid_set}
            pids = sorted(pid_set)
    if multi_country:
        rows = session.run(
            "UNWIND $affs AS a MATCH (o:Organization {id: a[0]}) WHERE a[1] IN $pids AND o.country_code IS NOT NULL "
            "WITH a[1] AS pid, count(DISTINCT o.country_code) AS c WHERE c >= 2 RETURN pid",
            affs=affiliations, pids=pids,
        )
        pid_set &= {r["pid"] for r in rows}
        pids = sorted(pid_set)
    if co_sector:
        rows = session.run(
            "UNWIND $affs AS a MATCH (o:Organization {id: a[0]}) WHERE a[1] IN $pids AND o.sector IN $co "
            "WITH a[1] AS pid, collect(DISTINCT o.sector) AS secs WHERE size(secs) = size($co) RETURN pid",
            affs=affiliations, pids=pids, co=list(co_sector),
        )
        pid_set &= {r["pid"] for r in rows}
        pids = sorted(pid_set)
    if author_position:
        if author_position == "first":
            rows = session.run(
                "UNWIND $triples AS t WITH t[0] AS oid, t[1] AS pid, t[2] AS rid "
                "WHERE oid = $org_id AND pid IN $pids "
                "MATCH (r:Researcher {id: rid})-[a:AUTHORED]->(p:Paper {id: pid}) WHERE a.byline_position = 1 "
                "RETURN DISTINCT pid",
                triples=triples, org_id=org_id, pids=pids,
            )
        else:
            rows = session.run(
                "MATCH (r_all:Researcher)-[a_all:AUTHORED]->(p:Paper) WHERE p.id IN $pids "
                "WITH p, max(a_all.byline_position) AS max_pos "
                "MATCH (r:Researcher)-[a:AUTHORED]->(p) WHERE a.byline_position = max_pos "
                "AND [$org_id, p.id, r.id] IN $triples RETURN DISTINCT p.id AS pid",
                triples=triples, org_id=org_id, pids=pids,
            )
        pid_set &= {r["pid"] for r in rows}
    assert pid_set, f"Zero count for {params}"
    return len(pid_set)


def _rank(session, affiliations, *, by, venue=None, year_min=None, year_max=None, country=None, sector=None, limit=3):
    where = []
    if venue:
        where.append("EXISTS { MATCH (p)-[:PUBLISHED_IN]->(v:Venue {id: $venue}) }")
    if year_min is not None:
        where.append("toInteger(p.year) >= $year_min")
    if year_max is not None:
        where.append("toInteger(p.year) <= $year_max")
    if country:
        where.append("o.country_code = $country")
    if sector:
        where.append("o.sector = $sector")
    if by == "country":
        where.append("o.country_code IS NOT NULL")
        key = "o.country_code"
    else:
        key = "o.id"
    w = ("WHERE " + " AND ".join(where)) if where else ""
    rows = [
        r.data() for r in session.run(
            f"UNWIND $affs AS a MATCH (o:Organization {{id: a[0]}}), (p:Paper {{id: a[1]}}) {w} "
            f"RETURN {key} AS id, count(DISTINCT p) AS n ORDER BY n DESC, id LIMIT $limit",
            affs=affiliations, venue=venue, year_min=year_min, year_max=year_max,
            country=country, sector=sector, limit=limit,
        )
    ]
    assert len(rows) == limit and all(r["n"] > 0 for r in rows), rows
    return rows


def _country_year(session, affiliations, country):
    rows = [
        r.data() for r in session.run(
            "UNWIND $affs AS a MATCH (o:Organization {id: a[0]}), (p:Paper {id: a[1]}) "
            "WHERE o.country_code = $country RETURN toInteger(p.year) AS year, count(DISTINCT p) AS n ORDER BY year",
            affs=affiliations, country=country,
        )
    ]
    assert len(rows) == 5 and all(r["n"] > 0 for r in rows), rows
    return rows


def _citing(session, affiliations, *, org_id, venue=None, year_min=None, year_max=None):
    where = ["c.id <> p.id"]
    if venue:
        where.append("EXISTS { MATCH (p)-[:PUBLISHED_IN]->(v:Venue {id: $venue}) }")
    if year_min is not None:
        where.append("toInteger(p.year) >= $year_min")
    if year_max is not None:
        where.append("toInteger(p.year) <= $year_max")
    rows = [
        r.data() for r in session.run(
            "UNWIND $affs AS a WITH a[0] AS oid, a[1] AS pid WHERE oid = $org_id "
            f"MATCH (c:Paper)-[:CITES]->(p:Paper {{id: pid}}) WHERE {' AND '.join(where)} "
            "RETURN DISTINCT c.id AS id ORDER BY id",
            affs=affiliations, org_id=org_id, venue=venue, year_min=year_min, year_max=year_max,
        )
    ]
    assert rows, (org_id, venue, year_min, year_max)
    return rows


def _venue_compare(session, entity_id, kind, *, year_min=None, year_max=None):
    rel = "HAS_TOPIC" if kind == "topic" else "USES_METHOD"
    label = "Topic" if kind == "topic" else "Method"
    where = ["v.id IN ['venue:aaai', 'venue:ijcai']"]
    if year_min is not None:
        where.append("toInteger(p.year) >= $year_min")
    if year_max is not None:
        where.append("toInteger(p.year) <= $year_max")
    rows = [
        r.data() for r in session.run(
            f"MATCH (p:Paper)-[:PUBLISHED_IN]->(v:Venue) WHERE {' AND '.join(where)} "
            f"OPTIONAL MATCH (p)-[:{rel}]->(e:{label} {{id: $eid}}) "
            "WITH v.id AS venue, count(DISTINCT p) AS total, count(DISTINCT CASE WHEN e IS NOT NULL THEN p END) AS n "
            "RETURN venue, n, total, round(toFloat(n) / total, 4) AS share ORDER BY venue",
            eid=entity_id, year_min=year_min, year_max=year_max,
        )
    ]
    assert len(rows) == 2 and all(r["n"] > 0 for r in rows), rows
    return rows


def build_paraphrase(session, affiliations, triples):
    thu = _org_id(session, "Tsinghua University")
    pku = _org_id(session, "Peking University")
    stanford = _org_id(session, "Stanford University")
    mit = _org_id(session, "Massachusetts Institute of Technology")
    berkeley = _org_id(session, "University of California, Berkeley")
    deepmind = _org_id(session, "Google DeepMind")
    microsoft = _org_id(session, "Microsoft (United States)")
    oxford = _org_id(session, "University of Oxford")

    cases = [
        ("para-country-1", "country_filter", "How many Japanese-affiliated IJCAI'23 work items are in the corpus?",
         {"rows": [{"n": _count_papers(session, affiliations, triples, country="JP", venue="venue:ijcai", year_min=2023, year_max=2023)}],
          "scope": {"country": "JP", "venue": "venue:ijcai", "year": 2023}}),
        ("para-country-2", "country_filter", "Total AAAI 2024 papers with at least one UK-based coauthor.",
         {"rows": [{"n": _count_papers(session, affiliations, triples, country="GB", venue="venue:aaai", year_min=2024, year_max=2024)}],
          "scope": {"country": "GB", "venue": "venue:aaai", "year": 2024}}),
        ("para-country-3", "country_filter", "Count German research output at IJCAI between 2022 and 2024.",
         {"rows": [{"n": _count_papers(session, affiliations, triples, country="DE", venue="venue:ijcai", year_min=2022, year_max=2024)}],
          "scope": {"country": "DE", "venue": "venue:ijcai", "year_min": 2022, "year_max": 2024}}),
        ("para-country-rank-1", "country_rank", "Top 3 nations by publication volume at AAAI 2025.",
         {"rows": _rank(session, affiliations, by="country", venue="venue:aaai", year_min=2025, year_max=2025),
          "scope": {"venue": "venue:aaai", "year": 2025}}),
        ("para-country-year-1", "country_year", "Year-over-year output from Singapore across 2021–2025.",
         {"rows": _country_year(session, affiliations, "SG"), "scope": {"country": "SG"}}),
        ("para-country-org-1", "country_org", "Name the three most productive Canadian institutions at AAAI 2024.",
         {"rows": _rank(session, affiliations, by="organization", country="CA", venue="venue:aaai", year_min=2024, year_max=2024),
          "scope": {"country": "CA", "venue": "venue:aaai", "year": 2024}}),
        ("para-sector-1", "sector", "Which three tech firms published the most at AAAI in 2024?",
         {"rows": _rank(session, affiliations, by="organization", sector="industry", venue="venue:aaai", year_min=2024, year_max=2024),
          "scope": {"sector": "industry", "venue": "venue:aaai", "year": 2024}}),
        ("para-sector-2", "country_filter", "How many IJCAI 2025 papers had corporate (industry) participation?",
         {"rows": [{"n": _count_papers(session, affiliations, triples, sector="industry", venue="venue:ijcai", year_min=2025, year_max=2025)}],
          "scope": {"sector": "industry", "venue": "venue:ijcai", "year": 2025}}),
        ("para-first-1", "author_position", "Find the count of papers where a Tsinghua person is lead author.",
         {"rows": [{"n": _count_papers(session, affiliations, triples, org_id=thu, author_position="first")}],
          "scope": {"org_id": thu, "position": "first"}}),
        ("para-first-2", "author_position", "At IJCAI 2024, how many papers had a first author from MIT?",
         {"rows": [{"n": _count_papers(session, affiliations, triples, org_id=mit, venue="venue:ijcai", year_min=2024, year_max=2024, author_position="first")}],
          "scope": {"org_id": mit, "venue": "venue:ijcai", "year": 2024, "position": "first"}}),
        ("para-last-1", "author_position", "How many AAAI 2023 papers list a senior (last) author from Stanford University?",
         {"rows": [{"n": _count_papers(session, affiliations, triples, org_id=stanford, venue="venue:aaai", year_min=2023, year_max=2023, author_position="last")}],
          "scope": {"org_id": stanford, "venue": "venue:aaai", "year": 2023, "position": "last"}}),
        ("para-last-2", "author_position", "Count UC Berkeley last-authored papers at AAAI 2024.",
         {"rows": [{"n": _count_papers(session, affiliations, triples, org_id=berkeley, venue="venue:aaai", year_min=2024, year_max=2024, author_position="last")}],
          "scope": {"org_id": berkeley, "venue": "venue:aaai", "year": 2024, "position": "last"}}),
        ("para-team-solo", "team_size", "How many solo-authored AAAI papers are in the corpus?",
         {"rows": [{"n": _count_papers(session, affiliations, triples, venue="venue:aaai", team_size=1)}],
          "scope": {"venue": "venue:aaai", "team_size": 1}}),
        ("para-team-exact", "team_size", "How many IJCAI 2024 papers were written by pairs of 2 authors?",
         {"rows": [{"n": _count_papers(session, affiliations, triples, venue="venue:ijcai", year_min=2024, year_max=2024, team_size=2)}],
          "scope": {"venue": "venue:ijcai", "year": 2024, "team_size": 2}}),
        ("para-team-min", "team_size_min", "How many IJCAI papers from 2022 to 2024 had at least 6 authors?",
         {"rows": [{"n": _count_papers(session, affiliations, triples, venue="venue:ijcai", year_min=2022, year_max=2024, team_size_min=6)}],
          "scope": {"venue": "venue:ijcai", "year_min": 2022, "year_max": 2024, "team_size_min": 6}}),
        ("para-team-max", "team_size_max", "Count AAAI 2025 papers with at most 2 authors.",
         {"rows": [{"n": _count_papers(session, affiliations, triples, venue="venue:aaai", year_min=2025, year_max=2025, team_size_max=2)}],
          "scope": {"venue": "venue:aaai", "year": 2025, "team_size_max": 2}}),
        ("para-cite-1", "citing_direction", "Which corpus papers build on Google DeepMind's work?",
         {"rows": _citing(session, affiliations, org_id=deepmind), "n": len(_citing(session, affiliations, org_id=deepmind)),
          "scope": {"org_id": deepmind, "direction": "incoming"}}),
        ("para-cite-2", "citing_direction", "Show papers that cite Microsoft's 2022 AAAI publications.",
         {"rows": _citing(session, affiliations, org_id=microsoft, venue="venue:aaai", year_min=2022, year_max=2022),
          "n": len(_citing(session, affiliations, org_id=microsoft, venue="venue:aaai", year_min=2022, year_max=2022)),
          "scope": {"org_id": microsoft, "venue": "venue:aaai", "year": 2022, "direction": "incoming"}}),
        ("para-cite-3", "citing_direction", "Who cites University of Oxford's IJCAI 2021 papers?",
         {"rows": _citing(session, affiliations, org_id=oxford, venue="venue:ijcai", year_min=2021, year_max=2021),
          "n": len(_citing(session, affiliations, org_id=oxford, venue="venue:ijcai", year_min=2021, year_max=2021)),
          "scope": {"org_id": oxford, "venue": "venue:ijcai", "year": 2021, "direction": "incoming"}}),
        ("para-multi-1", "multi_country", "How many cross-border (2+ countries) papers appeared at IJCAI 2024?",
         {"rows": [{"n": _count_papers(session, affiliations, triples, venue="venue:ijcai", year_min=2024, year_max=2024, multi_country=True)}],
          "scope": {"venue": "venue:ijcai", "year": 2024, "multi_country": True}}),
        ("para-multi-2", "multi_country", "Count international collaborations spanning multiple countries at AAAI 2022.",
         {"rows": [{"n": _count_papers(session, affiliations, triples, venue="venue:aaai", year_min=2022, year_max=2022, multi_country=True)}],
          "scope": {"venue": "venue:aaai", "year": 2022, "multi_country": True}}),
        ("para-cosec-1", "co_sector", "How many IJCAI 2022 papers brought together university and corporate authors?",
         {"rows": [{"n": _count_papers(session, affiliations, triples, venue="venue:ijcai", year_min=2022, year_max=2022, co_sector=("academia", "industry"))}],
          "scope": {"venue": "venue:ijcai", "year": 2022, "co_sector": ["academia", "industry"]}}),
        ("para-cosec-2", "co_sector", "Count AAAI 2021 papers with joint academic and industry affiliations.",
         {"rows": [{"n": _count_papers(session, affiliations, triples, venue="venue:aaai", year_min=2021, year_max=2021, co_sector=("academia", "industry"))}],
          "scope": {"venue": "venue:aaai", "year": 2021, "co_sector": ["academia", "industry"]}}),
        ("para-vcmp-1", "venue_compare", "How do AAAI and IJCAI compare on Reinforcement learning (counts and shares)?",
         {"rows": _venue_compare(session, "topic:reinforcement-learning", "topic"),
          "scope": {"venues": ["venue:aaai", "venue:ijcai"], "entity_id": "topic:reinforcement-learning", "entity_kind": "topic"}}),
        ("para-vcmp-2", "venue_compare", "Contrast AAAI versus IJCAI in 2024 for Transformer papers (counts and shares).",
         {"rows": _venue_compare(session, "method:Q85810444", "method", year_min=2024, year_max=2024),
          "scope": {"venues": ["venue:aaai", "venue:ijcai"], "entity_id": "method:Q85810444", "entity_kind": "method", "year": 2024}}),
        # Multi-constraint questions
        ("para-combo-1", "multi_constraint", "How many solo-authored US-affiliated papers appeared at AAAI 2024?",
         {"rows": [{"n": _count_papers(session, affiliations, triples, country="US", venue="venue:aaai", year_min=2024, year_max=2024, team_size=1)}],
          "scope": {"country": "US", "venue": "venue:aaai", "year": 2024, "team_size": 1}}),
        ("para-combo-2", "multi_constraint", "Count AAAI 2025 papers that are both multi-country and co-authored by academia and industry.",
         {"rows": [{"n": _count_papers(session, affiliations, triples, venue="venue:aaai", year_min=2025, year_max=2025, multi_country=True, co_sector=("academia", "industry"))}],
          "scope": {"venue": "venue:aaai", "year": 2025, "multi_country": True, "co_sector": ["academia", "industry"]}}),
        ("para-combo-3", "multi_constraint", "How many AAAI papers from Peking University between 2022 and 2024 had at least 5 authors?",
         {"rows": [{"n": _count_papers(session, affiliations, triples, org_id=pku, venue="venue:aaai", year_min=2022, year_max=2024, team_size_min=5)}],
          "scope": {"org_id": pku, "venue": "venue:aaai", "year_min": 2022, "year_max": 2024, "team_size_min": 5}}),
        ("para-combo-4", "multi_constraint", "How many German papers at AAAI 2023 had 3 or fewer authors?",
         {"rows": [{"n": _count_papers(session, affiliations, triples, country="DE", venue="venue:aaai", year_min=2023, year_max=2023, team_size_max=3)}],
          "scope": {"country": "DE", "venue": "venue:aaai", "year": 2023, "team_size_max": 3}}),
        ("para-combo-5", "multi_constraint", "How many AAAI 2023 papers had a Stanford University first author and at most 3 authors?",
         {"rows": [{"n": _count_papers(session, affiliations, triples, org_id=stanford, venue="venue:aaai", year_min=2023, year_max=2023, author_position="first", team_size_max=3)}],
          "scope": {"org_id": stanford, "venue": "venue:aaai", "year": 2023, "position": "first", "team_size_max": 3}}),
    ]
    return [{"id": cid, "question": q, "category": cat, "expect": exp} for cid, cat, q, exp in cases]


def build_confirm_v5(session, affiliations, triples):
    rng = random.Random(270812)
    fudan = _org_id(session, "Fudan University")
    cornell = _org_id(session, "Cornell University")
    zju = _org_id(session, "Zhejiang University")
    slots = [(v, y) for v in ("AAAI", "IJCAI") for y in range(2021, 2026)]
    picked = rng.sample(slots, 6)
    cases = [
        ("c5-country_filter-1", "country_filter",
         f"How many {picked[0][0]} {picked[0][1]} papers include an affiliation in Australia?",
         {"rows": [{"n": _count_papers(session, affiliations, triples, country="AU", venue=f"venue:{picked[0][0].lower()}", year_min=picked[0][1], year_max=picked[0][1])}],
          "scope": {"country": "AU", "venue": f"venue:{picked[0][0].lower()}", "year": picked[0][1]}}),
        ("c5-country_rank-1", "country_rank",
         f"Which three countries contributed the most papers to {picked[1][0]} in {picked[1][1]}?",
         {"rows": _rank(session, affiliations, by="country", venue=f"venue:{picked[1][0].lower()}", year_min=picked[1][1], year_max=picked[1][1]),
          "scope": {"venue": f"venue:{picked[1][0].lower()}", "year": picked[1][1]}}),
        ("c5-country_year-1", "country_year",
         "Break down Italy's annual paper counts from 2021 through 2025.",
         {"rows": _country_year(session, affiliations, "IT"), "scope": {"country": "IT"}}),
        ("c5-country_org-1", "country_org",
         f"Which three institutions in the United Kingdom had the highest counts at {picked[2][0]} {picked[2][1]}?",
         {"rows": _rank(session, affiliations, by="organization", country="GB", venue=f"venue:{picked[2][0].lower()}", year_min=picked[2][1], year_max=picked[2][1]),
          "scope": {"country": "GB", "venue": f"venue:{picked[2][0].lower()}", "year": picked[2][1]}}),
        ("c5-sector-1", "sector",
         f"Rank the top three companies by publications at {picked[3][0]} in {picked[3][1]}.",
         {"rows": _rank(session, affiliations, by="organization", sector="industry", venue=f"venue:{picked[3][0].lower()}", year_min=picked[3][1], year_max=picked[3][1]),
          "scope": {"sector": "industry", "venue": f"venue:{picked[3][0].lower()}", "year": picked[3][1]}}),
        ("c5-author_position-1", "author_position",
         "How many AAAI 2022 papers list a Fudan University first author?",
         {"rows": [{"n": _count_papers(session, affiliations, triples, org_id=fudan, venue="venue:aaai", year_min=2022, year_max=2022, author_position="first")}],
          "scope": {"org_id": fudan, "venue": "venue:aaai", "year": 2022, "position": "first"}}),
        ("c5-team_size-1", "team_size_min",
         "How many IJCAI 2025 papers had 5 or more authors?",
         {"rows": [{"n": _count_papers(session, affiliations, triples, venue="venue:ijcai", year_min=2025, year_max=2025, team_size_min=5)}],
          "scope": {"venue": "venue:ijcai", "year": 2025, "team_size_min": 5}}),
        ("c5-citing_direction-1", "citing_direction",
         "Which papers cite Cornell University's AAAI 2022 publications?",
         {"rows": _citing(session, affiliations, org_id=cornell, venue="venue:aaai", year_min=2022, year_max=2022),
          "n": len(_citing(session, affiliations, org_id=cornell, venue="venue:aaai", year_min=2022, year_max=2022)),
          "scope": {"org_id": cornell, "venue": "venue:aaai", "year": 2022, "direction": "incoming"}}),
        ("c5-multi_country-1", "multi_country",
         f"How many {picked[4][0]} {picked[4][1]} papers had affiliations in more than one country?",
         {"rows": [{"n": _count_papers(session, affiliations, triples, venue=f"venue:{picked[4][0].lower()}", year_min=picked[4][1], year_max=picked[4][1], multi_country=True)}],
          "scope": {"venue": f"venue:{picked[4][0].lower()}", "year": picked[4][1], "multi_country": True}}),
        ("c5-co_sector-1", "co_sector",
         f"Count {picked[5][0]} {picked[5][1]} papers co-authored by academia and industry.",
         {"rows": [{"n": _count_papers(session, affiliations, triples, venue=f"venue:{picked[5][0].lower()}", year_min=picked[5][1], year_max=picked[5][1], co_sector=("academia", "industry"))}],
          "scope": {"venue": f"venue:{picked[5][0].lower()}", "year": picked[5][1], "co_sector": ["academia", "industry"]}}),
        ("c5-venue_compare-1", "venue_compare",
         "Compare AAAI and IJCAI on Planning and reasoning papers (counts and shares).",
         {"rows": _venue_compare(session, "topic:planning-reasoning", "topic"),
          "scope": {"venues": ["venue:aaai", "venue:ijcai"], "entity_id": "topic:planning-reasoning", "entity_kind": "topic"}}),
        ("c5-combo-1", "multi_constraint",
         "How many AAAI 2024 papers had a Zhejiang University last author and at most 4 authors?",
         {"rows": [{"n": _count_papers(session, affiliations, triples, org_id=zju, venue="venue:aaai", year_min=2024, year_max=2024, author_position="last", team_size_max=4)}],
          "scope": {"org_id": zju, "venue": "venue:aaai", "year": 2024, "position": "last", "team_size_max": 4}}),
    ]
    return [{"id": cid, "question": q, "category": cat, "expect": exp} for cid, cat, q, exp in cases]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graph", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    load_dotenv(override=False)
    graph = json.loads(args.graph.read_bytes())
    assert graph["graph_version"] == "enriched-cb371912e308"
    affiliations = sorted({(r["organization_id"], r["paper_id"]) for r in graph["affiliation_observations"]})
    triples = sorted({(r["organization_id"], r["paper_id"], r["researcher_id"]) for r in graph["affiliation_observations"]})
    with GraphDatabase.driver("bolt://127.0.0.1:7690", auth=(os.getenv("NEO4J_USERNAME", "neo4j"), os.environ["NEO4J_PASSWORD"])) as driver:
        with driver.session(default_access_mode=READ_ACCESS, database="neo4j") as session:
            assert session.run("MATCH (p:Paper) RETURN count(p) AS n").single()["n"] == 13617
            for name, fn in (("capability-paraphrase-v1", build_paraphrase), ("capability-confirm-v5", build_confirm_v5)):
                cases = fn(session, affiliations, triples)
                assert len({c["question"] for c in cases}) == len(cases)
                (args.out / f"{name}.jsonl").write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cases))
                print(name, len(cases))


if __name__ == "__main__":
    main()
