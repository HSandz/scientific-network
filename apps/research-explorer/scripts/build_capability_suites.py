"""Freeze the R22 development and confirmation questions using read-only Neo4j counts."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import random

from dotenv import load_dotenv
from neo4j import GraphDatabase, READ_ACCESS

# Neo4j does not store the byline triple table. Supply its distinct paper/org
# projection, then use independent Cypher for every count, rank and grouping.
MATCH = """
UNWIND $affiliations AS a
MATCH (o:Organization {id: a[0]}), (p:Paper {id: a[1]})-[:PUBLISHED_IN]->(v:Venue)
WHERE ($country IS NULL OR o.country_code = $country)
  AND ($sector IS NULL OR o.sector = $sector)
  AND ($venue IS NULL OR v.id = $venue)
  AND ($year IS NULL OR toInteger(p.year) = $year)
"""
PROJECTIONS = {
    "country_filter": "RETURN count(DISTINCT p) AS n",
    "country_rank": """AND o.country_code IS NOT NULL
        RETURN o.country_code AS id, count(DISTINCT p) AS n ORDER BY n DESC, id LIMIT 3""",
    "country_year": "RETURN toInteger(p.year) AS year, count(DISTINCT p) AS n ORDER BY year",
    "country_org": "RETURN o.id AS id, count(DISTINCT p) AS n ORDER BY n DESC, id LIMIT 3",
    "sector": "RETURN o.id AS id, count(DISTINCT p) AS n ORDER BY n DESC, id LIMIT 3",
}
COUNTRIES = ("Canada", "France", "Germany", "Japan", "South Korea", "United Kingdom", "United States", "Australia")
CODES = dict(zip(COUNTRIES, ("CA", "FR", "DE", "JP", "KR", "GB", "US", "AU"), strict=True))
ORGS = ("Peking University", "Nanjing University", "Carnegie Mellon University", "Stanford University")
DEV = {
    "country_filter": "How many {venue} {year} papers have a recorded affiliation in {country}?",
    "country_rank": "Rank the three countries with the highest paper counts at {venue} in {year}.",
    "country_year": "For {country}, give its paper count per year from 2021 through 2025.",
    "country_org": "Which three organizations based in {country} published the most papers at {venue} in {year}?",
    "sector": "Rank the top three {company} by number of papers at {venue} in {year}.",
    "author_position": "Count {venue} {year} papers where the last author is from {org}.",
    "team_size": "How many {venue} {year} papers had exactly two authors?",
    "citing_direction": "Which papers cite the {venue} {year} papers by {org}? I want the incoming citations.",
    "multi_country": "How many {venue} {year} papers had affiliations in more than one country on the same paper?",
}
CONFIRM = {
    "country_filter": "Give the number of papers at {venue} in {year} credited to institutions in {country}.",
    "country_rank": "For the {year} edition of {venue}, name the three leading countries by publications.",
    "country_year": "Show the yearly publication totals for {country}, covering all five collection years.",
    "country_org": "Give the three leading {country}-based institutions by output for {venue} {year}.",
    "sector": "For {venue} {year}, which three commercial firms contributed the most publications?",
    "author_position": "At {venue} in {year}, how many papers had an author from {org} in the first byline position?",
    "team_size": "Give the {venue} {year} publication count limited to teams of exactly three authors.",
    "citing_direction": "List citing papers pointing to publications from {org} at {venue} {year}.",
    "multi_country": "Count the papers with affiliations spanning at least two countries at {venue} in {year}.",
}
CONFIRM_V2 = {
    "country_filter": "At {venue} {year}, what is the total number of papers with at least one affiliation in {country}?",
    "country_rank": "Order the top three countries by the number of papers they contributed to {venue} {year}.",
    "country_year": "Break down the publication count for {country} by year, 2021–2025.",
    "country_org": "At {venue} in {year}, rank the three most prolific institutions located in {country}.",
    "sector": "Which three companies had the largest publication counts in the {year} {venue} proceedings?",
    "author_position": "Restrict the {venue} {year} publication count to papers whose lead author listed {org}.",
    "team_size": "At {venue} in {year}, how many papers were written by a single author?",
    "citing_direction": "Find papers that reference work from {org} published at {venue} in {year}. Who cites that work?",
    "multi_country": "For {venue} in {year}, how many papers were international by affiliation, with authors in different countries?",
}


CONFIRM_V3 = {
    "country_filter": "Count the {venue} papers from {year} with an institution in {country}.",
    "country_rank": "Which countries were the top three by paper count at {venue} in {year}?",
    "country_year": "Show the annual paper counts for affiliations in {country} from 2021 to 2025.",
    "country_org": "List the three institutions in {country} with the most papers at {venue} in {year}.",
    "sector": "For {venue} in {year}, list the three companies with the most papers.",
    "author_position": "How many {venue} papers in {year} name a first author affiliated with {org}?",
    "team_size": "How many papers at {venue} in {year} list exactly three authors?",
    "citing_direction": "Show papers that cite the {venue} work published by {org} in {year}.",
    "multi_country": "At {venue} in {year}, count the papers with institutional affiliations in multiple countries.",
}

CONFIRM_V4 = {
    "country_filter": "How many papers in {venue} {year} have an author affiliated with an institution in {country}?",
    "country_rank": "Which three countries led {venue} {year} in paper counts?",
    "country_year": "Provide the year-by-year paper counts for {country} from 2021 to 2025.",
    "country_org": "Name the top three organizations in {country} by paper count at {venue} in {year}.",
    "sector": "Which three {company} published the most papers at {venue} in {year}?",
    "author_position": "At {venue} in {year}, how many papers list a first author affiliated with {org}?",
    "team_size": "For {venue} in {year}, give the count of solo-authored papers (one author).",
    "citing_direction": "Identify the papers that cite {venue} {year} publications from {org}.",
    "multi_country": "At {venue} in {year}, how many papers include institutional affiliations from two or more countries?",
    "co_sector": "How many {venue} {year} publications involve collaboration between academia and industry?",
    "venue_compare": "Contrast AAAI with IJCAI on {entity} by paper count and share.",
}

DEV_V2_EXTRA = {
    "co_sector": (
        "How many {venue} {year} papers were co-authored by both academia and industry?",
        "Count the {venue} {year} papers with affiliations in both academia and industry.",
    ),
    "venue_compare": (
        "Compare AAAI and IJCAI on {entity} papers: give counts and shares.",
        "How do AAAI and IJCAI compare in {year} on {entity} papers by count and share?",
    ),
}

COMPARE_TOPICS = (
    ("topic:representation-learning", "Representation learning"),
    ("topic:multimodal", "Multimodal learning"),
    ("topic:graph-ml", "Graph machine learning"),
    ("topic:generative-modeling", "Generative modeling"),
    ("topic:efficient-systems", "Efficient machine learning systems"),
)
COMPARE_METHODS = (
    ("method:Q107750691", "graph neural networks"),
    ("method:3b092cae8d3d0380", "contrastive learning"),
    ("method:Q85810444", "Transformer"),
    ("method:Q114617315", "diffusion models"),
    ("method:13a94d2abc753266", "attention mechanism"),
)


def _exact_expect(session, affiliations, triples, category, venue, year, org, question, entity_spec=None):
    venue_id = f"venue:{venue.lower()}"
    if category == "author_position":
        position = "first" if ("first" in question or "lead" in question) else "last"
        org_row = session.run("MATCH (o:Organization {name: $org}) RETURN o.id AS id", org=org).single()
        assert org_row is not None, org
        org_id = org_row["id"]
        if position == "first":
            cypher = """
            UNWIND $triples AS t
            WITH t[0] AS oid, t[1] AS pid, t[2] AS rid
            WHERE oid = $org_id
            MATCH (r:Researcher {id: rid})-[a:AUTHORED]->(p:Paper {id: pid})-[:PUBLISHED_IN]->(v:Venue {id: $venue})
            WHERE toInteger(p.year) = $year AND a.byline_position = 1
            RETURN count(DISTINCT p) AS n
            """
        else:
            cypher = """
            MATCH (p:Paper)-[:PUBLISHED_IN]->(v:Venue {id: $venue})
            WHERE toInteger(p.year) = $year
            MATCH (r_all:Researcher)-[a_all:AUTHORED]->(p)
            WITH p, max(a_all.byline_position) AS max_pos
            MATCH (r:Researcher)-[a:AUTHORED]->(p)
            WHERE a.byline_position = max_pos AND [ $org_id, p.id, r.id ] IN $triples
            RETURN count(DISTINCT p) AS n
            """
        rows = [r.data() for r in session.run(cypher, triples=triples, org_id=org_id, venue=venue_id, year=year)]
        assert len(rows) == 1
        return {"rows": rows, "scope": {"venue": venue_id, "year": year, "org_id": org_id, "position": position}}
    if category == "team_size":
        team_size = 1 if ("single" in question or "solo" in question or "one author" in question) else 3 if "three" in question else 2
        cypher = """
        MATCH (p:Paper)-[:PUBLISHED_IN]->(v:Venue {id: $venue})
        WHERE toInteger(p.year) = $year AND toInteger(p.official_author_count) = $team_size
        RETURN count(DISTINCT p) AS n
        """
        rows = [r.data() for r in session.run(cypher, venue=venue_id, year=year, team_size=team_size)]
        assert len(rows) == 1 and rows[0]["n"] > 0, (venue_id, year, team_size, rows)
        return {"rows": rows, "scope": {"venue": venue_id, "year": year, "team_size": team_size}}
    if category == "citing_direction":
        org_row = session.run("MATCH (o:Organization {name: $org}) RETURN o.id AS id", org=org).single()
        assert org_row is not None, org
        org_id = org_row["id"]
        cypher = """
        UNWIND $affiliations AS a
        WITH a[0] AS oid, a[1] AS pid
        WHERE oid = $org_id
        MATCH (c:Paper)-[:CITES]->(p:Paper {id: pid})-[:PUBLISHED_IN]->(v:Venue {id: $venue})
        WHERE toInteger(p.year) = $year AND c.id <> p.id
        RETURN DISTINCT c.id AS id ORDER BY id
        """
        rows = [r.data() for r in session.run(cypher, affiliations=affiliations, org_id=org_id, venue=venue_id, year=year)]
        return {"rows": rows, "n": len(rows), "scope": {"venue": venue_id, "year": year, "org_id": org_id, "direction": "incoming"}}
    if category == "multi_country":
        cypher = """
        UNWIND $affiliations AS a
        MATCH (o:Organization {id: a[0]}), (p:Paper {id: a[1]})-[:PUBLISHED_IN]->(v:Venue {id: $venue})
        WHERE toInteger(p.year) = $year AND o.country_code IS NOT NULL
        WITH p, count(DISTINCT o.country_code) AS countries
        WHERE countries >= 2
        RETURN count(DISTINCT p) AS n
        """
        rows = [r.data() for r in session.run(cypher, affiliations=affiliations, venue=venue_id, year=year)]
        assert len(rows) == 1 and rows[0]["n"] > 0, (venue_id, year, rows)
        return {"rows": rows, "scope": {"venue": venue_id, "year": year, "multi_country": True}}
    if category == "co_sector":
        cypher = """
        UNWIND $affiliations AS a
        MATCH (o:Organization {id: a[0]}), (p:Paper {id: a[1]})-[:PUBLISHED_IN]->(v:Venue {id: $venue})
        WHERE toInteger(p.year) = $year AND o.sector IN ['academia', 'industry']
        WITH p, collect(DISTINCT o.sector) AS sectors
        WHERE size(sectors) = 2
        RETURN count(DISTINCT p) AS n
        """
        rows = [r.data() for r in session.run(cypher, affiliations=affiliations, venue=venue_id, year=year)]
        assert len(rows) == 1 and rows[0]["n"] > 0, (venue_id, year, rows)
        return {"rows": rows, "scope": {"venue": venue_id, "year": year, "co_sector": ["academia", "industry"]}}
    if category == "venue_compare":
        entity_id, _, entity_kind, cmp_year = entity_spec
        rel = "HAS_TOPIC" if entity_kind == "topic" else "USES_METHOD"
        label = "Topic" if entity_kind == "topic" else "Method"
        cypher = f"""
        MATCH (p:Paper)-[:PUBLISHED_IN]->(v:Venue)
        WHERE v.id IN ['venue:aaai', 'venue:ijcai'] AND ($year IS NULL OR toInteger(p.year) = $year)
        OPTIONAL MATCH (p)-[:{rel}]->(e:{label} {{id: $entity_id}})
        WITH v.id AS venue, count(DISTINCT p) AS total, count(DISTINCT CASE WHEN e IS NOT NULL THEN p END) AS n
        RETURN venue, n, total, round(toFloat(n) / total, 4) AS share
        ORDER BY venue
        """
        rows = [r.data() for r in session.run(cypher, entity_id=entity_id, year=cmp_year)]
        assert len(rows) == 2 and all(r["n"] > 0 for r in rows), (entity_spec, rows)
        scope = {"venues": ["venue:aaai", "venue:ijcai"], "entity_id": entity_id, "entity_kind": entity_kind}
        if cmp_year is not None:
            scope["year"] = cmp_year
        return {"rows": rows, "scope": scope}
    raise ValueError(category)


def build(session, affiliations, templates, seed, confirmation, *, exact=False, triples=()):
    rng = random.Random(seed)
    slots = [(venue, year) for venue in ("AAAI", "IJCAI") for year in range(2021, 2026)]
    for category, template in templates.items():
        if category == "venue_compare":
            specs = []
            if confirmation:
                specs.append((COMPARE_TOPICS[4][0], COMPARE_TOPICS[4][1], "topic", None))
                specs.append((COMPARE_METHODS[4][0], COMPARE_METHODS[4][1], "method", None))
            else:
                for idx in range(4):
                    tid, tname = COMPARE_TOPICS[idx]
                    specs.append((tid, tname, "topic", None if idx < 2 else 2021 + idx))
                for idx in range(4):
                    mid, mname = COMPARE_METHODS[idx]
                    specs.append((mid, mname, "method", None if idx < 2 else 2021 + idx))
            for i, spec in enumerate(specs):
                tmpl = template[0 if spec[3] is None else 1] if isinstance(template, tuple) else template
                question = tmpl.format(entity=spec[1], year=spec[3])
                expect = _exact_expect(session, affiliations, triples, category, "AAAI", spec[3] or 2021, ORGS[0], question, spec)
                yield {"id": f"{category}-{i+1}", "question": question, "category": category, "expect": expect}
            continue
        if isinstance(template, tuple):
            repeats = 8
        else:
            repeats = (1 if exact else 4 if category == "sector" else 1) if confirmation else 4
        sampled_countries = rng.sample(COUNTRIES, min(repeats, len(COUNTRIES)))
        for i, (venue, year) in enumerate(rng.sample(slots, repeats)):
            country, org = sampled_countries[i % len(sampled_countries)], rng.choice(ORGS)
            tmpl = template[i % len(template)] if isinstance(template, tuple) else template
            question = tmpl.format(venue=venue, year=year, country=country, org=org,
                                   company=("companies" if i % 2 == 0 else "industry organizations"))
            if category in PROJECTIONS:
                params = dict(
                    affiliations=affiliations,
                    country=CODES[country] if category in ("country_filter", "country_year", "country_org") else None,
                    sector="industry" if category == "sector" else None,
                    venue=f"venue:{venue.lower()}" if category != "country_year" else None,
                    year=year if category != "country_year" else None,
                )
                rows = [r.data() for r in session.run(MATCH + PROJECTIONS[category], **params)]
                assert rows and all(row["n"] > 0 for row in rows), (category, params.keys(), rows)
                assert len(rows) == (1 if category == "country_filter" else 5 if category == "country_year" else 3)
                expect = {"rows": rows, "scope": {k: v for k, v in params.items() if k != "affiliations" and v is not None}}
            elif exact:
                expect = _exact_expect(session, affiliations, triples, category, venue, year, org, question)
            else:
                expect = {"unsupported": category}
            yield {"id": f"{category}-{i+1}", "question": question, "category": category, "expect": expect}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graph", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    confirmation = parser.add_mutually_exclusive_group()
    confirmation.add_argument("--confirm-v2", action="store_true", help="write only the R22b confirmation set")
    confirmation.add_argument("--confirm-v3", action="store_true", help="write only the R22c confirmation set")
    confirmation.add_argument("--v2", action="store_true", help="write R24 capability-dev-v2 and capability-confirm-v4")
    args = parser.parse_args()
    load_dotenv(override=False)
    graph = json.loads(args.graph.read_bytes())
    assert graph["graph_version"] == "enriched-cb371912e308"
    affiliations = sorted({(row["organization_id"], row["paper_id"]) for row in graph["affiliation_observations"]})
    triples = sorted({(row["organization_id"], row["paper_id"], row["researcher_id"]) for row in graph["affiliation_observations"]})
    with GraphDatabase.driver("bolt://127.0.0.1:7690", auth=(os.getenv("NEO4J_USERNAME", "neo4j"), os.environ["NEO4J_PASSWORD"])) as driver:
        with driver.session(default_access_mode=READ_ACCESS, database="neo4j") as session:
            inventory = session.run("MATCH (p:Paper) RETURN count(p) AS papers").single()
            assert inventory["papers"] == 13617
            if args.v2:
                dev_v2_templates = {**DEV, **DEV_V2_EXTRA}
                versions = (
                    ("capability-dev-v2", dev_v2_templates, 221208, False, True),
                    ("capability-confirm-v4", CONFIRM_V4, 240812, True, True),
                )
            elif args.confirm_v3:
                versions = (("capability-confirm-v3", CONFIRM_V3, 764231, True, False),)
            elif args.confirm_v2:
                versions = (("capability-confirm-v2", CONFIRM_V2, 409227, True, False),)
            else:
                versions = (
                    ("capability-dev-v1", DEV, 221208, False, False),
                    ("capability-confirm-v1", CONFIRM, 862208, True, False),
                )
            for name, templates, seed, confirmation, exact in versions:
                cases = list(build(session, affiliations, templates, seed, confirmation, exact=exact, triples=triples))
                assert len({c["question"] for c in cases}) == len(cases)
                path = args.out / f"{name}.jsonl"
                path.write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cases))
                print(name, len(cases), dict(Counter(c["category"] for c in cases)))


if __name__ == "__main__":
    main()
