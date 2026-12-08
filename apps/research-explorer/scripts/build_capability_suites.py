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


def build(session, affiliations, templates, seed, confirmation):
    rng = random.Random(seed)
    slots = [(venue, year) for venue in ("AAAI", "IJCAI") for year in range(2021, 2026)]
    for category, template in templates.items():
        repeats = (4 if category == "sector" else 1) if confirmation else 4
        sampled_countries = rng.sample(COUNTRIES, repeats)
        for i, (venue, year) in enumerate(rng.sample(slots, repeats)):
            country, org = sampled_countries[i], rng.choice(ORGS)
            question = template.format(venue=venue, year=year, country=country, org=org,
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
    args = parser.parse_args()
    load_dotenv(override=False)
    graph = json.loads(args.graph.read_bytes())
    assert graph["graph_version"] == "enriched-cb371912e308"
    affiliations = sorted({(row["organization_id"], row["paper_id"]) for row in graph["affiliation_observations"]})
    with GraphDatabase.driver("bolt://127.0.0.1:7690", auth=(os.getenv("NEO4J_USERNAME", "neo4j"), os.environ["NEO4J_PASSWORD"])) as driver:
        with driver.session(default_access_mode=READ_ACCESS, database="neo4j") as session:
            inventory = session.run("MATCH (p:Paper) RETURN count(p) AS papers").single()
            assert inventory["papers"] == 13617
            if args.confirm_v3:
                versions = (("capability-confirm-v3", CONFIRM_V3, 764231, True),)
            elif args.confirm_v2:
                versions = (("capability-confirm-v2", CONFIRM_V2, 409227, True),)
            else:
                versions = (
                    ("capability-dev-v1", DEV, 221208, False),
                    ("capability-confirm-v1", CONFIRM, 862208, True),
                )
            for name, templates, seed, confirmation in versions:
                cases = list(build(session, affiliations, templates, seed, confirmation))
                assert len({c["question"] for c in cases}) == len(cases)
                path = args.out / f"{name}.jsonl"
                path.write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cases))
                print(name, len(cases), dict(Counter(c["category"] for c in cases)))


if __name__ == "__main__":
    main()
