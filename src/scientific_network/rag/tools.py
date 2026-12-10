"""Closed, typed, read-only tool layer for GraphRAG and multi-hop reasoning (spec §6.3).

Tools:
  find, neighbors, path, papers, aggregate, rank, community, community_report, trend

Every graph query uses parameterized, read-only Cypher (neo4j.READ_ACCESS, bounded
timeouts and LIMITs) or an in-memory graph backend for Neo4j-free tests. Analytical
tools read precomputed artifacts under ``reports/final-exam/analysis-v2/`` and
``reports/final-exam/rag-v1/``. Every result carries evidence IDs and paper IDs.
"""

from __future__ import annotations

from collections import Counter, defaultdict, deque
import csv
import gzip
from itertools import combinations
import json
import os
from pathlib import Path
import re
from typing import Any, Callable, NoReturn, Protocol

from dotenv import load_dotenv
import neo4j
from neo4j import Query
from pydantic import BaseModel, Field

from scientific_network.enrich.load5 import ENRICHED_BOLT_PORT
from scientific_network.rag.affiliations import ATTRIBUTION_BASIS, ATTRIBUTION_NOTE, CORE_PAPERS, AffiliationIndex
from scientific_network.rag.countries import COUNTRY_NAMES, country_code
from scientific_network.rag.graph_evidence import (
    edge_dict,
    node_dict,
    paper_list_graph,
    papers_and_subjects_graph,
    ranked_graph,
    subject_graph,
)
from scientific_network.rag.on_demand_ppr import OnDemandPPRCompute

ALLOWED_LABELS: frozenset[str] = frozenset({
    "Researcher", "Paper", "Organization", "Topic", "Venue", "Method", "Task", "Dataset",
})

ALLOWED_RELATIONS: frozenset[str] = frozenset({
    "AUTHORED", "AFFILIATED_WITH", "PUBLISHED_IN", "CITES", "HAS_TOPIC", "SUBTOPIC_OF",
    "COAUTHORED_WITH", "COLLABORATED_WITH", "RESEARCHES_TOPIC", "CONTRIBUTES_TO_TOPIC",
    "USES_METHOD", "ADDRESSES_TASK", "USES_DATASET", "APPLIED_TO", "EVALUATED_ON",
    "PART_OF", "MEMBER_OF", "RELATED_TO",
})

SYMMETRIC_NEIGHBOR_RELATIONS = frozenset({"COAUTHORED_WITH", "COLLABORATED_WITH"})

COOCCURRENCE_PAIRS: dict[tuple[str, str], tuple[str, str, str]] = {
    ("Method", "Task"): ("USES_METHOD", "ADDRESSES_TASK", "APPLIED_TO"),
    ("Task", "Method"): ("ADDRESSES_TASK", "USES_METHOD", "APPLIED_TO"),
    ("Method", "Dataset"): ("USES_METHOD", "USES_DATASET", "EVALUATED_ON"),
    ("Dataset", "Method"): ("USES_DATASET", "USES_METHOD", "EVALUATED_ON"),
    ("Task", "Dataset"): ("ADDRESSES_TASK", "USES_DATASET", "EVALUATED_ON"),
    ("Dataset", "Task"): ("USES_DATASET", "ADDRESSES_TASK", "EVALUATED_ON"),
}


class ToolResult(BaseModel):
    """What every tool returns. Answers, tables, charts and graphs are drawn from this alone.

    An entity row has ``id``, ``name`` and ``type``. ``columns`` says which row keys a person
    reads and how to format them; ``chart`` says which of them to plot, if any.
    """

    tool: str
    args: dict[str, Any] = Field(default_factory=dict)
    rows: list[dict[str, Any]] = Field(default_factory=list)
    ids: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    paper_ids: list[str] = Field(default_factory=list)
    subgraph_nodes: list[dict[str, Any]] = Field(default_factory=list)
    subgraph_edges: list[dict[str, Any]] = Field(default_factory=list)
    source_kind: str = "graph"
    ambiguous: bool = False
    empty: bool = False
    note: str = ""
    #: What the rows are, so that answers and views need not guess from the tool name.
    result_kind: str = ""
    #: The row key the rows are ordered by, and its name for people.
    metric: str | None = None
    metric_label: str | None = None
    #: Size of the complete matching population; ``rows`` may show only part of it.
    total_count: int | None = None
    #: Distinct papers the result was computed over.
    population_papers: int | None = None
    #: "paper_affiliation" when organizations were credited through the per-paper triples.
    basis: str | None = None
    caveats: list[str] = Field(default_factory=list)
    #: The next entries after a short ranking, for comparison. They are not part of the result:
    #: they are not in ``ids`` and no later step receives them.
    context_rows: list[dict[str, Any]] = Field(default_factory=list)
    #: What the result is, in a few words.
    title: str = ""
    #: [{key, label, format}]. Formats: text, int, number, share (a 0-1 fraction),
    #: share_change (a difference of fractions) and times.
    columns: list[dict[str, str]] = Field(default_factory=list)
    #: {type: "bars" | "lines" | "change", ...}; empty when the rows are not worth plotting.
    chart: dict[str, Any] = Field(default_factory=dict)
    #: Facts about the result as a whole (for example a community's size).
    details: dict[str, Any] = Field(default_factory=dict)


_COLUMN_MEANINGS: dict[str, str] = {
    "rank": "position in the ordered result (1 is highest)",
    "name": "name of the entity or group",
    "type": "entity kind (Organization, Researcher, Paper, Method, Task, Dataset, Topic, Year, Sector)",
    "year": "publication year",
    "venue": "conference venue (AAAI or IJCAI)",
    "paper_count": "distinct matching papers",
    "total_papers": "total matching papers over the period",
    "citations": "citations received from papers inside this AAAI/IJCAI collection",
    "in_citations": "citations received from papers inside this AAAI/IJCAI collection",
    "in_corpus_citations": "citations received from papers inside this AAAI/IJCAI collection",
    "share": "fraction of matching papers relative to the denominator",
    "denominator": "denominator used to compute share",
    "share_delta": "change in share after the split year minus up to the split year",
    "share_change": "change in share from first year to last year in the period",
    "count_change": "change in paper count from first year to last year in the period",
    "slope_of_share": "linear yearly slope of paper share",
    "cagr_of_share": "compound annual growth rate of paper share",
    "lift": "personalized PageRank lift measuring specialization in the scope relative to overall prominence",
    "rca": "revealed comparative advantage in the scope",
    "ppr_score": "personalized PageRank score from the scope",
    "pagerank": "PageRank centrality in the network",
    "betweenness": "betweenness centrality in the network",
    "eigenvector": "eigenvector centrality in the network",
    "degree": "number of distinct neighbors in the network",
    "strength": "weighted degree (fractional collaboration weight)",
    "support_count": "distinct shared papers supporting this relationship",
    "relation": "stored or derived relationship type",
    "source_name": "source entity of the path hop",
    "target_name": "target entity of the path hop",
    "center_name": "starting entity queried",
    "papers_by_year": "distinct papers per year",
    "community": "network community assignment",
    "community_report": "AI-generated summary title of the community",
    "sector": "organization sector (academia, industry, government, nonprofit)",
    "country": "two-letter country code",
    "affiliations": "organizations listed by this researcher",
    "subject_papers": "papers on the scoped subject",
    "pre_papers": "subject papers up to the split year",
    "post_papers": "subject papers after the split year",
    "pre_share": "subject share of the organization's papers up to the split year",
    "post_share": "subject share of the organization's papers after the split year",
    "first_share": "share of papers in the first year of the period",
    "last_share": "share of papers in the last year of the period",
    "class": "5-year trend classification (rising, declining, emerging, stable)",
    "recent_window_papers": "papers in the recent 2024-2025 window",
    "claim": "AI-extracted finding from community reports",
    "excerpt": "matching abstract sentence, description, or report snippet",
}


def column_meaning(key: str, label: str = "") -> str:
    return _COLUMN_MEANINGS.get(key) or label or key


def enrich_column_meanings(columns: list[dict[str, str]]) -> list[dict[str, str]]:
    return [
        {**col, "meaning": col.get("meaning") or column_meaning(col.get("key", ""), col.get("label", ""))}
        for col in columns
    ]


def column(key: str, label: str, fmt: str = "text", meaning: str | None = None) -> dict[str, str]:
    return {"key": key, "label": label, "format": fmt, "meaning": meaning or column_meaning(key, label)}


def bars(value: str, label: str, fmt: str = "int") -> dict[str, Any]:
    return {"type": "bars", "value": value, "label": label, "format": fmt}


_METRIC_FORMATS = {
    "paper_count": "int", "citations": "int", "in_citations": "int", "in_corpus_citations": "int",
    "degree": "int", "support_count": "int", "total_papers": "int", "recent_window_papers": "int",
    "count_change": "int", "share": "share", "share_delta": "share_change", "share_change": "share_change",
    "slope_of_share": "share_change", "cagr_of_share": "share", "lift": "times",
}


def metric_column(key: str, label: str | None = None, meaning: str | None = None) -> dict[str, str]:
    resolved_label = label or METRIC_LABELS.get(key, key)
    return column(key, resolved_label, _METRIC_FORMATS.get(key, "number"), meaning=meaning)


CORPUS_YEARS = (2021, 2025)
#: A ranking shorter than this is shown beside the entries that come next.
CONTEXT_SIZE = 5
#: Up to this many named entities are a comparison; more are a set taken from an earlier step.
MAX_COMPARED = 5

#: Filters that select papers. Anything else is rejected, never silently ignored.
SECTORS = ("academia", "industry", "government", "nonprofit")
ALL_SUBJECT_FILTERS = ("topic_all", "method_all", "task_all", "dataset_all")
#: Papers shared by every listed organization (an author affiliated with each) or every listed researcher.
ALL_PARTY_FILTERS = ("organization_all", "researcher_all")
PAPER_FILTER_KEYS: frozenset[str] = frozenset({
    "topic_id", "method_id", "task_id", "dataset_id", "researcher_id", "organization_id",
    "venue", "year_min", "year_max", "query_text", "sector", "country", *ALL_SUBJECT_FILTERS, *ALL_PARTY_FILTERS,
    "author_position", "team_size", "team_size_min", "team_size_max",
    "citing_direction", "multi_country", "co_sector", "venue_compare",
})
SUBJECT_FILTER_KEYS: tuple[str, ...] = ("topic_id", "method_id", "task_id", "dataset_id", "query_text", *ALL_SUBJECT_FILTERS)
GROWTH_OPTION_KEYS: tuple[str, ...] = (
    "after_year", "only_increased", "min_post_total_papers", "min_post_subject_papers",
)
_VENUE_IDS = {
    "aaai": "venue:aaai",
    "ijcai": "venue:ijcai",
    "aaai conference on artificial intelligence": "venue:aaai",
    "international joint conference on artificial intelligence": "venue:ijcai",
}
_SUBJECT_REL = {
    "topic": "HAS_TOPIC", "method": "USES_METHOD", "task": "ADDRESSES_TASK", "dataset": "USES_DATASET",
}
_KIND_LABEL = {
    "paper": "Paper", "organization": "Organization", "researcher": "Researcher", "topic": "Topic",
    "method": "Method", "task": "Task", "dataset": "Dataset", "venue": "Venue",
}
GROUPINGS: tuple[str, ...] = (
    "year", "venue", "organization", "researcher", "topic", "method", "task", "dataset",
    "organization_year", "sector", "sector_year", "country", "country_year", "country_pair",
)
_PLURAL = {
    "organization": "organizations", "researcher": "researchers", "topic": "topics", "method": "methods",
    "task": "tasks", "dataset": "datasets", "venue": "venues", "year": "years",
    "sector": "sectors", "country": "countries", "country_pair": "country pairs",
}

_AGGREGATE_METRICS = {
    "paper_count": "paper_count", "papers": "paper_count", "count": "paper_count",
    "publications": "paper_count", "publication_count": "paper_count",
    "citations": "citations", "citation_count": "citations", "in_corpus_citations": "citations",
    "cited": "citations",
    "share": "share", "paper_share": "share", "publication_share": "share",
    "share_growth": "share_growth", "growth_in_share": "share_growth", "relative_growth": "share_growth",
    "count_growth": "count_growth", "absolute_growth": "count_growth",
}
METRIC_LABELS = {
    "paper_count": "Papers",
    "citations": "Citations inside the corpus",
    "share": "Share of papers",
    "share_delta": "Change in share",
    "count_delta_per_year": "Change in papers per year",
    "pagerank": "PageRank",
    "betweenness": "Betweenness centrality",
    "eigenvector": "Eigenvector centrality",
    "degree": "Distinct network neighbours",
    "strength": "Weighted degree (fractional)",
    "lift": "Lift of personalized PageRank",
    "ppr_score": "Personalized PageRank",
    "rca": "Revealed comparative advantage",
    "in_corpus_citations": "Citations inside the corpus",
    "in_citations": "Citations inside the corpus",
    "slope_of_share": "Yearly change in share",
    "share_change": "Change in share, first to last year",
    "count_change": "Change in papers, first to last year",
    "cagr_of_share": "Compound yearly growth of share",
    "total_papers": "Papers",
    "recent_window_papers": "Papers in the recent window",
    "support_count": "Supporting papers",
}
_RANK_MEASURES = {
    "pagerank": "pagerank", "page_rank": "pagerank", "influence": "pagerank", "centrality": "pagerank",
    "betweenness": "betweenness", "betweenness_centrality": "betweenness",
    "eigenvector": "eigenvector", "eigenvector_centrality": "eigenvector",
    "degree": "degree", "collaborators": "degree", "collaborator_count": "degree", "connections": "degree",
    "strength": "strength", "weighted_degree": "strength",
    "lift": "lift", "specialization": "lift", "specialisation": "lift",
    "rca": "rca", "revealed_comparative_advantage": "rca",
    "ppr": "ppr_score", "ppr_score": "ppr_score", "personalized_pagerank": "ppr_score",
    "paper_count": "paper_count", "publications": "paper_count", "publication_count": "paper_count",
    "papers": "paper_count",
    "citations": "citations", "citation_count": "citations", "in_corpus_citations": "citations",
}
_NETWORKS = {
    "N1": ("Researcher", "co-authorship network"),
    "N2": ("Organization", "organization collaboration network"),
    "N3": ("Paper", "citation network between corpus papers"),
    "N4": ("Mixed", "heterogeneous research network"),
}
TREND_SORTS = ("slope_of_share", "share_change", "count_change", "cagr_of_share", "total_papers", "recent_window_papers")
TREND_CLASSES = ("rising", "declining", "emerging")


class UnsupportedRequest(ValueError):
    """The graph or its analysis artifacts cannot answer this as asked."""


def _as_list(value: Any) -> list[str]:
    if isinstance(value, (list, tuple, set)):
        return [str(v["id"] if isinstance(v, dict) and "id" in v else v) for v in value if v]
    if isinstance(value, dict) and "id" in value:
        return [str(value["id"])]
    return [str(value)]


def venue_id(value: str) -> str:
    key = " ".join(str(value).strip().lower().split())
    key = key.removeprefix("venue:")
    if key not in _VENUE_IDS:
        raise UnsupportedRequest(f"Unknown venue {value!r}: the corpus holds only AAAI and IJCAI.")
    return _VENUE_IDS[key]


_VENUE_AND_YEAR_RE = re.compile(r"^(?:venue:)?\s*(aaai|ijcai)[\s:_'\-]+((?:19|20)\d{2})$", re.IGNORECASE)


def split_venue_year(filters: dict[str, Any]) -> dict[str, Any]:
    """A venue written with its year ("AAAI 2022") as a venue and a year restriction.

    Both are kept. A year that contradicts the year bounds already given is left as it is, so the
    value is refused as an unknown venue and neither restriction is silently chosen.
    """
    value = filters.get("venue")
    found = _VENUE_AND_YEAR_RE.match(value.strip()) if isinstance(value, str) else None
    if not found:
        return filters
    year = int(found.group(2))
    low, high = filters.get("year_min"), filters.get("year_max")
    try:
        if (low is not None and int(low) > year) or (high is not None and int(high) < year):
            return filters
    except (TypeError, ValueError):
        return filters
    return {**filters, "venue": found.group(1).upper(), "year_min": year, "year_max": year}


def _split_year_from_filters(flt: dict[str, Any], options: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], str]:
    """A comparison over time whose first year filter leaves nothing before the split.

    Such a call cannot be computed as written. Its first year can only mean "after the year
    before", so it is read that way, and the result says so. An explicit, different
    ``after_year`` is left alone.
    """
    start = flt.get("year_min")
    cutoff = int(options.get("after_year", 2022))
    if start is None or start <= cutoff or not CORPUS_YEARS[0] < start <= CORPUS_YEARS[1]:
        return flt, options, ""
    if "after_year" in options and int(options["after_year"]) != start - 1:
        return flt, options, ""
    return (
        {k: v for k, v in flt.items() if k != "year_min"},
        {**options, "after_year": start - 1},
        f"The filter year_min {start} was read as the split year: up to {start - 1} against {start} and later.",
    )


def normalize_filters(filters: dict[str, Any] | None) -> dict[str, Any]:
    """One canonical form of the paper filters.

    ID filters become lists (any of them matches; an empty list matches nothing). A venue becomes
    its ID. ``year``, ``after_year`` and ``before_year`` become the year bounds.
    """
    raw = {k: v for k, v in (filters or {}).items() if v is not None and v != ""}
    out: dict[str, Any] = {}
    if "year" in raw:
        year = raw.pop("year")
        raw.setdefault("year_min", year)
        raw.setdefault("year_max", year)
    if "after_year" in raw:
        raw.setdefault("year_min", int(raw.pop("after_year")) + 1)
    if "before_year" in raw:
        raw.setdefault("year_max", int(raw.pop("before_year")) - 1)
    venue = raw.pop("venue_id", None)
    if venue is not None:
        raw.setdefault("venue", venue)
    raw = split_venue_year(raw)
    unknown = sorted(set(raw) - PAPER_FILTER_KEYS)
    if unknown:
        raise UnsupportedRequest(
            f"Unsupported filter(s) {', '.join(unknown)}. Supported: {', '.join(sorted(PAPER_FILTER_KEYS))}."
        )
    for key, value in raw.items():
        if key.endswith(("_id", "_all")):
            values = _as_list(value)
            bad = [v for v in values if ":" not in v]
            if bad:
                raise UnsupportedRequest(f"{key} needs graph IDs; {bad[0]!r} was not matched to an entity.")
            if key.endswith("_all") and any(not v.startswith(f"{key.removesuffix('_all')}:") for v in values):
                raise UnsupportedRequest(f"{key} requires IDs of its declared entity kind.")
            out[key] = list(dict.fromkeys(values))
        elif key == "country":
            codes = [country_code(v) or v.removeprefix("country:").upper() for v in _as_list(value)]
            if not codes or any(code not in COUNTRY_NAMES for code in codes):
                raise UnsupportedRequest("country requires ISO 3166 two-letter codes such as GB, US, CN, DE or JP.")
            out[key] = list(dict.fromkeys(codes))
        elif key == "sector":
            sectors = [v.strip().lower() for v in _as_list(value)]
            if not sectors or any(sector not in SECTORS for sector in sectors):
                raise UnsupportedRequest(f"sector must be among {', '.join(SECTORS)}.")
            out[key] = list(dict.fromkeys(sectors))
        elif key == "venue":
            venues = [venue_id(v) for v in _as_list(value)]
            if "venue_compare" in raw and len(set(venues)) > 1:
                out[key] = sorted(set(venues))
            elif len(set(venues)) == 1:
                out[key] = venues[0]
        elif key == "author_position":
            pos = str(value).strip().lower()
            if pos not in ("first", "last"):
                raise UnsupportedRequest(f"author_position must be 'first' or 'last', not {value!r}.")
            out[key] = pos
        elif key in ("team_size", "team_size_min", "team_size_max"):
            out[key] = int(value)
        elif key == "citing_direction":
            direction = str(value).strip().lower()
            if direction != "incoming":
                raise UnsupportedRequest(
                    f"citing_direction must be 'incoming' (papers citing the matched papers), not {value!r}."
                )
            out[key] = "incoming"
        elif key == "multi_country":
            out[key] = bool(value)
        elif key == "co_sector":
            secs = [v.strip().lower() for v in _as_list(value)]
            if len(secs) < 2 or any(s not in SECTORS for s in secs):
                raise UnsupportedRequest(f"co_sector must list at least two sectors among {', '.join(SECTORS)}.")
            out[key] = list(dict.fromkeys(secs))
        elif key == "venue_compare":
            out[key] = bool(value)
        elif key in ("year_min", "year_max"):
            out[key] = int(value)
        else:
            out[key] = str(value).strip()
    if out.get("citing_direction") and len(out) == 1:
        raise UnsupportedRequest("citing_direction='incoming' needs other filters naming the cited papers, "
                                 "such as organization_id, researcher_id or a subject.")
    return out


def describe_scope(filters: dict[str, Any], names: dict[str, str] | None = None) -> str:
    """The filters in words, with entity names where known."""
    parts: list[str] = []
    for key, value in filters.items():
        if key.endswith("_id"):
            kind = key[:-3]
            shown = [(names or {}).get(v, v) for v in value]
            label = shown[0] if len(shown) == 1 else f"any of {len(shown)} {_PLURAL.get(kind, kind + 's')}"
            parts.append(f"{kind} {label}")
        elif key == "country":
            parts.append("affiliations in " + " or ".join(COUNTRY_NAMES.get(code, code) for code in value))
        elif key == "sector":
            parts.append(" or ".join(value) + " affiliation")
        elif key.endswith("_all"):
            parts.append("all of " + ", ".join((names or {}).get(entity, entity) for entity in value))
        elif key == "venue":
            if isinstance(value, list):
                parts.append(" vs ".join(v.removeprefix("venue:").upper() for v in value))
            else:
                parts.append(value.removeprefix("venue:").upper())
        elif key == "author_position":
            parts.append(f"{value} author from the matched organization or person")
        elif key == "team_size":
            parts.append(f"exactly {value} author" + ("" if int(value) == 1 else "s"))
        elif key == "team_size_min":
            parts.append(f"at least {value} authors")
        elif key == "team_size_max":
            parts.append(f"at most {value} authors")
        elif key == "citing_direction":
            parts.append("papers citing the matched papers")
        elif key == "multi_country":
            parts.append("affiliations in 2 or more countries")
        elif key == "co_sector":
            parts.append("co-authored across " + " and ".join(value))
        elif key == "query_text":
            parts.append(f"title containing '{value}'")
    lo, hi = filters.get("year_min"), filters.get("year_max")
    if lo is not None and lo == hi:
        parts.append(f"year {lo}")
    elif lo is not None and hi is not None:
        parts.append(f"years {lo} to {hi}")
    elif lo is not None:
        parts.append(f"{lo} or later")
    elif hi is not None:
        parts.append(f"{hi} or earlier")
    return ", ".join(parts)


def split_entity_ids(entity_ids: list[str]) -> dict[str, list[str]]:
    """entity IDs grouped by kind; the same kind means "any of", different kinds must all hold."""
    kinds: dict[str, list[str]] = defaultdict(list)
    for eid in dict.fromkeys(entity_ids):
        kind = str(eid).split(":", 1)[0]
        if kind not in _KIND_LABEL or ":" not in str(eid):
            raise UnsupportedRequest(f"{eid!r} is not a graph entity ID.")
        kinds[kind].append(str(eid))
    return dict(kinds)


_ACRONYM_SKIP = frozenset({"of", "the", "and", "for", "at", "de", "in", "on", "&"})


def name_acronym(name: str) -> str:
    words = [w for w in re.split(r"[\s\-–,]+", name) if w and w.lower() not in _ACRONYM_SKIP]
    return "".join(w[0] for w in words if w[0].isalpha()).upper() if len(words) >= 2 else ""


def match_tier(row: dict[str, Any], text: str, variants: set[str]) -> int:
    """0 exact name, 1 known spelling, 2 whole words inside the name, 3 any substring."""
    q_low = " ".join(re.sub(r"[-_]+", " ", text.strip().lower()).split())
    name = " ".join(re.sub(r"[-_]+", " ", str(row.get("name") or "").lower()).split())
    if name == q_low:
        return 0
    key = str(row.get("key") or "").strip().lower()
    surfaces = {str(x).lower() for x in row.get("surfaces") or []}
    if name in variants or key in variants or surfaces & variants:
        return 1
    if re.search(rf"(?<![a-z0-9]){re.escape(q_low)}(?![a-z0-9])", name):
        return 2
    return 3


class AttributionUnavailable(UnsupportedRequest):
    """The per-paper affiliation triples are not available, so organizations cannot be credited."""


class GraphBackend(Protocol):
    affiliations: AffiliationIndex | None

    def find_nodes(self, entity_type: str | None, text: str, limit: int = 10) -> list[dict[str, Any]]: ...
    def mention_nodes(self) -> list[dict[str, Any]]: ...
    def affiliation_groups(self, paper_ids: set[str] | None, filters: dict[str, Any]) -> dict[str, list[str]]: ...
    def country_paper_groups(self, paper_ids: set[str], filters: dict[str, Any], *, pairs: bool) -> dict[str, list[str]]: ...
    def country_coverage_note(self) -> str: ...
    def sector_paper_groups(self, paper_ids: set[str] | None = None) -> dict[str, list[str]]: ...
    def organization_subunits(self, parents: list[str]) -> set[tuple[str, str]]: ...
    def get_nodes_by_ids(self, node_ids: list[str]) -> list[dict[str, Any]]: ...
    def researcher_context(self, researcher_ids: list[str]) -> dict[str, dict[str, Any]]: ...
    def neighbors(
        self,
        node_ids: list[str],
        *,
        predicates: list[str] | None = None,
        target_labels: list[str] | None = None,
        direction: str = "both",
        min_support: int = 1,
    ) -> dict[str, Any]: ...
    def cooccurrence_partners(
        self,
        entity_id: str,
        entity_label: str,
        partner_label: str,
        *,
        year_min: int | None = None,
        year_max: int | None = None,
        venue: str | None = None,
        paper_ids: set[str] | None = None,
        min_papers: int = 1,
        limit: int = 50,
    ) -> list[dict[str, Any]]: ...
    def shortest_path(
        self,
        source_id: str,
        target_id: str,
        *,
        max_len: int = 4,
        predicates: list[str] | None = None,
        max_paths: int = 1,
        avoid_hubs: bool = False,
    ) -> dict[str, Any]: ...
    def matching_paper_ids(self, filters: dict[str, Any]) -> list[str]: ...
    def linked_paper_ids(self, kind: str, entity_ids: list[str]) -> set[str]: ...
    def paper_rows(self, paper_ids: list[str], *, sort: str = "citations", limit: int = 50) -> list[dict[str, Any]]: ...
    def paper_groups(self, paper_ids: list[str], by: str) -> dict[Any, list[str]]: ...
    def citation_counts(self, paper_ids: list[str]) -> dict[str, int]: ...
    def coauthored_paper_ids(self, first_id: str, second_id: str) -> list[str]: ...
    def induced_edges(self, node_ids: list[str], relations: list[str] | None = None) -> list[dict[str, Any]]: ...


class _AttributionMixin:
    affiliations: AffiliationIndex | None

    def attribution(self) -> AffiliationIndex:
        if self.affiliations is None:
            raise AttributionUnavailable(
                "Organization publication data (the per-paper affiliation index) is not available, "
                "so papers cannot be credited to organizations."
            )
        return self.affiliations

    def organization_paper_ids(self, organization_ids: list[str]) -> set[str]:
        index = self.attribution()
        return set().union(*(index.papers_of(o) for o in organization_ids)) if organization_ids else set()

    def _affiliation_metadata(self) -> dict[str, dict[str, Any]]:
        if not hasattr(self, "_affiliation_meta"):
            self._affiliation_meta = {row["id"]: row for row in self.mention_nodes() if row["label"] == "Organization"}
        return self._affiliation_meta

    def affiliation_groups(self, paper_ids: set[str] | None, filters: dict[str, Any]) -> dict[str, list[str]]:
        groups = self.attribution().group_by_organization(paper_ids)
        scope = {key: field for key, field in (("country", "country_code"), ("sector", "sector")) if key in filters}
        if not scope:
            return groups
        meta = self._affiliation_metadata()
        return {org: papers for org, papers in groups.items()
                if all(meta.get(org, {}).get(field) in filters[key] for key, field in scope.items())}

    def country_paper_groups(self, paper_ids: set[str], filters: dict[str, Any], *, pairs: bool) -> dict[str, list[str]]:
        meta = self._affiliation_metadata()
        groups: dict[str, set[str]] = defaultdict(set)
        wanted = set(filters.get("country", []))
        attributed = self.affiliation_groups(paper_ids, {k: v for k, v in filters.items() if k != "country"})
        for org, papers in attributed.items():
            code = meta.get(org, {}).get("country_code")
            if code in COUNTRY_NAMES and (pairs or not wanted or code in wanted):
                groups[code].update(papers)
        if pairs:
            by_paper: dict[str, list[str]] = defaultdict(list)
            for code in sorted(groups):
                for paper in groups[code]:
                    by_paper[paper].append(code)
            paired: dict[str, list[str]] = defaultdict(list)
            for paper, codes in by_paper.items():
                for pair in combinations(codes, 2):
                    if not wanted or wanted.intersection(pair):
                        paired["+".join(pair)].append(paper)
            return {pair: sorted(papers) for pair, papers in paired.items()}
        return {code: sorted(papers) for code, papers in groups.items()}

    def country_coverage_note(self) -> str:
        if not hasattr(self, "_country_coverage"):
            meta = self._affiliation_metadata()
            covered = {org for org, node in meta.items() if node.get("country_code") in COUNTRY_NAMES}
            papers = self.organization_paper_ids(sorted(covered))
            self._country_coverage = (
                f"{len(papers):,} of {CORE_PAPERS:,} papers have a recorded affiliation with a known country "
                f"({len(covered):,} of {len(meta):,} organizations). Country counts are lower bounds."
            )
        return self._country_coverage

    def sector_paper_groups(self, paper_ids: set[str] | None = None) -> dict[str, list[str]]:
        index = self.attribution()
        if not hasattr(self, "_sectors"):
            self._sectors = {
                row["id"]: row["sector"] for row in self.mention_nodes()
                if row.get("sector") in SECTORS
            }
        groups: dict[str, set[str]] = defaultdict(set)
        for organization, papers in index.group_by_organization(paper_ids).items():
            sector = self._sectors.get(organization)
            if sector is not None:
                groups[sector].update(papers)
        return {sector: sorted(papers) for sector, papers in groups.items()}



def _parse_surfaces(raw: Any) -> list[str]:
    if isinstance(raw, dict):
        return [str(k) for k in raw]
    if isinstance(raw, list):
        return [str(x) for x in raw]
    if isinstance(raw, str) and raw.startswith("{"):
        try:
            d = json.loads(raw)
            if isinstance(d, dict):
                return [str(k) for k in d]
        except json.JSONDecodeError:
            pass
    return []


def _stem_variants(text: str) -> set[str]:
    norm = re.sub(r"[-_]+", " ", text.strip().lower())
    t = " ".join(norm.split())
    out = {t, " ".join(text.strip().lower().split())}
    for cand in list(out):
        if cand.endswith("s") and not cand.endswith(("ss", "us", "is")):
            out.add(cand[:-1])
        else:
            out.add(cand + "s")
    for suffix in (" tasks", " task", " methods", " method", " models", " model"):
        if t.endswith(suffix) and len(t) > len(suffix) + 2:
            stem = t[: -len(suffix)].strip()
            out.add(stem)
            out.add(stem + "s")
    return out


def _edge_support(props: dict[str, Any]) -> int | None:
    value = props.get("support_count", props.get("support_paper_count"))
    return None if value is None else int(value)


def default_affiliation_index_path() -> Path:
    """The configured index, else the newest one built locally."""
    configured = os.environ.get("EXPLORER_AFFILIATION_INDEX_PATH")
    if configured:
        return Path(configured)
    root = Path(__file__).resolve().parents[3] / "data" / "processed"
    newest = root / "navigator-affiliations-v2" / "index.json.gz"
    return newest if newest.is_file() else root / "navigator-affiliations-v1" / "index.json.gz"


def _validate_label(label: str | None) -> str | None:
    if label is None:
        return None
    if label not in ALLOWED_LABELS:
        raise ValueError(f"Unsupported entity_type/label: {label!r}")
    return label


def _validate_predicates(predicates: list[str] | None) -> list[str] | None:
    if not predicates:
        return None
    cleaned = []
    for p in predicates:
        if p not in ALLOWED_RELATIONS:
            raise ValueError(f"Unsupported relationship predicate: {p!r}")
        if p not in cleaned:
            cleaned.append(p)
    return cleaned


class Neo4jToolBackend(_AttributionMixin):
    """Read-only Neo4j backend (default_access_mode=READ_ACCESS, query timeout, bounded results)."""

    #: Upper bound on the edge rows one neighbourhood read returns.
    NEIGHBOR_ROW_CAP = 20_000

    def __init__(
        self,
        uri: str | None = None,
        username: str | None = None,
        password: str | None = None,
        database: str = "neo4j",
        timeout: float = 15.0,
        affiliations: AffiliationIndex | None = None,
        load_environment: bool = True,
    ) -> None:
        if load_environment:
            load_dotenv(override=False)
        self.uri = uri or os.environ.get("EXPLORER_ENRICHED_NEO4J_URI") or f"bolt://127.0.0.1:{ENRICHED_BOLT_PORT}"
        self.username = username or os.environ.get("NEO4J_USERNAME", "neo4j")
        self.password = password if password is not None else os.environ.get("NEO4J_PASSWORD", "")
        self.database = database
        self.timeout = timeout
        self.affiliations = affiliations if affiliations is not None else AffiliationIndex.load(default_affiliation_index_path())
        self._driver: neo4j.Driver | None = None
        self._organization_names: list[tuple[str, str]] | None = None

    def _get_driver(self) -> neo4j.Driver:
        if self._driver is None:
            if not self.password:
                raise RuntimeError("NEO4J_PASSWORD is not configured.")
            self._driver = neo4j.GraphDatabase.driver(
                self.uri,
                auth=(self.username, self.password),
                connection_timeout=10.0,
                max_connection_pool_size=8,
            )
        return self._driver

    def close(self) -> None:
        if self._driver is not None:
            self._driver.close()
            self._driver = None

    def run_read(self, cypher: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        driver = self._get_driver()
        q = Query(cypher, timeout=self.timeout)
        with driver.session(database=self.database, default_access_mode=neo4j.READ_ACCESS) as session:
            return [dict(r) for r in session.run(q, parameters=params or {})]

    _FIND_RETURN = (
        "RETURN n.id AS id, labels(n)[0] AS label, n.name AS name, n.key AS key, "
        "       n.surfaces AS surfaces, n.year AS year, n.sector AS sector, n.country_code AS country_code, "
        "       n.openalex_id AS openalex_id, coalesce(n.paper_count, 0) AS paper_count, "
        "       n.wikipedia_url AS wikipedia_url "
    )

    def find_nodes(self, entity_type: str | None, text: str, limit: int = 10) -> list[dict[str, Any]]:
        label = _validate_label(entity_type)
        lim = max(1, min(int(limit), 200))
        q_low = " ".join(re.sub(r"[-_]+", " ", text.strip().lower()).split())
        variants = sorted(_stem_variants(text))
        lab_expr = f":{label}" if label else ""
        # Exact/key/surface/substring search via parameterized Cypher
        cypher = (
            f"MATCH (n{lab_expr}) "
            "WHERE NOT any(l IN labels(n) WHERE l STARTS WITH 'Rag') AND ("
            "      toLower(coalesce(n.name, '')) IN $variants "
            "   OR toLower(coalesce(n.key, '')) IN $variants "
            "   OR toLower(coalesce(n.name, '')) CONTAINS $q_low "
            "   OR toLower(coalesce(n.surfaces, '')) CONTAINS $q_low) "
            + self._FIND_RETURN +
            "ORDER BY "
            "  CASE WHEN toLower(coalesce(n.name, '')) = $q_low THEN 0 "
            "       WHEN toLower(coalesce(n.name, '')) IN $variants OR toLower(coalesce(n.key, '')) IN $variants THEN 1 "
            "       ELSE 2 END, "
            "  paper_count DESC, id ASC "
            "LIMIT $limit"
        )
        rows = self.run_read(cypher, {"q_low": q_low, "variants": variants, "limit": lim})
        for r in rows:
            r["surfaces"] = _parse_surfaces(r.get("surfaces"))
        return rows

    def mention_nodes(self) -> list[dict[str, Any]]:
        rows = self.run_read(
            "MATCH (n) WHERE any(label IN labels(n) WHERE label IN $labels) "
            + self._FIND_RETURN + "ORDER BY id LIMIT 100000",
            {"labels": sorted(ALLOWED_LABELS - {"Paper"})},
        )
        for row in rows:
            row["surfaces"] = _parse_surfaces(row.get("surfaces"))
        return rows

    def _affiliation_metadata(self) -> dict[str, dict[str, Any]]:
        if not hasattr(self, "_affiliation_meta"):
            rows = self.run_read(
                "MATCH (o:Organization) RETURN o.id AS id, o.country_code AS country_code, o.sector AS sector", {},
            )
            self._affiliation_meta = {row["id"]: row for row in rows}
        return self._affiliation_meta

    def organization_subunits(self, parents: list[str]) -> set[tuple[str, str]]:
        return {(row["parent"], row["child"]) for row in self.run_read(
            "MATCH (child:Organization)-[:PART_OF]->(parent:Organization) "
            "WHERE parent.id IN $ids RETURN DISTINCT parent.id AS parent, child.id AS child LIMIT 10000",
            {"ids": parents},
        )}

    def organization_names(self) -> list[tuple[str, str]]:
        if self._organization_names is None:
            self._organization_names = [
                (r["id"], r["name"] or "")
                for r in self.run_read("MATCH (o:Organization) RETURN o.id AS id, o.name AS name")
            ]
        return self._organization_names

    def get_nodes_by_ids(self, node_ids: list[str]) -> list[dict[str, Any]]:
        if not node_ids:
            return []
        wanted = list(dict.fromkeys(node_ids))[:20_000]
        by_label: dict[str, list[str]] = defaultdict(list)
        for nid in wanted:
            by_label[_KIND_LABEL.get(nid.split(":", 1)[0], "")].append(nid)
        found: dict[str, dict[str, Any]] = {}
        for label, ids in by_label.items():
            lab_expr = f":{label}" if label else ""
            for row in self.run_read(
                f"MATCH (n{lab_expr}) WHERE n.id IN $ids "
                "RETURN n.id AS id, labels(n)[0] AS label, n.name AS name, n.year AS year, "
                "       n.sector AS sector, n.country_code AS country_code, n.wikipedia_url AS wikipedia_url, "
                "       coalesce(n.paper_count, 0) AS paper_count",
                {"ids": ids},
            ):
                found[row["id"]] = row
        return [found[i] for i in wanted if i in found]

    def researcher_context(self, researcher_ids: list[str]) -> dict[str, dict[str, Any]]:
        if not researcher_ids:
            return {}
        rows = self.run_read(
            "MATCH (r:Researcher) WHERE r.id IN $ids "
            "OPTIONAL MATCH (r)-[:AFFILIATED_WITH]->(o:Organization) "
            "OPTIONAL MATCH (r)-[:AUTHORED]->(p:Paper) "
            "WITH r, collect(DISTINCT o.name)[0..3] AS orgs, count(DISTINCT p) AS papers "
            "RETURN r.id AS id, orgs, papers",
            {"ids": researcher_ids[:200]},
        )
        return {r["id"]: {"affiliations": r["orgs"], "paper_count": int(r["papers"])} for r in rows}

    def neighbors(
        self,
        node_ids: list[str],
        *,
        predicates: list[str] | None = None,
        target_labels: list[str] | None = None,
        direction: str = "both",
        min_support: int = 1,
    ) -> dict[str, Any]:
        preds = _validate_predicates(predicates)
        t_labs = [_validate_label(l) for l in (target_labels or []) if l]
        centers = {n["id"]: n for n in self.get_nodes_by_ids(node_ids)}
        if not centers:
            return {"centers": {}, "rows": []}

        relations = preds or sorted(ALLOWED_RELATIONS)
        rel_pat = "|".join(relations)
        symmetric = sorted(SYMMETRIC_NEIGHBOR_RELATIONS.intersection(relations))
        directional = direction in ("outgoing", "incoming")
        if direction == "outgoing" and not symmetric:
            pat = f"-[r:{rel_pat}]->"
        elif direction == "incoming" and not symmetric:
            pat = f"<-[r:{rel_pat}]-"
        else:
            pat = f"-[r:{rel_pat}]-"

        where_parts = ["c.id IN $ids", "coalesce(r.support_count, r.support_paper_count, 1) >= $min_support"]
        params: dict[str, Any] = {"ids": list(centers), "min_support": int(min_support), "limit": self.NEIGHBOR_ROW_CAP}
        if symmetric and directional:
            # The stored orientation of a symmetric pair has no query meaning.
            endpoint = "startNode" if direction == "outgoing" else "endNode"
            where_parts.append(f"(type(r) IN $symmetric OR {endpoint}(r) = c)")
            params["symmetric"] = symmetric
        if t_labs:
            where_parts.append("labels(nb)[0] IN $target_labels")
            params["target_labels"] = t_labs

        labels = {c.get("label") for c in centers.values()}
        center_label = f":{labels.pop()}" if len(labels) == 1 else ""
        cypher = (
            f"MATCH (c{center_label}){pat}(nb) "
            f"WHERE {' AND '.join(where_parts)} "
            "RETURN c.id AS center_id, type(r) AS relation, startNode(r).id AS source_id, endNode(r).id AS target_id, "
            "       r.edge_id AS edge_id, coalesce(r.support_count, r.support_paper_count) AS support_count, "
            "       r.fractional_weight AS fractional_weight, r.evidence_ids AS evidence_ids, "
            "       r.support_paper_ids AS support_paper_ids, r.evidence_kind AS evidence_kind, "
            "       nb.id AS neighbor_id, labels(nb)[0] AS neighbor_label, nb.name AS neighbor_name, "
            "       nb.year AS neighbor_year, nb.sector AS neighbor_sector, nb.country_code AS neighbor_country_code "
            "ORDER BY coalesce(support_count, 1) DESC, neighbor_id ASC, center_id ASC "
            "LIMIT $limit"
        )
        return {"centers": centers, "rows": self.run_read(cypher, params)}

    def cooccurrence_partners(
        self,
        entity_id: str,
        entity_label: str,
        partner_label: str,
        *,
        year_min: int | None = None,
        year_max: int | None = None,
        venue: str | None = None,
        paper_ids: set[str] | None = None,
        min_papers: int = 1,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        _validate_label(entity_label)
        _validate_label(partner_label)
        spec = COOCCURRENCE_PAIRS.get((entity_label, partner_label))
        if spec is None:
            return []
        rel_in, rel_out, _ = spec
        lim = max(1, min(int(limit), 200))
        where_parts = []
        params: dict[str, Any] = {"id": entity_id, "min_papers": int(min_papers), "limit": lim}
        if paper_ids is not None:
            where_parts.append("p.id IN $papers")
            params["papers"] = sorted(paper_ids)
        if year_min is not None:
            where_parts.append("toInteger(p.year) >= $year_min")
            params["year_min"] = int(year_min)
        if year_max is not None:
            where_parts.append("toInteger(p.year) <= $year_max")
            params["year_max"] = int(year_max)
        if venue:
            where_parts.append("EXISTS { MATCH (p)-[:PUBLISHED_IN]->(v:Venue) WHERE toLower(v.name) CONTAINS $venue_q OR v.id = $venue_id }")
            params["venue_q"] = venue.strip().lower()
            params["venue_id"] = f"venue:{venue.strip().lower()}"
        where_clause = ("WHERE " + " AND ".join(where_parts)) if where_parts else ""
        cypher = (
            f"MATCH (a:{entity_label} {{id: $id}})<-[:{rel_in}]-(p:Paper)-[:{rel_out}]->(b:{partner_label}) "
            f"{where_clause} "
            "WITH b, collect(DISTINCT p.id) AS paper_ids, collect(DISTINCT toInteger(p.year)) AS years "
            "WHERE size(paper_ids) >= $min_papers "
            "RETURN b.id AS id, labels(b)[0] AS label, b.name AS name, size(paper_ids) AS shared_papers, "
            "       paper_ids[0..25] AS paper_ids, years "
            "ORDER BY shared_papers DESC, id ASC LIMIT $limit"
        )
        return self.run_read(cypher, params)

    def shortest_path(
        self,
        source_id: str,
        target_id: str,
        *,
        max_len: int = 4,
        predicates: list[str] | None = None,
        max_paths: int = 1,
        avoid_hubs: bool = False,
    ) -> dict[str, Any]:
        preds = _validate_predicates(predicates)
        hops = max(1, min(int(max_len), 4))
        rel_pat = ("|" .join(preds)) if preds else "|".join(sorted(ALLOWED_RELATIONS))
        cap = max(1, min(int(max_paths), 3))
        if source_id == target_id:
            nodes = self.get_nodes_by_ids([source_id])
            return {"found": bool(nodes), "nodes": nodes, "edges": []}
        hub_filter = "WHERE none(n IN nodes(p)[1..-1] WHERE n:Topic OR n:Venue) " if avoid_hubs else ""
        cypher = (
            f"MATCH (a {{id: $src}}), (b {{id: $dst}}), "
            f"p = allShortestPaths((a)-[r:{rel_pat}*1..{hops}]-(b)) "
            + hub_filter +
            "WITH p ORDER BY [e IN relationships(p) | e.edge_id] LIMIT $limit "
            "RETURN [n IN nodes(p) | {id: n.id, label: labels(n)[0], name: n.name, year: n.year}] AS nodes, "
            "       [e IN relationships(p) | {edge_id: e.edge_id, relation: type(e), source: startNode(e).id, target: endNode(e).id, "
            "                                    support_count: coalesce(e.support_count, e.support_paper_count), evidence_ids: e.evidence_ids}] AS edges "
        )
        rows = self.run_read(cypher, {"src": source_id, "dst": target_id, "limit": cap})
        if not rows:
            return {"found": False, "nodes": [], "edges": []}
        return {"found": True, **rows[0], "alternatives": rows[1:]}

    def matching_paper_ids(self, filters: dict[str, Any]) -> list[str]:
        """Every paper matching the normalized filters. IDs only, so the whole population is cheap."""
        where_parts: list[str] = []
        params: dict[str, Any] = {}
        for key, label, relation in (
            ("topic_id", "Topic", "HAS_TOPIC"), ("method_id", "Method", "USES_METHOD"),
            ("task_id", "Task", "ADDRESSES_TASK"), ("dataset_id", "Dataset", "USES_DATASET"),
        ):
            if key in filters:
                where_parts.append(
                    f"EXISTS {{ MATCH (p)-[:{relation}]->(x:{label}) WHERE x.id IN ${key} }}"
                )
                params[key] = filters[key]
        for key in ALL_SUBJECT_FILTERS:
            if key in filters:
                kind = key.removesuffix("_all")
                where_parts.append(
                    f"ALL(id IN ${key} WHERE EXISTS {{ MATCH (p)-[:{_SUBJECT_REL[kind]}]->(n:{_KIND_LABEL[kind]}) "
                    "WHERE n.id = id })"
                )
                params[key] = filters[key]
        if "country" in filters:
            groups = self.affiliation_groups(None, filters)
            where_parts.append("p.id IN $country_papers")
            params["country_papers"] = sorted({p for papers in groups.values() for p in papers})
        elif "sector" in filters:
            groups = self.sector_paper_groups()
            where_parts.append("p.id IN $sector_papers")
            params["sector_papers"] = sorted({p for sector in filters["sector"] for p in groups.get(sector, [])})
        if "researcher_id" in filters:
            where_parts.append("EXISTS { MATCH (a:Researcher)-[:AUTHORED]->(p) WHERE a.id IN $researcher_id }")
            params["researcher_id"] = filters["researcher_id"]
        if "organization_id" in filters:
            where_parts.append("p.id IN $organization_papers")
            params["organization_papers"] = sorted(self.organization_paper_ids(filters["organization_id"]))
        if "organization_all" in filters:
            shared = set.intersection(*(self.organization_paper_ids([o]) for o in filters["organization_all"]))
            where_parts.append("p.id IN $organization_all_papers")
            params["organization_all_papers"] = sorted(shared)
        if "researcher_all" in filters:
            where_parts.append(
                "ALL(rid IN $researcher_all WHERE EXISTS { MATCH (a:Researcher)-[:AUTHORED]->(p) WHERE a.id = rid })"
            )
            params["researcher_all"] = filters["researcher_all"]
        if "venue" in filters:
            if isinstance(filters["venue"], list):
                where_parts.append("EXISTS { MATCH (p)-[:PUBLISHED_IN]->(v:Venue) WHERE v.id IN $venue }")
            else:
                where_parts.append("EXISTS { MATCH (p)-[:PUBLISHED_IN]->(v:Venue) WHERE v.id = $venue }")
            params["venue"] = filters["venue"]
        if "team_size" in filters:
            where_parts.append("toInteger(p.official_author_count) = $team_size")
            params["team_size"] = int(filters["team_size"])
        if "team_size_min" in filters:
            where_parts.append("toInteger(p.official_author_count) >= $team_size_min")
            params["team_size_min"] = int(filters["team_size_min"])
        if "team_size_max" in filters:
            where_parts.append("toInteger(p.official_author_count) <= $team_size_max")
            params["team_size_max"] = int(filters["team_size_max"])
        if filters.get("multi_country"):
            where_parts.append("p.id IN $multi_country_papers")
            params["multi_country_papers"] = sorted(
                {p for papers in self.country_paper_groups(None, {}, pairs=True).values() for p in papers}
            )
        if "co_sector" in filters:
            groups = self.sector_paper_groups()
            co_papers = set.intersection(*(set(groups.get(s, [])) for s in filters["co_sector"]))
            where_parts.append("p.id IN $co_sector_papers")
            params["co_sector_papers"] = sorted(co_papers)
        if "year_min" in filters:
            where_parts.append("toInteger(p.year) >= $year_min")
            params["year_min"] = filters["year_min"]
        if "year_max" in filters:
            where_parts.append("toInteger(p.year) <= $year_max")
            params["year_max"] = filters["year_max"]
        if "query_text" in filters:
            where_parts.append("toLower(coalesce(p.name, '')) CONTAINS $q_low")
            params["q_low"] = filters["query_text"].lower()
        where = ("WHERE " + " AND ".join(where_parts) + " ") if where_parts else ""
        pids = [r["id"] for r in self.run_read(f"MATCH (p:Paper) {where}RETURN p.id AS id ORDER BY id", params)]
        if "author_position" in filters and pids:
            if filters["author_position"] == "first":
                pos_cypher = (
                    "MATCH (r:Researcher)-[a:AUTHORED]->(p:Paper) WHERE p.id IN $pids AND a.byline_position = 1 "
                    "RETURN p.id AS pid, collect(DISTINCT r.id) AS rids"
                )
            else:
                pos_cypher = (
                    "MATCH (r_all:Researcher)-[a_all:AUTHORED]->(p:Paper) WHERE p.id IN $pids "
                    "WITH p, max(a_all.byline_position) AS max_pos "
                    "MATCH (r:Researcher)-[a:AUTHORED]->(p) WHERE a.byline_position = max_pos "
                    "RETURN p.id AS pid, collect(DISTINCT r.id) AS rids"
                )
            rows = self.run_read(pos_cypher, {"pids": pids})
            wanted_rids = set(filters["researcher_id"]) if "researcher_id" in filters else None
            if "organization_id" in filters:
                at_org = self.attribution().researchers_at(filters["organization_id"], pids)
                paper_rids: dict[str, set[str]] = defaultdict(set)
                for rid, rpids in at_org.items():
                    for pid in rpids:
                        paper_rids[pid].add(rid)
                pids = sorted(
                    row["pid"] for row in rows
                    if (paper_rids.get(row["pid"], set()) & (set(row["rids"]) if wanted_rids is None else (set(row["rids"]) & wanted_rids)))
                )
            elif wanted_rids is not None:
                pids = sorted(row["pid"] for row in rows if wanted_rids.intersection(row["rids"]))
            else:
                pids = sorted(row["pid"] for row in rows if row["rids"])
        if filters.get("citing_direction") == "incoming":
            if not pids:
                return []
            citing_rows = self.run_read(
                "MATCH (c:Paper)-[:CITES]->(p:Paper) WHERE p.id IN $pids AND c.id <> p.id "
                "RETURN DISTINCT c.id AS id ORDER BY id",
                {"pids": pids},
            )
            return [r["id"] for r in citing_rows]
        return pids

    def linked_paper_ids(self, kind: str, entity_ids: list[str]) -> set[str]:
        """Papers linked to any of the entities, all of one kind."""
        if kind == "paper":
            return set(entity_ids)
        if kind == "organization":
            return self.organization_paper_ids(entity_ids)
        if kind == "researcher":
            pattern = "(e:Researcher)-[:AUTHORED]->(p:Paper)"
        elif kind == "venue":
            pattern = "(p:Paper)-[:PUBLISHED_IN]->(e:Venue)"
        else:
            pattern = f"(p:Paper)-[:{_SUBJECT_REL[kind]}]->(e:{_KIND_LABEL[kind]})"
        rows = self.run_read(f"MATCH {pattern} WHERE e.id IN $ids RETURN DISTINCT p.id AS id", {"ids": entity_ids})
        return {r["id"] for r in rows}

    def paper_rows(self, paper_ids: list[str], *, sort: str = "citations", limit: int = 50) -> list[dict[str, Any]]:
        if not paper_ids:
            return []
        order = "year DESC, in_citations DESC, id ASC" if sort == "recent" else "in_citations DESC, year DESC, id ASC"
        cypher = (
            "MATCH (p:Paper) WHERE p.id IN $ids "
            "OPTIONAL MATCH (citing:Paper)-[:CITES]->(p) "
            "WITH p, count(DISTINCT citing) AS in_citations "
            "WITH p, in_citations, p.id AS id, toInteger(p.year) AS year "
            f"ORDER BY {order} LIMIT $limit "
            "OPTIONAL MATCH (p)-[:PUBLISHED_IN]->(pv:Venue) "
            "RETURN p.id AS id, p.name AS title, toInteger(p.year) AS year, pv.id AS venue_id, pv.name AS venue, "
            "       p.doi AS doi, p.official_url AS official_url, in_citations "
            f"ORDER BY {order}"
        )
        return self.run_read(cypher, {"ids": list(paper_ids), "limit": max(1, int(limit))})

    def paper_groups(self, paper_ids: list[str], by: str) -> dict[Any, list[str]]:
        if not paper_ids:
            return {}
        if by == "year":
            query = "MATCH (p:Paper) WHERE p.id IN $ids RETURN toInteger(p.year) AS key, collect(p.id) AS pids"
        else:
            pattern = {
                "venue": "(p)-[:PUBLISHED_IN]->(g:Venue)",
                "researcher": "(p)<-[:AUTHORED]-(g:Researcher)",
                **{k: f"(p)-[:{rel}]->(g:{_KIND_LABEL[k]})" for k, rel in _SUBJECT_REL.items()},
            }[by]
            query = (
                f"MATCH (p:Paper) WHERE p.id IN $ids MATCH {pattern} "
                "RETURN g.id AS key, collect(DISTINCT p.id) AS pids"
            )
        return {r["key"]: r["pids"] for r in self.run_read(query, {"ids": list(paper_ids)}) if r["key"] is not None}

    def citation_counts(self, paper_ids: list[str]) -> dict[str, int]:
        if not paper_ids:
            return {}
        rows = self.run_read(
            "MATCH (citing:Paper)-[:CITES]->(p:Paper) WHERE p.id IN $ids "
            "RETURN p.id AS id, count(DISTINCT citing) AS n",
            {"ids": list(paper_ids)},
        )
        return {r["id"]: int(r["n"]) for r in rows}

    def coauthored_paper_ids(self, first_id: str, second_id: str) -> list[str]:
        rows = self.run_read(
            "MATCH (:Researcher {id: $a})-[:AUTHORED]->(p:Paper)<-[:AUTHORED]-(:Researcher {id: $b}) "
            "RETURN DISTINCT p.id AS id ORDER BY id",
            {"a": first_id, "b": second_id},
        )
        return [r["id"] for r in rows]

    def induced_edges(self, node_ids: list[str], relations: list[str] | None = None) -> list[dict[str, Any]]:
        """The stored edges whose two ends are both among ``node_ids``."""
        ids = list(dict.fromkeys(node_ids))[:200]
        if len(ids) < 2:
            return []
        preds = _validate_predicates(relations) or sorted(ALLOWED_RELATIONS)
        by_label: dict[str, list[str]] = defaultdict(list)
        for nid in ids:
            by_label[_KIND_LABEL.get(nid.split(":", 1)[0], "")].append(nid)
        edges: list[dict[str, Any]] = []
        for label, group in by_label.items():
            lab_expr = f":{label}" if label else ""
            edges.extend(self.run_read(
                f"MATCH (a{lab_expr})-[r:{'|'.join(preds)}]->(b) WHERE a.id IN $sources AND b.id IN $ids "
                "RETURN r.edge_id AS edge_id, type(r) AS relation, a.id AS source, b.id AS target, "
                "       coalesce(r.support_count, r.support_paper_count) AS support_count",
                {"sources": group, "ids": ids},
            ))
        return sorted(edges, key=lambda e: str(e["edge_id"]))


class InMemoryGraphBackend(_AttributionMixin):
    """Neo4j-free in-memory graph backend over a graph.json dictionary for fast offline tests."""

    PATH_STATE_CAP = 20_000

    def __init__(self, graph: dict[str, Any], affiliations: AffiliationIndex | None = None) -> None:
        if affiliations is None and graph.get("affiliation_observations") is not None:
            affiliations = AffiliationIndex.from_graph(graph)
        self.affiliations = affiliations
        self.nodes: dict[str, dict[str, Any]] = {n["id"]: n for n in graph.get("nodes", [])}
        self.edges: list[dict[str, Any]] = list(graph.get("edges", []))
        self.out_edges: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.in_edges: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.paper_venue: dict[str, tuple[str, str]] = {}
        self.paper_citations: Counter = Counter()
        for e in self.edges:
            if e.get("validation_status", "accepted") != "accepted":
                continue
            self.out_edges[e["source_id"]].append(e)
            self.in_edges[e["target_id"]].append(e)
            if e["relation"] == "PUBLISHED_IN":
                vn = self.nodes.get(e["target_id"]) or {}
                self.paper_venue[e["source_id"]] = (e["target_id"], vn.get("name", ""))
            elif e["relation"] == "CITES":
                self.paper_citations[e["target_id"]] += 1

    def find_nodes(self, entity_type: str | None, text: str, limit: int = 10) -> list[dict[str, Any]]:
        label = _validate_label(entity_type)
        q_low = " ".join(re.sub(r"[-_]+", " ", text.strip().lower()).split())
        variants = _stem_variants(text)
        scored: list[tuple[int, int, str, dict[str, Any]]] = []
        for nid, n in self.nodes.items():
            if label and n["label"] != label:
                continue
            props = n.get("properties") or {}
            name_l = str(n["name"]).strip().lower()
            key_l = str(props.get("key") or "").strip().lower()
            surfs = _parse_surfaces(props.get("surfaces"))
            surfs_l = {s.lower() for s in surfs}
            if name_l == q_low:
                rank = 0
            elif name_l in variants or key_l in variants or (surfs_l & variants):
                rank = 1
            elif q_low in name_l or any(q_low in s for s in surfs_l):
                rank = 2
            else:
                continue
            pc = int(props.get("paper_count") or 0)
            scored.append((rank, -pc, nid, {
                "id": nid,
                "label": n["label"],
                "name": n["name"],
                "key": props.get("key"),
                "surfaces": surfs,
                "year": props.get("year"),
                "sector": props.get("sector"),
                "country_code": props.get("country_code"),
                "openalex_id": props.get("openalex_id"),
                "paper_count": pc,
                "wikipedia_url": props.get("wikipedia_url"),
            }))
        scored.sort(key=lambda x: (x[0], x[1], x[2]))
        return [x[3] for x in scored[:limit]]

    def mention_nodes(self) -> list[dict[str, Any]]:
        return [
            {"id": node["id"], "label": node["label"], "name": node["name"],
             "key": (node.get("properties") or {}).get("key"),
             "surfaces": _parse_surfaces((node.get("properties") or {}).get("surfaces")),
             "paper_count": (node.get("properties") or {}).get("paper_count", 0),
             "sector": (node.get("properties") or {}).get("sector"),
             "country_code": (node.get("properties") or {}).get("country_code")}
            for node in self.nodes.values() if node["label"] in ALLOWED_LABELS - {"Paper"}
        ]

    def organization_subunits(self, parents: list[str]) -> set[tuple[str, str]]:
        return {
            (parent, edge["source_id"]) for parent in parents for edge in self.in_edges.get(parent, [])
            if edge["relation"] == "PART_OF" and edge["source_id"].startswith("organization:")
        }

    def organization_names(self) -> list[tuple[str, str]]:
        return [(nid, n["name"]) for nid, n in self.nodes.items() if n["label"] == "Organization"]

    def get_nodes_by_ids(self, node_ids: list[str]) -> list[dict[str, Any]]:
        out = []
        for nid in dict.fromkeys(node_ids):
            n = self.nodes.get(nid)
            if n:
                props = n.get("properties") or {}
                out.append({
                    "id": nid, "label": n["label"], "name": n["name"],
                    "year": props.get("year"), "sector": props.get("sector"),
                    "country_code": props.get("country_code"),
                    "wikipedia_url": props.get("wikipedia_url"),
                    "paper_count": int(props.get("paper_count") or 0),
                })
        return out

    def researcher_context(self, researcher_ids: list[str]) -> dict[str, dict[str, Any]]:
        out = {}
        for rid in researcher_ids:
            orgs = [self.nodes[e["target_id"]]["name"] for e in self.out_edges.get(rid, [])
                    if e["relation"] == "AFFILIATED_WITH" and e["target_id"] in self.nodes]
            papers = {e["target_id"] for e in self.out_edges.get(rid, []) if e["relation"] == "AUTHORED"}
            out[rid] = {"affiliations": orgs[:3], "paper_count": len(papers)}
        return out

    def _paper_matches(self, pid: str, year_min: int | None, year_max: int | None, venue: str | None) -> bool:
        n = self.nodes.get(pid)
        if not n or n["label"] != "Paper":
            return True
        yr = (n.get("properties") or {}).get("year")
        if year_min is not None and (yr is None or int(yr) < year_min):
            return False
        if year_max is not None and (yr is None or int(yr) > year_max):
            return False
        if venue:
            vid, vname = self.paper_venue.get(pid, ("", ""))
            venues = venue if isinstance(venue, (list, tuple, set)) else [venue]
            if not any(
                (v.strip().lower().removeprefix("venue:") in vname.lower() or vid == f"venue:{v.strip().lower().removeprefix('venue:')}")
                for v in venues
            ):
                return False
        return True

    def neighbors(
        self,
        node_ids: list[str],
        *,
        predicates: list[str] | None = None,
        target_labels: list[str] | None = None,
        direction: str = "both",
        min_support: int = 1,
    ) -> dict[str, Any]:
        preds = set(_validate_predicates(predicates) or ALLOWED_RELATIONS)
        t_labs = set(_validate_label(l) for l in (target_labels or []) if l)
        centers = {n["id"]: n for n in self.get_nodes_by_ids(node_ids)}
        rows = []
        for node_id in centers:
            candidates = []
            candidates.extend(
                (e, e["target_id"]) for e in self.out_edges.get(node_id, [])
                if direction in ("both", "outgoing") or e["relation"] in SYMMETRIC_NEIGHBOR_RELATIONS
            )
            candidates.extend(
                (e, e["source_id"]) for e in self.in_edges.get(node_id, [])
                if direction in ("both", "incoming") or e["relation"] in SYMMETRIC_NEIGHBOR_RELATIONS
            )
            seen_edge_nb: set[tuple[str, str]] = set()
            for e, nb_id in candidates:
                if e["relation"] not in preds or (e["edge_id"], nb_id) in seen_edge_nb:
                    continue
                seen_edge_nb.add((e["edge_id"], nb_id))
                props = e.get("properties") or {}
                support = _edge_support(props)
                if (support if support is not None else 1) < min_support:
                    continue
                nb = self.nodes.get(nb_id)
                if not nb or (t_labs and nb["label"] not in t_labs):
                    continue
                nb_props = nb.get("properties") or {}
                rows.append({
                    "center_id": node_id,
                    "relation": e["relation"],
                    "source_id": e["source_id"],
                    "target_id": e["target_id"],
                    "edge_id": e["edge_id"],
                    "support_count": support,
                    "fractional_weight": props.get("fractional_weight"),
                    "evidence_ids": e.get("evidence_ids") or [],
                    "support_paper_ids": props.get("support_paper_ids") or [],
                    "evidence_kind": e.get("evidence_kind"),
                    "neighbor_id": nb_id,
                    "neighbor_label": nb["label"],
                    "neighbor_name": nb["name"],
                    "neighbor_year": nb_props.get("year"),
                    "neighbor_sector": nb_props.get("sector"),
                    "neighbor_country_code": nb_props.get("country_code"),
                })
        rows.sort(key=lambda r: (-int(r["support_count"] or 1), r["neighbor_id"], r["center_id"]))
        return {"centers": centers, "rows": rows}

    def cooccurrence_partners(
        self,
        entity_id: str,
        entity_label: str,
        partner_label: str,
        *,
        year_min: int | None = None,
        year_max: int | None = None,
        venue: str | None = None,
        paper_ids: set[str] | None = None,
        min_papers: int = 1,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        spec = COOCCURRENCE_PAIRS.get((entity_label, partner_label))
        if spec is None:
            return []
        rel_in, rel_out, _ = spec
        papers = [e["source_id"] for e in self.in_edges.get(entity_id, []) if e["relation"] == rel_in]
        by_partner: dict[str, list[str]] = defaultdict(list)
        for pid in papers:
            if paper_ids is not None and pid not in paper_ids:
                continue
            if not self._paper_matches(pid, year_min, year_max, venue):
                continue
            for e in self.out_edges.get(pid, []):
                if e["relation"] == rel_out:
                    b = self.nodes.get(e["target_id"])
                    if b and b["label"] == partner_label:
                        by_partner[b["id"]].append(pid)
        out = []
        for bid, pids in by_partner.items():
            uniq = sorted(set(pids))
            if len(uniq) < min_papers:
                continue
            b = self.nodes[bid]
            yrs = sorted({int((self.nodes[p].get("properties") or {}).get("year")) for p in uniq if (self.nodes[p].get("properties") or {}).get("year")})
            out.append({
                "id": bid, "label": partner_label, "name": b["name"],
                "shared_papers": len(uniq), "paper_ids": uniq[:25], "years": yrs,
            })
        out.sort(key=lambda r: (-r["shared_papers"], r["id"]))
        return out[:limit]

    def shortest_path(
        self,
        source_id: str,
        target_id: str,
        *,
        max_len: int = 4,
        predicates: list[str] | None = None,
        max_paths: int = 1,
        avoid_hubs: bool = False,
    ) -> dict[str, Any]:
        if source_id not in self.nodes or target_id not in self.nodes:
            return {"found": False, "nodes": [], "edges": []}
        preds = set(_validate_predicates(predicates) or ALLOWED_RELATIONS)
        hops = max(1, min(int(max_len), 4))
        if source_id == target_id:
            n = self.nodes[source_id]
            return {"found": True, "nodes": [{"id": n["id"], "label": n["label"], "name": n["name"]}], "edges": []}
        cap = max(1, min(int(max_paths), 3))
        queue = deque([([source_id], [])])
        found = []
        # ponytail: local fixtures use a bounded breadth-first search. The live backend
        # delegates to Neo4j; large in-memory graphs would need a bidirectional search.
        visited = 0
        while queue and len(found) < cap and visited < self.PATH_STATE_CAP:
            nids, path_edges = queue.popleft()
            visited += 1
            if path_edges and found and len(path_edges) > len(found[0]["edges"]):
                break
            current = nids[-1]
            if current == target_id:
                found.append({
                    "nodes": [{"id": self.nodes[n]["id"], "label": self.nodes[n]["label"], "name": self.nodes[n]["name"],
                               "year": (self.nodes[n].get("properties") or {}).get("year")} for n in nids],
                    "edges": [{"edge_id": edge["edge_id"], "relation": edge["relation"], "source": edge["source_id"],
                               "target": edge["target_id"], "support_count": _edge_support(edge.get("properties") or {}),
                               "evidence_ids": edge.get("evidence_ids") or []} for edge in path_edges],
                })
                continue
            if len(path_edges) >= hops or found:
                continue
            for edge in self.out_edges.get(current, []) + self.in_edges.get(current, []):
                if len(queue) >= self.PATH_STATE_CAP:
                    break
                if edge["relation"] not in preds:
                    continue
                target = edge["target_id"] if edge["source_id"] == current else edge["source_id"]
                if target in nids or (avoid_hubs and target != target_id and self.nodes[target]["label"] in ("Topic", "Venue")):
                    continue
                queue.append(([*nids, target], [*path_edges, edge]))
        if found:
            return {"found": True, **found[0], "alternatives": found[1:]}
        return {"found": False, "nodes": [], "edges": []}

    def matching_paper_ids(self, filters: dict[str, Any]) -> list[str]:
        res = {nid for nid, n in self.nodes.items() if n["label"] == "Paper"}
        for key, relation in (
            ("topic_id", "HAS_TOPIC"), ("method_id", "USES_METHOD"),
            ("task_id", "ADDRESSES_TASK"), ("dataset_id", "USES_DATASET"),
        ):
            if key in filters:
                res &= {e["source_id"] for x in filters[key] for e in self.in_edges.get(x, []) if e["relation"] == relation}
        for key in ALL_SUBJECT_FILTERS:
            if key in filters:
                for entity in filters[key]:
                    res &= self.linked_paper_ids(key.removesuffix("_all"), [entity])
        if "country" in filters:
            res &= {p for papers in self.affiliation_groups(None, filters).values() for p in papers}
        elif "sector" in filters:
            groups = self.sector_paper_groups()
            res &= {p for sector in filters["sector"] for p in groups.get(sector, [])}
        if "researcher_id" in filters:
            res &= self.linked_paper_ids("researcher", filters["researcher_id"])
        if "organization_id" in filters:
            res &= self.organization_paper_ids(filters["organization_id"])
        for organization in filters.get("organization_all") or []:
            res &= self.organization_paper_ids([organization])
        for researcher in filters.get("researcher_all") or []:
            res &= self.linked_paper_ids("researcher", [researcher])
        if "team_size" in filters:
            ts = int(filters["team_size"])
            res = {pid for pid in res if (self.nodes[pid].get("properties") or {}).get("official_author_count") == ts}
        if "team_size_min" in filters:
            ts_min = int(filters["team_size_min"])
            res = {pid for pid in res if int((self.nodes[pid].get("properties") or {}).get("official_author_count") or 0) >= ts_min}
        if "team_size_max" in filters:
            ts_max = int(filters["team_size_max"])
            res = {pid for pid in res if 0 < int((self.nodes[pid].get("properties") or {}).get("official_author_count") or 0) <= ts_max}
        if filters.get("multi_country"):
            res &= {p for papers in self.country_paper_groups(None, {}, pairs=True).values() for p in papers}
        if "co_sector" in filters:
            groups = self.sector_paper_groups()
            res &= set.intersection(*(set(groups.get(s, [])) for s in filters["co_sector"]))
        q_low = str(filters.get("query_text") or "").lower()
        pids = sorted(
            pid for pid in res
            if self._paper_matches(pid, filters.get("year_min"), filters.get("year_max"), filters.get("venue"))
            and (not q_low or q_low in str(self.nodes[pid]["name"]).lower())
        )
        if "author_position" in filters and pids:
            pos_mode = filters["author_position"]
            wanted_rids = set(filters["researcher_id"]) if "researcher_id" in filters else None
            paper_rids: dict[str, set[str]] | None = None
            if "organization_id" in filters:
                at_org = self.attribution().researchers_at(filters["organization_id"], pids)
                paper_rids = defaultdict(set)
                for rid, rpids in at_org.items():
                    for pid in rpids:
                        paper_rids[pid].add(rid)
            matched_pids: list[str] = []
            for pid in pids:
                authored = [
                    (e["source_id"], (e.get("properties") or {}).get("byline_position"))
                    for e in self.in_edges.get(pid, [])
                    if e["relation"] == "AUTHORED" and (e.get("properties") or {}).get("byline_position") is not None
                ]
                if not authored:
                    continue
                target_pos = 1 if pos_mode == "first" else max(pos for _, pos in authored)
                rids = {rid for rid, pos in authored if pos == target_pos}
                if wanted_rids is not None:
                    rids &= wanted_rids
                if paper_rids is not None:
                    if paper_rids.get(pid, set()).intersection(rids):
                        matched_pids.append(pid)
                elif rids:
                    matched_pids.append(pid)
            pids = matched_pids
        if filters.get("citing_direction") == "incoming":
            return sorted({
                e["source_id"]
                for pid in pids
                for e in self.in_edges.get(pid, [])
                if e["relation"] == "CITES" and e["source_id"] != pid
            })
        return pids

    def linked_paper_ids(self, kind: str, entity_ids: list[str]) -> set[str]:
        if kind == "paper":
            return set(entity_ids)
        if kind == "organization":
            return self.organization_paper_ids(entity_ids)
        if kind == "researcher":
            return {e["target_id"] for x in entity_ids for e in self.out_edges.get(x, []) if e["relation"] == "AUTHORED"}
        relation = "PUBLISHED_IN" if kind == "venue" else _SUBJECT_REL[kind]
        return {e["source_id"] for x in entity_ids for e in self.in_edges.get(x, []) if e["relation"] == relation}

    def paper_rows(self, paper_ids: list[str], *, sort: str = "citations", limit: int = 50) -> list[dict[str, Any]]:
        rows = []
        for pid in dict.fromkeys(paper_ids):
            n = self.nodes.get(pid)
            if not n or n["label"] != "Paper":
                continue
            props = n.get("properties") or {}
            vid, vname = self.paper_venue.get(pid, (None, None))
            rows.append({
                "id": pid, "title": n["name"], "year": props.get("year"), "venue_id": vid, "venue": vname,
                "doi": props.get("doi"), "official_url": props.get("official_url"),
                "in_citations": self.paper_citations.get(pid, 0),
            })
        if sort == "recent":
            rows.sort(key=lambda r: (-int(r["year"] or 0), -int(r["in_citations"]), r["id"]))
        else:
            rows.sort(key=lambda r: (-int(r["in_citations"]), -int(r["year"] or 0), r["id"]))
        return rows[:limit]

    def paper_groups(self, paper_ids: list[str], by: str) -> dict[Any, list[str]]:
        groups: dict[Any, set[str]] = defaultdict(set)
        for pid in set(paper_ids):
            if by == "year":
                yr = (self.nodes.get(pid, {}).get("properties") or {}).get("year")
                if yr is not None:
                    groups[int(yr)].add(pid)
            elif by == "researcher":
                for e in self.in_edges.get(pid, []):
                    if e["relation"] == "AUTHORED" and e["source_id"] in self.nodes:
                        groups[e["source_id"]].add(pid)
            else:
                relation = "PUBLISHED_IN" if by == "venue" else _SUBJECT_REL[by]
                for e in self.out_edges.get(pid, []):
                    if e["relation"] == relation and e["target_id"] in self.nodes:
                        groups[e["target_id"]].add(pid)
        return {k: sorted(v) for k, v in groups.items()}

    def citation_counts(self, paper_ids: list[str]) -> dict[str, int]:
        return {p: self.paper_citations[p] for p in paper_ids if self.paper_citations.get(p)}

    def coauthored_paper_ids(self, first_id: str, second_id: str) -> list[str]:
        return sorted(self.linked_paper_ids("researcher", [first_id]) & self.linked_paper_ids("researcher", [second_id]))

    def induced_edges(self, node_ids: list[str], relations: list[str] | None = None) -> list[dict[str, Any]]:
        wanted = set(node_ids)
        preds = set(_validate_predicates(relations) or ALLOWED_RELATIONS)
        edges = [
            {"edge_id": e["edge_id"], "relation": e["relation"], "source": e["source_id"],
             "target": e["target_id"], "support_count": _edge_support(e.get("properties") or {})}
            for nid in wanted for e in self.out_edges.get(nid, [])
            if e["relation"] in preds and e["target_id"] in wanted
        ]
        return sorted(edges, key=lambda e: str(e["edge_id"]))


class RAGToolset:
    """Read-only graph and analysis tools over GraphBackend and precomputed artifacts."""

    TOOL_NAMES = ("find", "neighbors", "path", "papers", "aggregate", "rank", "community", "community_report", "trend", "profile", "series")

    def __init__(
        self,
        backend: GraphBackend,
        *,
        analysis_dir: Path = Path("reports/final-exam/analysis-v2"),
        rag_dir: Path = Path("reports/final-exam/rag-v1"),
        graph_path: Path | None = Path("data/processed/enriched-graph-v3/graph.json"),
        ppr_compute: OnDemandPPRCompute | None = None,
        vector_search_fn: Callable[[str, str | None, int], list[dict[str, Any]]] | None = None,
        min_post_total_papers: int = 10,
        min_post_subject_papers: int = 2,
        analysis_version: str = "analysis-final-exam-v2",
    ) -> None:
        self.backend = backend
        self.analysis_dir = analysis_dir
        self.analysis_version = analysis_version
        self.rag_dir = rag_dir
        self.graph_path = graph_path
        self._ppr_compute = ppr_compute
        self.vector_search_fn = vector_search_fn
        self.min_post_total_papers = int(min_post_total_papers)
        self.min_post_subject_papers = int(min_post_subject_papers)
        self._aliases: dict[str, list[dict[str, Any]]] | None = None
        self._score_cache: dict[str, list[dict[str, str]]] = {}
        self._ppr_cache: dict[str, Any] | None = None
        self._trends_cache: dict[str, list[dict[str, Any]]] = {}
        self._subject_paper_counts: dict[str, int] | None = None
        self._group_interest_cache: list[dict[str, str]] | None = None
        self._reports_cache: dict[str, dict[str, Any]] | None = None
        self._research_comms_cache: dict[str, Any] | None = None

    def _get_ppr_compute(self) -> OnDemandPPRCompute:
        if self._ppr_compute is None:
            self._ppr_compute = OnDemandPPRCompute(
                graph_path=self.graph_path,
                analysis_dir=self.analysis_dir,
                backend=self.backend,
                analysis_version=self.analysis_version,
            )
        return self._ppr_compute

    def subject_paper_count(self, subject_id: str) -> int:
        """Return total papers for a subject ID from precomputed trend CSVs when node.paper_count is unset."""
        if self._subject_paper_counts is None:
            counts: dict[str, int] = {}
            for kind in ("topic", "method", "task", "dataset"):
                for r in self._load_csv(self.analysis_dir / "trends" / f"trends-{kind}.csv"):
                    sid = r.get("id")
                    if sid:
                        try:
                            counts[sid] = int(float(r.get("total_papers") or 0))
                        except ValueError:
                            pass
            self._subject_paper_counts = counts
        return self._subject_paper_counts.get(subject_id, 0)

    def display_alias_candidates(self, text: str) -> list[dict[str, Any]]:
        """Return display-alias group members for ``text`` (if any)."""
        return list(self._display_alias_map().get(text.strip().lower(), []))

    def compute_subject_ppr(self, subject_id: str, *, kind: str | None = None) -> dict[str, Any] | None:
        """Return precomputed personalized PageRank entry or compute it on demand on N4."""
        if self._ppr_cache is None:
            self._ppr_cache = self._load_json(self.analysis_dir / "ranking" / "personalized-pagerank.json") or {}
        for k, items in (self._ppr_cache.get("subjects") or {}).items():
            if subject_id in items:
                return {**items[subject_id], "kind": k, "computed_on_demand": False}
        return self._get_ppr_compute().compute(subject_id, kind=kind)

    def _load_group_interest(self) -> list[dict[str, str]]:
        if self._group_interest_cache is None:
            self._group_interest_cache = self._load_csv(self.analysis_dir / "trends" / "group-interest.csv")
        return self._group_interest_cache

    def _load_json(self, path: Path) -> Any:
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def _load_csv(self, path: Path) -> list[dict[str, str]]:
        if not path.exists():
            return []
        opener = gzip.open if path.suffix == ".gz" else open
        with opener(path, "rt", newline="", encoding="utf-8") as handle:
            return list(csv.DictReader(handle))

    def _display_alias_map(self) -> dict[str, list[dict[str, Any]]]:
        if self._aliases is None:
            data = self._load_json(self.analysis_dir / "trends" / "display-aliases.json") or {}
            by_name: dict[str, list[dict[str, Any]]] = {}
            for _kind, groups in (data.get("by_kind") or {}).items():
                for g in groups:
                    for m in g.get("members", []):
                        by_name[m["name"].lower()] = g["members"]
            self._aliases = by_name
        return self._aliases

    # 1. find(type, text)
    def _paper_totals(self, rows: list[dict[str, Any]]) -> None:
        """Fill in paper counts that the graph does not store, so that candidates rank sensibly."""
        index = self.backend.affiliations
        researchers = [r["id"] for r in rows if r.get("label") == "Researcher"]
        context = self.backend.researcher_context(researchers) if researchers else {}
        for r in rows:
            if r.get("label") == "Organization" and index is not None:
                r["paper_count"] = index.paper_count(r["id"])
            elif r.get("label") == "Researcher":
                info = context.get(r["id"], {})
                r["affiliations"] = info.get("affiliations", [])
                r["paper_count"] = info.get("paper_count", r.get("paper_count", 0))
            elif not r.get("paper_count"):
                r["paper_count"] = self.subject_paper_count(r["id"])

    def find_mentions(self, text: str) -> list[dict[str, Any]]:
        from scientific_network.rag.linking import MentionIndex

        if not hasattr(self, "_mention_index"):
            rows = self.backend.mention_nodes()
            index = self.backend.affiliations
            if index is not None:
                for row in rows:
                    if row["label"] == "Organization":
                        row["paper_count"] = index.paper_count(row["id"])
            self._mention_index = MentionIndex(rows)
        hits = self._mention_index.search(text)
        for hit in hits:
            if hit["ambiguous"]:
                context = self.backend.researcher_context([row["id"] for row in hit["candidates"]])
                hit["candidates"] = [
                    {**row, **context.get(row["id"], {}), "type": "Researcher"} for row in hit["candidates"]
                ]
        return hits

    def find(self, entity_type: str | None, text: str, limit: int = 10) -> ToolResult:
        text = str(text or "").strip()
        code = text.upper() if entity_type == "Country" and text.upper() in COUNTRY_NAMES else country_code(text)
        if code:
            name = COUNTRY_NAMES[code]
            return ToolResult(
                tool="find", args={"text": text, "entity_type": entity_type},
                title=f"Country: {name}", rows=[{"id": f"country:{code}", "name": name, "type": "Country",
                                               "label": "Country", "country_code": code}],
                ids=[f"country:{code}"], source_kind="graph", result_kind="entity", total_count=1,
                note=f"{name} has country code {code}. Use it in filters.country.",
            )
        if entity_type == "Country":
            return ToolResult(tool="find", args={"text": text, "entity_type": entity_type}, empty=True,
                              note="No country code matches that name.", result_kind="entity")
        _validate_label(entity_type)
        lim = max(1, min(int(limit), 25))
        variants = _stem_variants(text)
        rows = self.backend.find_nodes(entity_type, text, limit=200) if text else []

        # Initials ("MIT", "NUS") name an organization even though no stored spelling holds them.
        compact = text.replace(".", "")
        if entity_type in (None, "Organization") and compact.isalpha() and 2 <= len(compact) <= 6:
            known = {r["id"] for r in rows}
            initial_ids = [
                oid for oid, name in self.backend.organization_names()
                if oid not in known and name_acronym(name) == compact.upper()
            ]
            rows += [{**n, "key": None, "surfaces": [compact]} for n in self.backend.get_nodes_by_ids(initial_ids)]

        for r in rows:
            tier = match_tier(r, text, variants)
            if tier > 1 and r.get("label") == "Organization" and name_acronym(str(r.get("name"))) == compact.upper():
                tier = 1
            r["match_tier"] = tier
        # A few letters inside an unrelated word ("mit" in "Smith") are not a match.
        if len(compact) <= 4:
            rows = [r for r in rows if r["match_tier"] < 3]

        # Fallback to display alias map if no direct match
        if not rows and text:
            alias_hits = self._display_alias_map().get(text.lower(), [])
            if alias_hits:
                rows = self.backend.get_nodes_by_ids([m["id"] for m in alias_hits[:lim]])

        # Fallback to embedding match when configured
        source_kind = "graph"
        if not rows and self.vector_search_fn is not None and text:
            vec_hits = self.vector_search_fn(text, entity_type, lim)
            if vec_hits:
                rows = vec_hits
                source_kind = "embedding_match"

        if rows:
            best_tier = min(r.get("match_tier", 1) for r in rows)
            if best_tier >= 2:
                rows = [r for r in rows if r.get("match_tier", 1) <= 3]
            self._paper_totals(rows[:60])
            rows.sort(key=lambda r: (min(r.get("match_tier", 1), 2), -int(r.get("paper_count") or 0), str(r["id"])))
            rows = rows[:lim]

        # Same-name Researcher disambiguation: never auto-merge
        ambiguous = False
        note = ""
        researcher_rows = [r for r in rows if r.get("label") == "Researcher"]
        if len(researcher_rows) > 1:
            exact_same = [r for r in researcher_rows if str(r.get("name", "")).strip().lower() == text.lower()]
            only_exact = len(exact_same) == 1 and rows[0] is exact_same[0]
            if len(exact_same) > 1 or (entity_type == "Researcher" and not only_exact):
                ambiguous = True
                note = f"Multiple researchers match {text!r}; choose a specific OpenAlex-resolved researcher ID (never auto-merged)."

        for r in rows:
            r["type"] = r.get("label")
        columns = [column("name", "Name"), column("type", "Type"), column("paper_count", "Papers", "int")]
        if researcher_rows:
            columns.append(column("affiliations", "Affiliations"))
        return ToolResult(
            tool="find",
            args={"entity_type": entity_type, "text": text, "limit": lim},
            title=f"Matches for '{text}'",
            columns=columns,
            rows=rows,
            ids=[r["id"] for r in rows],
            subgraph_nodes=[node_dict(r["id"], r["label"], r["name"]) for r in rows],
            source_kind=source_kind,
            ambiguous=ambiguous,
            empty=len(rows) == 0,
            note=note or ("No matching entity found." if not rows else f"Found {len(rows)} entity match(es)."),
            result_kind="entity",
            total_count=len(rows),
        )

    # ---- shared helpers
    def _names(self, ids: list[str]) -> dict[str, str]:
        return {n["id"]: n["name"] for n in self.backend.get_nodes_by_ids(ids)}

    def _scope_text(self, filters: dict[str, Any], anchors: dict[str, list[str]] | None = None) -> str:
        shown = dict(filters)
        for kind, ids in (anchors or {}).items():
            if kind != "paper":
                shown.setdefault(f"{kind}_id" if kind != "venue" else "venue", ids if kind != "venue" else ids[0])
        wanted = [i for k, v in shown.items() if k.endswith(("_id", "_all")) and len(v) <= 3 for i in v]
        return describe_scope(shown, self._names(wanted) if wanted else {})

    def _attribution_caveats(self) -> list[str]:
        index = self.backend.affiliations
        return [ATTRIBUTION_NOTE, index.coverage_note()] if index is not None else []

    def _year_note(self, filters: dict[str, Any]) -> str:
        lo, hi = filters.get("year_min"), filters.get("year_max")
        if (lo is not None and lo > CORPUS_YEARS[1]) or (hi is not None and hi < CORPUS_YEARS[0]):
            return f"The corpus covers {CORPUS_YEARS[0]} to {CORPUS_YEARS[1]} only."
        return ""

    # 2. neighbors(id, predicates, filters)
    def neighbors(
        self,
        node_id: str | list[str],
        predicates: list[str] | None = None,
        filters: dict[str, Any] | None = None,
        limit: int = 50,
    ) -> ToolResult:
        flt = dict(filters or {})
        lim = max(1, min(int(limit), 250))
        batched = isinstance(node_id, (list, tuple))
        seeds = [str(x) for x in (node_id if batched else [node_id]) if x]
        args = {"node_id": seeds if batched else (seeds[0] if seeds else ""),
                "predicates": predicates, "filters": filters or {}, "limit": lim}
        if not seeds:
            return ToolResult(tool="neighbors", args=args, empty=True, note="No input node IDs provided.",
                              result_kind="neighborhood", total_count=0)

        options = {k: flt.pop(k) for k in ("target_labels", "direction", "min_support", "include_cooccurrence",
                                          "min_cooccurrence_papers") if k in flt}
        paper_filters = normalize_filters(flt)
        target_labels = list(options.get("target_labels") or [])
        res = self.backend.neighbors(
            seeds,
            predicates=predicates,
            target_labels=target_labels or None,
            direction=options.get("direction") or "both",
            min_support=int(options.get("min_support") or 1),
        )
        centers: dict[str, dict[str, Any]] = res["centers"]
        if not centers:
            return ToolResult(tool="neighbors", args=args, empty=True, note=f"Entity {seeds[0]!r} not found.",
                              result_kind="neighborhood", total_count=0)

        raw_rows = [dict(r) for r in res["rows"]]
        caveats: list[str] = []
        basis = None
        if paper_filters:
            raw_rows, basis = self._filter_neighbor_rows(raw_rows, paper_filters, caveats)
        if "country" in paper_filters:
            caveats.append(self.backend.country_coverage_note())
        collaborators = [r for r in raw_rows if r["relation"] == "COLLABORATED_WITH"]
        if collaborators:
            subunits = self.backend.organization_subunits(list(dict.fromkeys(r["center_id"] for r in collaborators)))
            excluded = [r for r in collaborators if (r["center_id"], r["neighbor_id"]) in subunits]
            if excluded:
                raw_rows = [r for r in raw_rows if r not in excluded]
                names = ", ".join(dict.fromkeys(r["neighbor_name"] for r in excluded[:5]))
                caveats.append(f"Excluded PART_OF sub-units from collaborator results: {names}.")

        rows: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()
        for r in raw_rows:
            r["source_kind"] = "extracted_edge" if r["relation"] in ("APPLIED_TO", "EVALUATED_ON") else "graph_edge"
            key = (r["neighbor_id"], r["relation"])
            if key not in seen:
                seen.add(key)
                rows.append(r)

        # Paper co-occurrence supplement for Method/Task/Dataset queries:
        # Use co-occurrence when predicates omitted, include_cooccurrence is set, or explicit APPLIED_TO/EVALUATED_ON returned 0 edges.
        preds_set = set(predicates or [])
        direct_n = len(rows)
        want_cooccur = (not preds_set) or bool(options.get("include_cooccurrence")) or (
            bool(preds_set & {"APPLIED_TO", "EVALUATED_ON"}) and direct_n == 0
        )
        cooccur_count = 0
        center = centers.get(seeds[0])
        if center and len(seeds) == 1 and center["label"] in ("Method", "Task", "Dataset") and want_cooccur:
            c_lab = center["label"]
            if target_labels:
                cooccur_targets = [tl for tl in target_labels if (c_lab, tl) in COOCCURRENCE_PAIRS]
            elif "APPLIED_TO" in preds_set:
                cooccur_targets = ["Task"] if c_lab == "Method" else (["Method"] if c_lab == "Task" else [])
            elif "EVALUATED_ON" in preds_set:
                cooccur_targets = ["Dataset"] if c_lab in ("Method", "Task") else ["Method", "Task"]
            else:
                cooccur_targets = []
            affiliation_papers = (set(self.backend.matching_paper_ids(paper_filters))
                                  if cooccur_targets and ("country" in paper_filters or "sector" in paper_filters)
                                  else None)
            for p_lab in cooccur_targets:
                partners = self.backend.cooccurrence_partners(
                    seeds[0], c_lab, p_lab,
                    year_min=paper_filters.get("year_min"), year_max=paper_filters.get("year_max"),
                    venue=paper_filters.get("venue"), paper_ids=affiliation_papers,
                    min_papers=int(options.get("min_cooccurrence_papers") or 1),
                    limit=lim,
                )
                for p in partners:
                    cooccur_count += 1
                    rows.append({
                        "center_id": seeds[0],
                        "relation": "COOCCURS_IN_PAPERS",
                        "edge_id": f"cooccur:{seeds[0]}:{p['id']}",
                        "source_id": seeds[0],
                        "target_id": p["id"],
                        "neighbor_id": p["id"],
                        "neighbor_label": p["label"],
                        "neighbor_name": p["name"],
                        "support_count": p["shared_papers"],
                        "paper_ids": p.get("paper_ids") or [],
                        "years": p.get("years", []),
                        "source_kind": "paper_cooccurrence",
                    })

        rows.sort(key=lambda r: (-int(r.get("support_count") or 1), str(r["neighbor_id"]), str(r["relation"])))
        all_ids = list(dict.fromkeys(r["neighbor_id"] for r in rows))
        shown = rows[:lim]

        sub_nodes: dict[str, dict[str, Any]] = {}
        for cid, c in centers.items():
            if cid in {r["center_id"] for r in shown} or not batched:
                sub_nodes[cid] = node_dict(cid, c["label"], c["name"], role="anchor")
        sub_edges: list[dict[str, Any]] = []
        ev_ids: list[str] = []
        paper_ids: list[str] = []
        for r in shown:
            sub_nodes.setdefault(r["neighbor_id"], node_dict(
                r["neighbor_id"], r["neighbor_label"], r["neighbor_name"], role="result", value=r.get("support_count"),
            ))
            sub_edges.append(edge_dict({
                "edge_id": r["edge_id"], "relation": r["relation"], "source": r["source_id"], "target": r["target_id"],
                "support_count": r.get("support_count"),
                "kind": "computed" if r["relation"] == "COOCCURS_IN_PAPERS" else "graph",
            }))
            ev_ids.extend(r.get("evidence_ids") or [])
            paper_ids.extend(r.get("support_paper_ids") or r.get("paper_ids") or [])
            if r["neighbor_label"] == "Paper":
                paper_ids.append(r["neighbor_id"])

        center_names = {cid: c["name"] for cid, c in centers.items()}
        clean_rows = []
        for r in shown:
            item = {
                "id": r["neighbor_id"], "name": r["neighbor_name"], "type": r["neighbor_label"],
                "relation": r["relation"], "support_count": r.get("support_count"),
                "source_kind": r["source_kind"],
            }
            if batched:
                item.update(center_id=r["center_id"], center_name=center_names.get(r["center_id"]))
            clean_rows.append(item)
        about = ", ".join(list(center_names.values())[:2]) + (f" and {len(center_names) - 2} more" if len(center_names) > 2 else "")

        noun = "neighbor" if len(all_ids) == 1 else "neighbors"
        notes = [f"{len(all_ids)} unique {noun}" + (f"; showing the {len(shown)} best supported" if len(rows) > len(shown) else "")]
        if cooccur_count:
            notes.append(f"{cooccur_count} are paper co-occurrence partners (shared papers as evidence, not stored edges)")
        if len(res["rows"]) >= getattr(self.backend, "NEIGHBOR_ROW_CAP", float("inf")):
            caveats.append("The neighbourhood was too large to read completely.")
        if paper_filters:
            notes.append(f"restricted to {self._scope_text(paper_filters)}")
        if rows and len(seeds) == 1 and all(r["relation"] == "COLLABORATED_WITH" for r in rows):
            notes.append(f"partners of {about} ranked by distinct shared papers")
        return ToolResult(
            tool="neighbors",
            args=args,
            title=f"Directly linked to: {about}",
            columns=[
                *([column("center_name", "From")] if batched else []),
                column("name", "Name"), column("type", "Type"), column("relation", "Relation"),
                metric_column("support_count"),
            ],
            chart=bars("support_count", METRIC_LABELS["support_count"]) if len(clean_rows) > 1 else {},
            rows=clean_rows,
            ids=all_ids,
            evidence_ids=list(dict.fromkeys(ev_ids))[:100],
            paper_ids=list(dict.fromkeys(paper_ids))[:100],
            subgraph_nodes=list(sub_nodes.values()),
            subgraph_edges=sub_edges,
            source_kind="mixed" if (direct_n and cooccur_count) else ("paper_cooccurrence" if cooccur_count else ("graph" if rows else "empty")),
            empty=len(rows) == 0,
            note=("; ".join(notes) + ".") if rows else self._no_neighbors_note(centers),
            result_kind="neighborhood",
            metric="support_count",
            metric_label=METRIC_LABELS["support_count"],
            total_count=len(all_ids),
            basis=basis,
            caveats=caveats,
        )

    def _no_neighbors_note(self, centers: dict[str, dict[str, Any]]) -> str:
        """Say which links do exist, so that an empty result can be told from a wrong question."""
        found = self.backend.neighbors(list(centers)[:1])["rows"]
        kinds = sorted({f"{r['relation']} ({r['neighbor_label']})" for r in found})
        if not kinds:
            return "No matching neighbors found."
        return (
            f"No matching neighbors found. Stored links of this entity: {', '.join(kinds[:8])}. "
            "How two named entities are connected is answered by path."
        )

    def _filter_neighbor_rows(
        self, rows: list[dict[str, Any]], filters: dict[str, Any], caveats: list[str]
    ) -> tuple[list[dict[str, Any]], str | None]:
        """Apply paper filters to a neighbourhood: to paper neighbours, or to the papers behind an edge."""
        matching = set(self.backend.matching_paper_ids(filters))
        index = self.backend.affiliations
        organization_shared: dict[str, dict[str, list[str]]] = {}
        kept: list[dict[str, Any]] = []
        basis = None
        unsupported: set[str] = set()
        for r in rows:
            if r["neighbor_label"] == "Paper":
                if r["neighbor_id"] in matching:
                    kept.append(r)
                continue
            relation = r["relation"]
            support: list[str] | None = None
            if relation == "COLLABORATED_WITH" and index is not None and index.has_authorships:
                center = r["center_id"]
                if center not in organization_shared:
                    organization_shared[center] = index.collaborators(center)
                support = [p for p in organization_shared[center].get(r["neighbor_id"], []) if p in matching]
                basis = ATTRIBUTION_BASIS
            elif relation == "COAUTHORED_WITH":
                support = [p for p in self.backend.coauthored_paper_ids(r["center_id"], r["neighbor_id"]) if p in matching]
            elif r.get("support_paper_ids"):
                support = [p for p in r["support_paper_ids"] if p in matching]
            else:
                unsupported.add(relation)
                continue
            if support:
                kept.append({**r, "support_count": len(support), "support_paper_ids": support})
        if unsupported:
            raise UnsupportedRequest(
                f"A paper filter cannot be applied to {', '.join(sorted(unsupported))} links, "
                "because the papers behind them are not stored."
            )
        if basis:
            caveats.append("Shared papers are counted from the per-paper affiliations.")
        return kept, basis

    # 3. path(a, b, max_len, predicates)
    def path(self, source_id: str, target_id: str, max_len: int = 4, predicates: list[str] | None = None) -> ToolResult:
        args = {"source_id": source_id, "target_id": target_id, "max_len": max_len, "predicates": predicates}
        used = predicates
        endpoints = (str(source_id), str(target_id))
        # Every paper shares one of two venues, so a path through a venue says nothing.
        if not used:
            excluded = {"MEMBER_OF"}
            if not any(e.startswith("venue:") for e in endpoints):
                excluded.add("PUBLISHED_IN")
            if not any(e.startswith("topic:") for e in endpoints):
                excluded.update(("HAS_TOPIC", "SUBTOPIC_OF", "RESEARCHES_TOPIC", "CONTRIBUTES_TO_TOPIC"))
            used = sorted(ALLOWED_RELATIONS - excluded)
        res = self.backend.shortest_path(source_id, target_id, max_len=max_len, predicates=used,
                                         max_paths=3, avoid_hubs=not predicates)
        if not res["found"]:
            return ToolResult(
                tool="path",
                args=args,
                empty=True,
                note=f"No path within {max(1, min(int(max_len), 4))} hops.",
                result_kind="path",
                total_count=0,
            )
        ev_ids = [eid for e in res["edges"] for eid in (e.get("evidence_ids") or [])]
        paper_ids = [n["id"] for n in res["nodes"] if n.get("label") == "Paper"]
        names = {n["id"]: n for n in res["nodes"]}
        rows = [
            {**e, "source_name": names.get(e["source"], {}).get("name"), "target_name": names.get(e["target"], {}).get("name")}
            for e in res["edges"]
        ]
        nodes = [
            {**node_dict(n["id"], n["label"], n["name"], year=n.get("year"),
                         role="anchor" if n["id"] in endpoints else "connector"), "position": position}
            for position, n in enumerate(res["nodes"])
        ]
        return ToolResult(
            tool="path",
            args=args,
            title=f"Path from {res['nodes'][0]['name']} to {res['nodes'][-1]['name']}",
            columns=[column("source_name", "From"), column("relation", "Relation"), column("target_name", "To"),
                     metric_column("support_count")],
            rows=rows,
            ids=[n["id"] for n in res["nodes"]],
            evidence_ids=list(dict.fromkeys(ev_ids)),
            paper_ids=paper_ids,
            subgraph_nodes=nodes,
            subgraph_edges=[edge_dict(e) for e in res["edges"]],
            details={"alternatives": res.get("alternatives", [])},
            source_kind="graph",
            empty=False,
            note=f"Found a shortest path of {len(res['edges'])} hop(s); other paths of the same length may exist.",
            result_kind="path",
            total_count=len(res["edges"]),
        )

    # 4. papers(filter)
    def papers(self, filters: dict[str, Any] | None = None, limit: int = 50, sort: str = "citations") -> ToolResult:
        flt = normalize_filters(filters)
        lim = max(1, min(int(limit), 200))
        if sort not in ("citations", "recent"):
            raise UnsupportedRequest(f"Papers can be ordered by 'citations' (inside the corpus) or 'recent', not {sort!r}.")
        ids = self.backend.matching_paper_ids(flt)
        rows = self.backend.paper_rows(ids, sort=sort, limit=lim)
        scope = self._scope_text(flt) or "the whole corpus"
        uses_organizations = any(key in flt for key in ("organization_id", "organization_all", "sector", "country", "co_sector"))
        caveats: list[str] = []
        if uses_organizations:
            caveats += self._attribution_caveats()
        if "country" in flt or flt.get("multi_country"):
            caveats.append(self.backend.country_coverage_note())
        if flt.get("citing_direction") == "incoming":
            caveats.append("Includes self-citations within the same organization or author group.")
        nodes, edges = paper_list_graph(self.backend, rows, flt)
        total = len(ids)
        order = "newest first" if sort == "recent" else "most cited inside the corpus first"
        if total == 0:
            together = (" Every entity listed in organization_all or researcher_all must be on the same paper: list "
                        "one ID per party."
                        if any(flt.get(key) for key in ALL_PARTY_FILTERS) else "")
            note = (f"No papers match {scope}.{together} {self._year_note(flt)} If a filter here is not in the "
                    "question, run again without it.").replace("  ", " ").strip()
        else:
            note = f"{total} paper{'s' if total != 1 else ''} match {scope}."
            if total > len(rows):
                note += f" The rows show {len(rows)} of them, {order}."
        rows = [{**r, "name": r["title"], "type": "Paper"} for r in rows]
        return ToolResult(
            tool="papers",
            args={"filters": flt, "limit": lim, "sort": sort},
            title=f"Papers: {scope}",
            columns=[column("name", "Paper"), column("year", "Year"), column("venue", "Venue"),
                     metric_column("in_citations")],
            rows=rows,
            # Every matching ID, so that a later step works on the whole population.
            ids=ids,
            paper_ids=[r["id"] for r in rows],
            subgraph_nodes=nodes,
            subgraph_edges=edges,
            source_kind="graph",
            empty=total == 0,
            note=note,
            result_kind="paper_list",
            metric="in_citations",
            metric_label=METRIC_LABELS["in_citations"],
            total_count=total,
            population_papers=total,
            basis=ATTRIBUTION_BASIS if uses_organizations else None,
            caveats=caveats,
        )

    def series(
        self, entity_ids: list[str], measure: str = "paper_count",
        years: list[int] | None = None, filters: dict[str, Any] | None = None,
    ) -> ToolResult:
        ids = list(dict.fromkeys(entity_ids))
        if not 1 <= len(ids) <= 8 or measure not in ("paper_count", "share"):
            raise UnsupportedRequest("Series needs 1 to 8 entities and a measure of paper_count or share.")
        nodes = self.backend.get_nodes_by_ids(ids)
        if len(nodes) != len(ids) or any(n["label"] in ("Paper", "Venue") for n in nodes):
            raise UnsupportedRequest("Series needs organizations, researchers, topics, methods, tasks or datasets.")
        period = self._period_years(years)
        flt = normalize_filters(filters)
        flt["year_min"] = max(period[0], flt.get("year_min", period[0]))
        flt["year_max"] = min(period[-1], flt.get("year_max", period[-1]))
        base = self.backend.matching_paper_ids(flt)
        by_year = {int(year): set(papers) for year, papers in self.backend.paper_groups(base, "year").items()}
        rows = []
        counted: set[str] = set()
        for node in nodes:
            entity = node["id"]
            linked = self.backend.linked_paper_ids(entity.split(":", 1)[0], [entity])
            for year in period:
                if not flt["year_min"] <= year <= flt["year_max"]:
                    continue
                population = by_year.get(year, set())
                papers = sorted(population & linked)
                counted.update(papers)
                row = {"id": entity, "name": node["name"], "type": node["label"], "year": year,
                       "paper_count": len(papers), "paper_ids": papers[:5]}
                if measure == "share":
                    row.update(share=round(len(papers) / len(population), 6) if population else None,
                               denominator=len(population))
                rows.append(row)
        note = "Shares use all papers matching the filters in each year." if measure == "share" else "Distinct papers per entity per year."
        columns = [column("name", "Entity"), column("year", "Year", "int"), metric_column("paper_count")]
        if measure == "share":
            columns += [
                metric_column("share", meaning="this entity's matching papers divided by all matching papers in that year"),
                column("denominator", "Year denominator", "int", meaning="all matching papers in that year"),
            ]
        attributed = any(n["label"] == "Organization" for n in nodes) or any(
            key in flt for key in ("organization_id", "organization_all", "sector", "country")
        )
        return ToolResult(
            tool="series", args={"entity_ids": ids, "measure": measure, "years": years, "filters": flt},
            title="Papers by year" if measure == "paper_count" else "Share of matching papers by year",
            # The entities' own distinct papers in scope; each row's share denominator is the year's whole scope.
            columns=columns, rows=rows, ids=ids, total_count=len(rows), population_papers=len(counted),
            chart={"type": "lines", "x": "year", "value": measure, "series": "id",
                   "label": METRIC_LABELS[measure], "format": _METRIC_FORMATS[measure]} if rows else {},
            paper_ids=list(dict.fromkeys(p for row in rows for p in row["paper_ids"]))[:100],
            result_kind="series", metric=measure, metric_label=METRIC_LABELS[measure], note=note,
            basis=ATTRIBUTION_BASIS if attributed else None,
            caveats=self._attribution_caveats() + ([self.backend.country_coverage_note()] if "country" in flt else [])
            if attributed else [], empty=not rows,
        )

    def profile(self, entity_id: str) -> ToolResult:
        nodes = self.backend.get_nodes_by_ids([entity_id])
        if not nodes:
            raise UnsupportedRequest("Profile needs an entity in the graph.")
        node = nodes[0]
        kind = entity_id.split(":", 1)[0]
        if kind == "paper" or kind == "venue":
            raise UnsupportedRequest("Profile supports researchers, organizations and research subjects.")
        papers = sorted(self.backend.linked_paper_ids(kind, [entity_id]))
        by_year = self.backend.paper_groups(papers, "year")
        top_papers = self.backend.paper_rows(papers, sort="citations", limit=5)
        subjects = {}
        for group in ("topic", "method", "task"):
            groups = self.backend.paper_groups(papers, group)
            top = sorted(groups, key=lambda entity: (-len(groups[entity]), entity))[:5]
            names = self._names(top)
            subjects[group] = [{"id": entity, "name": names.get(entity, entity), "count": len(groups[entity])} for entity in top]

        rel = {"organization": "COLLABORATED_WITH", "researcher": "COAUTHORED_WITH"}.get(kind)
        partners = self.neighbors(entity_id, predicates=[rel], limit=5) if rel else None
        community = self.community(entity_id)
        description = None
        if kind == "organization":
            if not hasattr(self, "_wiki_descriptions"):
                artifact = self._load_json(self.rag_dir / "entity-descriptions.json") or {}
                self._wiki_descriptions = {d["id"]: d for d in artifact.get("descriptions", []) if d.get("source_kind") == "wikipedia"}
            description = self._wiki_descriptions.get(entity_id)
        details = {
            "by_year": {year: len(by_year.get(year, [])) for year in range(CORPUS_YEARS[0], CORPUS_YEARS[1] + 1)},
            "subjects": subjects,
            "partners": [{"id": p["id"], "name": p["name"], "count": p.get("support_count")} for p in partners.rows] if partners else [],
            "papers": top_papers,
            "community": {"title": community.title, "population": community.total_count} if not community.empty else None,
            "wikipedia": {
                "text": str(description["description"]).split(". ", 1)[0].rstrip(".") + ".",
                "url": description.get("wikipedia_url"), "attribution": description.get("attribution"),
            } if description else None,
        }
        row = {
            "id": entity_id, "name": node["name"], "type": node["label"], "paper_count": len(papers),
            "papers_by_year": details["by_year"],
            "sector": node.get("sector"), "country": node.get("country_code"),
            "community": details["community"]["title"] if details["community"] else None,
            "paper_ids": [paper["id"] for paper in top_papers],
        }
        columns = [column("name", "Entity"), column("type", "Kind"), metric_column("paper_count"),
                   column("papers_by_year", "Papers by year"), column("community", "Community")]
        if kind == "organization":
            columns += [column("sector", "Sector"), column("country", "Country code")]
        return ToolResult(
            tool="profile", args={"entity_id": entity_id}, title=node["name"], columns=columns, rows=[row],
            ids=[entity_id], paper_ids=row["paper_ids"], total_count=1, population_papers=len(papers),
            result_kind="profile", metric="paper_count", metric_label="Papers", details={"profile": details},
            subgraph_nodes=partners.subgraph_nodes if partners else [node_dict(entity_id, node["label"], node["name"], role="anchor")],
            subgraph_edges=partners.subgraph_edges if partners else [],
            basis=ATTRIBUTION_BASIS if kind == "organization" else None,
            caveats=self._attribution_caveats() if kind == "organization" else [],
            note="Publication profile for 2021–2025 using evidence from the collection.",
        )

    # 5. aggregate(entity_set, by, metric)
    def aggregate(
        self,
        entity_ids: list[str] | None = None,
        by: str = "year",
        metric: str = "paper_count",
        filters: dict[str, Any] | None = None,
        limit: int = 20,
        found_set: bool = False,
        restrict_sector_rows: bool = False,
    ) -> ToolResult:
        """``found_set`` marks ``entity_ids`` as everything a relationship search returned: a set
        to narrow, so a member with nothing to count is not a result. Otherwise naming a few
        entities compares them, and a zero is part of the comparison."""
        raw = {k: v for k, v in (filters or {}).items() if v is not None}
        options = {k: raw.pop(k) for k in GROWTH_OPTION_KEYS if k in raw}
        metric_key = _AGGREGATE_METRICS.get(str(metric or "paper_count").strip().lower())
        if metric_key is None:
            raise UnsupportedRequest(
                f"Unsupported metric {metric!r}. aggregate computes paper_count, citations (inside the corpus), "
                "share, share_growth or count_growth. Use rank for network measures."
            )
        if by not in GROUPINGS:
            raise UnsupportedRequest(f"Unsupported grouping {by!r}. Supported: {', '.join(GROUPINGS)}.")
        growth = metric_key in ("share_growth", "count_growth")
        yearly = by in ("organization_year", "sector_year", "country_year") and not growth
        grouping = by.removesuffix("_year") if by.endswith("_year") else by
        if yearly and metric_key != "paper_count":
            raise UnsupportedRequest(f"{grouping.capitalize()} by year counts papers.")
        if not growth and "after_year" in options:
            raw["year_min"] = int(options["after_year"]) + 1
        flt = normalize_filters(raw)
        split_note = ""
        if growth:
            flt, options, split_note = _split_year_from_filters(flt, options)
        lim = max(1, min(int(limit), 250))
        args = {"entity_ids": list(entity_ids or [])[:50], "by": by, "metric": metric_key,
                "filters": {**flt, **options}, "limit": lim}
        if entity_ids and len(entity_ids) > 50:
            args["entity_id_count"] = len(entity_ids)

        anchors = split_entity_ids([str(i) for i in entity_ids or []])
        # Entities of the grouped kind are the groups to report, not a restriction on the papers.
        wanted_groups = anchors.pop(grouping, None)
        subject_kinds = ("topic", "method", "task", "dataset", "paper")

        def population(with_subject: bool) -> set[str]:
            applied = flt if with_subject else {k: v for k, v in flt.items() if k not in SUBJECT_FILTER_KEYS}
            found = set(self.backend.matching_paper_ids(applied))
            for kind, ids in anchors.items():
                if with_subject or kind not in subject_kinds:
                    found &= self.backend.linked_paper_ids(kind, ids)
            return found

        base = population(True)
        scope = self._scope_text(flt, anchors) or "the whole corpus"
        if flt.get("venue_compare"):
            totals_pop = population(False)
            venues = flt.get("venue") if isinstance(flt.get("venue"), list) else ["venue:aaai", "venue:ijcai"]
            cmp_rows = []
            for vid in sorted(venues):
                v_papers = self.backend.linked_paper_ids("venue", [vid])
                matched_n = len(base & v_papers)
                total_n = len(totals_pop & v_papers)
                cmp_rows.append({
                    "id": vid,
                    "name": "AAAI" if vid == "venue:aaai" else "IJCAI",
                    "type": "Venue",
                    "paper_count": matched_n,
                    "total_papers": total_n,
                    "share": round(matched_n / total_n, 4) if total_n else 0.0,
                })
            return ToolResult(
                tool="aggregate",
                args=args,
                title=f"Venue comparison: {scope}",
                columns=[
                    column("name", "Venue"),
                    column("paper_count", "Matched papers", "number"),
                    column("total_papers", "Total papers", "number"),
                    column("share", "Share", "percent"),
                ],
                rows=cmp_rows,
                ids=[r["id"] for r in cmp_rows],
                paper_ids=sorted(base)[:20],
                source_kind="graph",
                empty=all(r["paper_count"] == 0 for r in cmp_rows),
                note=f"Compared {len(cmp_rows)} venues on {scope}.",
                result_kind="venue_compare",
                metric="paper_count",
                metric_label="Matched papers",
                total_count=len(cmp_rows),
                population_papers=sum(r["paper_count"] for r in cmp_rows),
            )
        organization_filters = flt if (restrict_sector_rows or "country" in flt or (grouping == "organization" and "sector" in flt)) else {}
        if growth:
            if grouping != "organization":
                raise UnsupportedRequest("Growth of a method, topic, task or dataset is answered by the trend tool.")
            has_subject = any(k in flt for k in SUBJECT_FILTER_KEYS) or any(k in anchors for k in subject_kinds)
            if not has_subject:
                raise UnsupportedRequest("A change in share needs a subject: a method, task, dataset or topic.")
            compared = self._aggregate_growth(
                args, base, population(False), wanted_groups, options, metric_key, lim, scope, flt, anchors,
                organization_filters=organization_filters,
            )
            if split_note:
                compared.note = f"{split_note} {compared.note}".strip()
            return compared

        basis = None
        caveats: list[str] = []
        scope_organizations = flt.get("organization_id") or anchors.get("organization")
        scope_researchers = flt.get("researcher_id") or anchors.get("researcher")
        country_scope = grouping in ("country", "country_pair") or "country" in flt
        uses_organizations = (country_scope or grouping in ("organization", "sector") or bool(scope_organizations)
                              or "sector" in flt or "organization_all" in flt)
        if uses_organizations:
            basis = ATTRIBUTION_BASIS
            caveats += self._attribution_caveats()
        if country_scope:
            caveats.append(self.backend.country_coverage_note())

        index = self.backend.attribution() if uses_organizations else None
        exact = index is not None and index.has_authorships
        if grouping == "researcher" and scope_organizations:
            caveats.append(
                "Only papers on which the researcher listed that organization are counted." if exact else
                "These are all authors of the organization's papers, outside co-authors included, "
                "because who listed the organization is not available."
            )
        elif grouping == "organization" and scope_researchers and not exact:
            caveats.append("These count every organization on the researcher's papers, co-authors' included.")

        def group_papers(papers: set[str]) -> dict[Any, list[str]]:
            """One attribution rule, used for a count and for the total it is a share of."""
            if grouping == "sector":
                sectors = self.backend.sector_paper_groups(papers)
                return {sector: sectors.get(sector, []) for sector in flt.get("sector", SECTORS)}
            if grouping in ("country", "country_pair"):
                return self.backend.country_paper_groups(papers, flt, pairs=grouping == "country_pair")
            if grouping == "organization":
                found = self.backend.affiliation_groups(papers, organization_filters)
                if scope_researchers and exact:
                    for oid in list(found):
                        listed = index.researchers_at([oid], found[oid])
                        found[oid] = sorted({p for r in scope_researchers for p in listed.get(r, [])})
                    found = {k: v for k, v in found.items() if v}
                return found
            if grouping == "researcher" and scope_organizations and exact:
                return index.researchers_at(scope_organizations, papers)
            return self.backend.paper_groups(sorted(papers), grouping)

        groups = group_papers(base)

        if wanted_groups:
            groups = {key: groups.get(key, []) for key in wanted_groups}
            if found_set or len(wanted_groups) > MAX_COMPARED:
                # A set handed on from an earlier step: members with nothing to count are not results.
                dropped = sum(1 for v in groups.values() if not v)
                groups = {k: v for k, v in groups.items() if v}
                if dropped:
                    caveats.append(f"{dropped} of the {len(wanted_groups)} given {_PLURAL[grouping]} have no matching paper.")
            # Otherwise this is a comparison, and a named entity with nothing to count is shown as zero.

        if yearly:
            return self._aggregate_yearly(args, base, groups, bool(wanted_groups), lim, scope, basis, caveats,
                                          group_kind=grouping)
        needs_citations = metric_key == "citations"
        citations = self.backend.citation_counts(sorted(base)) if needs_citations and base else {}

        denominators: dict[Any, int] = {}
        share_of = ""
        if metric_key == "share":
            if grouping in ("year", "venue"):
                everything = self.backend.paper_groups(sorted(population(False)), grouping)
                denominators = {k: len(v) for k, v in everything.items()}
                share_of = f"all papers of that {grouping} in scope"
            elif grouping in ("organization", "researcher") and any(k in flt or k in anchors for k in (*SUBJECT_FILTER_KEYS, *subject_kinds)):
                denominators = {k: len(v) for k, v in group_papers(population(False)).items()}
                share_of = f"each {grouping}'s own papers"
            else:
                denominators = {k: len(base) for k in groups}
                share_of = f"the {len(base)} matching papers"

        rows: list[dict[str, Any]] = []
        for key, pids in groups.items():
            row: dict[str, Any] = {"id": key, "paper_count": len(pids)}
            if needs_citations:
                row["citations"] = sum(citations.get(p, 0) for p in pids)
            if metric_key == "share":
                total = denominators.get(key, 0)
                row["denominator"] = total
                # A share of nothing is undefined, not zero.
                row["share"] = round(len(pids) / total, 6) if total else None
                if grouping == "year":
                    row["year_total_papers"] = total
            rows.append(row)

        value_key = {"paper_count": "paper_count", "citations": "citations", "share": "share"}[metric_key]
        if grouping == "year":
            rows.sort(key=lambda r: r["id"])
        else:
            rows.sort(key=lambda r: (r[value_key] is None, -(r[value_key] or 0), -r["paper_count"], str(r["id"])))
            previous: Any = object()
            rank_here = 0
            for position, row in enumerate(rows, 1):
                if row[value_key] is None:
                    continue
                if row[value_key] != previous:
                    rank_here, previous = position, row[value_key]
                row["rank"] = rank_here
        total_groups = len(rows)
        shown = rows if grouping == "year" else rows[:lim]
        context_rows = [] if grouping == "year" or wanted_groups else [
            r for r in rows[len(shown):CONTEXT_SIZE] if r["paper_count"]
        ]

        listed = [*shown, *context_rows]
        # Example papers are ordered by citations; only the listed rows' papers need counting.
        if not needs_citations:
            citations = self.backend.citation_counts(sorted({p for r in listed for p in groups[r["id"]]}))
        for r in listed:
            r["paper_ids"] = sorted(groups[r["id"]], key=lambda p: (-citations.get(p, 0), p))[:15]

        if grouping == "country":
            names = COUNTRY_NAMES
        elif grouping == "country_pair":
            names = {key: " / ".join(COUNTRY_NAMES[code] for code in key.split("+")) for key in groups}
        else:
            names = {} if grouping == "year" else self._names([str(r["id"]) for r in listed])
        for r in listed:
            key = r["id"]
            r["name"] = str(key) if grouping == "year" else names.get(key, str(key))
            r["type"] = "CountryPair" if grouping == "country_pair" else grouping.capitalize()
            if grouping == "year":
                r["year"] = int(key)
            elif grouping == "sector":
                r["sector"] = str(key)
            r["id"] = str(key)
        if grouping == "year":
            year_sum = sum(r["paper_count"] for r in shown)
            for r in shown:
                r["total_papers"] = year_sum

        # Naming the entities to report is a comparison, even of one: its count says nothing about
        # who has the most.
        comparing = bool(wanted_groups) and not found_set and len(wanted_groups) <= MAX_COMPARED
        plural = _PLURAL[grouping]
        nonzero = any(r["paper_count"] for r in shown)
        if not shown or not nonzero:
            note = f"No papers match {scope}. {self._year_note(flt)}".strip()
        elif grouping == "year":
            note = f"Counted {len(base)} distinct papers by year, for {scope}."
        elif comparing:
            note = f"Compared {total_groups} named {plural} by {METRIC_LABELS[value_key].lower()} ({scope})."
            if grouping == "organization" and total_groups == 1:
                note += " This measures the named organization's own output. Use neighbors for its collaboration partners."
        else:
            noun = plural if total_groups != 1 else grouping
            note = f"Ranked {total_groups} {noun} by {METRIC_LABELS[value_key].lower()} over {len(base)} distinct papers ({scope})."
            if total_groups > len(shown):
                note += f" The rows show the top {len(shown)}."
            if len(shown) < total_groups and rows[len(shown)][value_key] == shown[-1][value_key]:
                note += " Entries tied with the last row are not shown."
        if share_of:
            note += f" Shares are of {share_of}."

        nodes: list[dict[str, Any]] = []
        edges: list[dict[str, Any]] = []
        if shown and nonzero and grouping not in ("year", "venue", "sector", "country", "country_pair"):
            context = [i for k, v in flt.items() if k.endswith("_id") for i in v[:2]]
            context += [i for k, v in anchors.items() if k not in ("paper", "venue") for i in v[:2]]
            nodes, edges = ranked_graph(
                self.backend, shown, anchor_ids=context, value_key=value_key, metric_label=METRIC_LABELS[value_key],
                papers_by_id={r["id"]: groups[r["id"]] for r in listed},
                context_rows=context_rows,
            )

        evidence_rows = shown[:5]
        pids = [p for r in evidence_rows for p in r["paper_ids"][:4]]
        noun_title = grouping.capitalize()
        columns = [column("name", noun_title)]
        if grouping != "year":
            columns.insert(0, column("rank", "Rank", "int"))
        share_meaning = f"matching papers divided by {share_of}" if value_key == "share" and share_of else None
        columns.append(metric_column(value_key, meaning=share_meaning))
        if value_key != "paper_count":
            columns.append(metric_column("paper_count"))
        if value_key == "share":
            denom_meaning = f"denominator for share ({share_of})" if share_of else None
            columns.append(column("denominator", "Out of", "int", meaning=denom_meaning))
        if grouping == "year":
            chart = {"type": "lines", "x": "year", "value": value_key, "label": METRIC_LABELS[value_key],
                     "format": _METRIC_FORMATS[value_key]}
        else:
            chart = bars(value_key, METRIC_LABELS[value_key], _METRIC_FORMATS[value_key]) if len(shown) > 1 else {}
        return ToolResult(
            tool="aggregate",
            args=args,
            title=f"{METRIC_LABELS[value_key]} by {grouping}: {scope}",
            columns=columns,
            chart=chart if nonzero else {},
            rows=shown if nonzero else [],
            ids=[r["id"] for r in shown] if nonzero else [],
            paper_ids=list(dict.fromkeys(pids))[:100],
            subgraph_nodes=nodes,
            subgraph_edges=edges,
            source_kind="graph",
            empty=not (shown and nonzero),
            note=note,
            result_kind="series" if grouping == "year" else ("comparison" if comparing else "ranking"),
            metric=value_key,
            metric_label=METRIC_LABELS[value_key],
            total_count=total_groups,
            population_papers=len(base),
            basis=basis,
            caveats=caveats,
            context_rows=context_rows if nonzero else [],
        )

    def _aggregate_yearly(
        self,
        args: dict[str, Any],
        base: set[str],
        groups: dict[Any, list[str]],
        named: bool,
        limit: int,
        scope: str,
        basis: str | None,
        caveats: list[str],
        *, group_kind: str = "organization",
    ) -> ToolResult:
        """Papers per group per year, for named groups or the largest ones."""
        ordered = sorted(groups.items(), key=lambda kv: (-len(kv[1]), str(kv[0])))
        shown = ordered if named and len(ordered) <= MAX_COMPARED else ordered[: min(limit, MAX_COMPARED)]
        years = self.backend.paper_groups(sorted(base), "year")
        year_of = {pid: int(year) for year, pids in years.items() for pid in pids}
        names = self._names([str(k) for k, _ in shown]) if group_kind == "organization" else COUNTRY_NAMES if group_kind == "country" else {}
        if group_kind == "country":
            filters = args["filters"]
            lo = max(CORPUS_YEARS[0], filters.get("year_min", CORPUS_YEARS[0]))
            hi = min(CORPUS_YEARS[1], filters.get("year_max", CORPUS_YEARS[1]))
            years = {int(year): papers for year, papers in years.items()}
            years = {year: years.get(year, []) for year in range(lo, hi + 1)}
        label = group_kind.capitalize()
        rows: list[dict[str, Any]] = []
        for key, pids in shown:
            by_year: dict[int, list[str]] = defaultdict(list)
            for pid in pids:
                if pid in year_of:
                    by_year[year_of[pid]].append(pid)
            for year in sorted(years, key=int):
                found = sorted(by_year.get(int(year), []))
                rows.append({
                    "id": key, "name": names.get(key, str(key)), "type": label, "year": int(year),
                    **({"sector": key} if group_kind == "sector" else {}),
                    "paper_count": len(found), "total_papers": len(pids), "paper_ids": found[:5],
                })
        totals = [
            {"id": k, "name": names.get(k, str(k)), "type": "Organization", "paper_count": len(v), "rank": i,
             "paper_ids": sorted(v)[:5]}
            for i, (k, v) in enumerate(shown, 1)
        ]
        context = [i for key, v in args["filters"].items() if key.endswith("_id") for i in v[:2]]
        context += [i for i in args["entity_ids"] if not i.startswith(("organization:", "paper:", "venue:"))]
        nodes, edges = ranked_graph(
            self.backend, totals, anchor_ids=context, metric_label=METRIC_LABELS["paper_count"],
            papers_by_id=dict(shown),
        ) if base and group_kind == "organization" else ([], [])
        note = f"Counted papers per year for {len(shown)} {_PLURAL[group_kind]} ({scope})."
        if len(ordered) > len(shown):
            note += f" {len(ordered)} {_PLURAL[group_kind]} match. The largest {len(shown)} are shown."
        return ToolResult(
            tool="aggregate",
            args=args,
            title=f"Papers per year by {group_kind}: {scope}",
            columns=[column("name", label), column("year", "Year"), metric_column("paper_count"),
                     column("total_papers", "All years", "int")],
            chart={"type": "lines", "x": "year", "value": "paper_count", "series": "name",
                   "label": METRIC_LABELS["paper_count"], "format": "int"} if base else {},
            rows=rows if base else [],
            ids=[str(k) for k, _ in shown] if base else [],
            paper_ids=list(dict.fromkeys(p for r in rows for p in r["paper_ids"]))[:100],
            subgraph_nodes=nodes,
            subgraph_edges=edges,
            source_kind="graph",
            empty=not base or not rows,
            note=note,
            result_kind="series",
            metric="paper_count",
            metric_label=METRIC_LABELS["paper_count"],
            total_count=len(ordered),
            population_papers=len(base),
            basis=basis,
            caveats=caveats,
        )

    def _aggregate_growth(
        self,
        args: dict[str, Any],
        subject: set[str],
        everything: set[str],
        wanted: list[str] | None,
        options: dict[str, Any],
        metric_key: str,
        limit: int,
        scope: str,
        flt: dict[str, Any],
        anchors: dict[str, list[str]],
        *,
        organization_filters: dict[str, Any],
    ) -> ToolResult:
        """Each organization's papers on a subject, against all its papers, before and after a year."""
        cutoff = int(options.get("after_year", 2022))
        min_total = int(options.get("min_post_total_papers", self.min_post_total_papers))
        min_subject = int(options.get("min_post_subject_papers", self.min_post_subject_papers))
        only_increased = bool(options.get("only_increased"))

        subject_groups = self.backend.affiliation_groups(subject, organization_filters)
        total_groups = self.backend.affiliation_groups(everything, organization_filters)
        years = {int(y): set(p) for y, p in self.backend.paper_groups(sorted(everything), "year").items()}
        late = set().union(*(p for y, p in years.items() if y > cutoff)) if years else set()
        pre_years = sum(1 for y in years if y <= cutoff)
        post_years = sum(1 for y in years if y > cutoff)
        if not pre_years or not post_years:
            raise UnsupportedRequest(
                f"Comparing before and after {cutoff} needs years on both sides inside {CORPUS_YEARS[0]} to "
                f"{CORPUS_YEARS[1]}. The split year goes in after_year; year_min and year_max cut off one side, "
                "so leave them out of filters."
            )

        organizations = list(wanted) if wanted else sorted(subject_groups)
        value_key = "count_delta_per_year" if metric_key == "count_growth" else "share_delta"
        summary: list[dict[str, Any]] = []
        excluded = 0
        undefined = 0
        for oid in organizations:
            totals = total_groups.get(oid) or []
            if not totals:
                continue
            about = set(subject_groups.get(oid) or [])
            post_t = sum(1 for p in totals if p in late)
            pre_t = len(totals) - post_t
            post_s = len(about & late)
            pre_s = len(about) - post_s
            # With no paper on one side there is no share there, so no change either.
            pre_share = (pre_s / pre_t) if pre_t else None
            post_share = (post_s / post_t) if post_t else None
            delta = None if pre_share is None or post_share is None else post_share - pre_share
            row = {
                "id": oid,
                "type": "Organization",
                "pre_papers": f"{pre_s} of {pre_t}",
                "post_papers": f"{post_s} of {post_t}",
                "pre_subject_papers": pre_s,
                "pre_total_papers": pre_t,
                "pre_share": None if pre_share is None else round(pre_share, 4),
                "post_subject_papers": post_s,
                "post_total_papers": post_t,
                "post_share": None if post_share is None else round(post_share, 4),
                "share_delta": None if delta is None else round(delta, 4),
                "count_delta_per_year": round(post_s / post_years - pre_s / pre_years, 3),
                "paper_count": len(about),
                "paper_ids": sorted(about & late)[:3],
            }
            if post_t < min_total or post_s < min_subject:
                excluded += 1
                continue
            if row[value_key] is None:
                undefined += 1
                continue
            # "Increased" is judged by the metric that was asked for.
            if only_increased and not row[value_key] > 0:
                continue
            summary.append(row)
        summary.sort(key=lambda r: (
            -r[value_key], -r["post_subject_papers"], -r["post_total_papers"], r["id"],
        ))
        shown = summary[:limit]
        names = self._names([r["id"] for r in shown])
        for position, r in enumerate(shown, 1):
            r["rank"] = position
            r["name"] = names.get(r["id"], r["id"])
        context = [i for k, v in flt.items() if k.endswith("_id") for i in v[:2]]
        context += [i for k, v in anchors.items() if k not in ("paper", "venue") for i in v[:2]]
        nodes, edges = ranked_graph(
            self.backend, shown, anchor_ids=context, value_key=value_key, metric_label=METRIC_LABELS[value_key],
            papers_by_id={r["id"]: subject_groups.get(r["id"], []) for r in shown},
        )
        shown_pids = [p for r in shown for p in r["paper_ids"]]
        caveats = self._attribution_caveats()
        if "country" in flt:
            caveats.append(self.backend.country_coverage_note())
        if undefined:
            caveats.append(
                f"{undefined} organization(s) have no paper at all up to {cutoff}, so their change in share "
                "is undefined and they are not ranked."
            )
        note = (
            f"Compared papers up to {cutoff} with papers after {cutoff} for {scope} "
            f"(minimum after {cutoff}: {min_total} papers in all, {min_subject} on the subject): "
            f"{len(summary)} organization(s) qualified, {excluded} were below the minimum; "
            f"showing {len(shown)} ordered by {METRIC_LABELS[value_key].lower()}."
        )
        columns = [
            column("rank", "Rank", "int"), column("name", "Organization"), metric_column(value_key),
            column("pre_papers", f"Subject papers up to {cutoff}"),
            column("post_papers", f"Subject papers after {cutoff}"),
        ]
        if value_key == "share_delta":
            columns += [column("pre_share", f"Share up to {cutoff}", "share"),
                        column("post_share", f"Share after {cutoff}", "share")]
        chart: dict[str, Any] = {}
        if shown:
            chart = (
                {"type": "change", "from": "pre_share", "to": "post_share", "format": "share",
                 "from_label": f"Up to {cutoff}", "to_label": f"After {cutoff}", "label": "Share of papers"}
                if value_key == "share_delta" else bars(value_key, METRIC_LABELS[value_key], "number")
            )
        return ToolResult(
            tool="aggregate",
            args=args,
            title=f"{METRIC_LABELS[value_key]} by organization: {scope}",
            columns=columns,
            chart=chart,
            rows=shown,
            ids=[r["id"] for r in shown],
            paper_ids=list(dict.fromkeys(shown_pids))[:100],
            subgraph_nodes=nodes,
            subgraph_edges=edges,
            source_kind="graph",
            empty=not shown,
            note=note,
            result_kind="ranking",
            metric=value_key,
            metric_label=METRIC_LABELS[value_key],
            total_count=len(summary),
            population_papers=len(subject),
            basis=ATTRIBUTION_BASIS,
            caveats=caveats,
        )

    # 6. rank(network, scope, measure)
    def _resolve_scope_subject(self, scope: str) -> tuple[str | None, str | None, str]:
        """Resolve a scope ID or free-text subject name to (subject_id, subject_kind, subject_name)."""
        if ":" in scope:
            nodes = self.backend.get_nodes_by_ids([scope])
            if nodes:
                n = nodes[0]
                return str(n["id"]), str(n.get("label") or ""), str(n.get("name") or scope)
            return scope, None, scope
        raw_hits = self.backend.find_nodes(None, scope, limit=15)
        subj_hits = [r for r in raw_hits if r.get("label") in ("Topic", "Method", "Task", "Dataset")]
        if not subj_hits:
            alias_hits = self.display_alias_candidates(scope)
            if alias_hits:
                subj_hits = self.backend.get_nodes_by_ids([m["id"] for m in alias_hits[:5]])
        if not subj_hits and self.vector_search_fn is not None:
            vec_hits = self.vector_search_fn(scope, None, 10)
            subj_hits = [r for r in vec_hits if r.get("label") in ("Topic", "Method", "Task", "Dataset")]
        if not subj_hits:
            return None, None, scope
        variants = _stem_variants(scope)

        def _score(r: dict[str, Any]) -> tuple[int, int, str]:
            nm_l = str(r.get("name") or "").strip().lower()
            key_l = str(r.get("key") or "").strip().lower()
            exact = 0 if (nm_l == scope.strip().lower() or nm_l in variants or key_l in variants) else 1
            pc = int(r.get("paper_count") or 0) or self.subject_paper_count(str(r["id"]))
            return (exact, -pc, str(r["id"]))

        subj_hits.sort(key=_score)
        best = subj_hits[0]
        return str(best["id"]), str(best.get("label") or ""), str(best.get("name") or scope)

    def _rca_fallback_rows(
        self,
        *,
        subject_id: str | None,
        candidate_names: set[str],
        limit: int,
    ) -> tuple[list[dict[str, Any]], str | None]:
        """Look up organization specialization in trends/group-interest.csv."""
        rows = self._load_group_interest()
        if not rows:
            return [], None
        org_re = re.compile(r"^organization:(.+?)\s*\((organization:[^)]+)\)$")
        matched_rows: list[dict[str, Any]] = []
        matched_name: str | None = None
        for r in rows:
            sid = str(r.get("subject") or "")
            sname = str(r.get("subject_name") or "").strip()
            if (subject_id and sid == subject_id) or (sname.lower() in candidate_names):
                grp = str(r.get("group") or "")
                m = org_re.match(grp)
                if m:
                    org_name, org_id = m.group(1).strip(), m.group(2).strip()
                elif grp.startswith("organization:"):
                    org_name, org_id = grp, grp
                else:
                    continue
                matched_name = matched_name or sname or sid
                try:
                    rca = round(float(r.get("rca") or 0.0), 4)
                    share = round(float(r.get("share_of_group") or 0.0), 4)
                    sp_cnt = int(float(r.get("group_papers_in_subject") or 0))
                    tot_cnt = int(float(r.get("group_papers") or 0))
                    fay_raw = r.get("first_active_year")
                    fay = int(float(fay_raw)) if fay_raw else None
                except (TypeError, ValueError):
                    continue
                matched_rows.append({
                    "id": org_id,
                    "name": org_name,
                    "rca": rca,
                    "share_of_group": share,
                    "subject_papers": sp_cnt,
                    "total_papers": tot_cnt,
                    "first_active_year": fay,
                })
        matched_rows.sort(key=lambda x: (-x["rca"], -x["subject_papers"], x["id"]))
        return matched_rows[:limit], matched_name

    def _scores(self, network: str) -> list[dict[str, str]]:
        if network not in self._score_cache:
            self._score_cache[network] = self._load_csv(self.analysis_dir / "ranking" / f"scores-{network}.csv.gz")
        return self._score_cache[network]

    def _unavailable_measure(self, args: dict[str, Any], note: str) -> NoReturn:
        """Say that the measure cannot be computed: that is not the same as finding nothing."""
        raise UnsupportedRequest(note)

    def _ranked_result(
        self,
        args: dict[str, Any],
        rows: list[dict[str, Any]],
        *,
        metric: str,
        label: str,
        source_kind: str,
        note: str,
        anchor_ids: list[str] | None = None,
        total_count: int | None = None,
        caveats: list[str] | None = None,
    ) -> ToolResult:
        rows = [{**r, "rank": position, "type": r.get("type") or label} for position, r in enumerate(rows, 1)]
        nodes: list[dict[str, Any]] = []
        edges: list[dict[str, Any]] = []
        if rows:
            nodes, edges = ranked_graph(
                self.backend, rows, anchor_ids=anchor_ids or [], value_key=metric,
                metric_label=METRIC_LABELS.get(metric, metric),
            )
        mixed = len({r["type"] for r in rows}) > 1
        columns = [column("rank", "Rank", "int"), column("name", "Name" if mixed else label)]
        if mixed:
            columns.append(column("type", "Type"))
        columns.append(metric_column(metric))
        if any("subject_papers" in r for r in rows):
            columns.append(column("subject_papers", "Papers on the subject", "int"))
        return ToolResult(
            tool="rank",
            args=args,
            title=f"{METRIC_LABELS.get(metric, metric)} ranking",
            columns=columns,
            chart=bars(metric, METRIC_LABELS.get(metric, metric), _METRIC_FORMATS.get(metric, "number")) if len(rows) > 1 else {},
            rows=rows,
            ids=[r["id"] for r in rows],
            subgraph_nodes=nodes,
            subgraph_edges=edges,
            source_kind=source_kind,
            empty=len(rows) == 0,
            note=note,
            result_kind="ranking",
            metric=metric,
            metric_label=METRIC_LABELS.get(metric, metric),
            total_count=total_count,
            caveats=caveats or [],
        )

    def _counted_rank(
        self, args: dict[str, Any], network: str, label: str, measure: str, subject: tuple[str, str] | None, limit: int,
    ) -> ToolResult:
        """A "ranking by publications or citations" is a count over papers, not a network measure."""
        if label not in ("Organization", "Researcher"):
            return self._unavailable_measure(
                args, f"{METRIC_LABELS.get(measure, measure)} is not defined for the {_NETWORKS[network][1]}."
            )
        filters = {}
        if subject:
            filters[f"{subject[1].lower()}_id"] = subject[0]
        counted = self.aggregate([], by=label.lower(), metric=measure, filters=filters, limit=limit)
        return counted.model_copy(update={"tool": "rank", "args": args})

    def rank(
        self,
        network: str = "N1",
        scope: str | None = None,
        measure: str | None = None,
        limit: int = 20,
        entity_type: str | None = None,
    ) -> ToolResult:
        """Rank by exactly the requested measure, or say that it is not available."""
        lim = max(1, min(int(limit), 50))
        network = str(network or "N1").upper()
        if network not in _NETWORKS:
            raise UnsupportedRequest(f"Unknown network {network!r}. Networks: N1, N2, N3, N4.")
        wanted = None
        if measure:
            wanted = _RANK_MEASURES.get(str(measure).strip().lower().replace(" ", "_").replace("-", "_"))
        args = {"network": network, "scope": scope, "measure": wanted or measure, "limit": lim}
        if measure and wanted is None:
            return self._unavailable_measure(
                args,
                f"The measure {measure!r} is not available. Available: PageRank, betweenness, eigenvector, degree, "
                "weighted degree, publications, citations inside the corpus; with a subject, lift, RCA and personalized PageRank.",
            )
        label = entity_type or _NETWORKS[network][0]
        if scope:
            return self._scoped_rank(args, network, str(scope), wanted or "lift", label, lim)

        wanted = wanted or "pagerank"
        args["measure"] = wanted
        if wanted in ("lift", "rca", "ppr_score"):
            return self._unavailable_measure(args, f"{METRIC_LABELS[wanted]} needs a subject: a topic, method, task or dataset.")
        if wanted == "paper_count" or (wanted == "citations" and network != "N3"):
            if label == "Mixed":
                label = "Organization"
            return self._counted_rank(args, network, label, wanted, None, lim)

        measured = "in_corpus_citations" if wanted == "citations" else wanted
        table = self._scores(network)
        if not table:
            # Small fixtures ship only the summary JSON, which is ordered by PageRank.
            data = self._load_json(self.analysis_dir / "ranking" / f"ranking-{network}.json")
            if not data or wanted != "pagerank":
                return self._unavailable_measure(args, f"{METRIC_LABELS[measured]} scores for {network} are not available.")
            summary = data.get("top") or [r for rows in (data.get("top_by_label") or {}).values() for r in rows]
            summary = sorted(summary, key=lambda r: -float(r.get("pagerank") or 0))[:lim]
            types = {n["id"]: n["label"] for n in self.backend.get_nodes_by_ids([r["id"] for r in summary])}
            summary = [{**r, "type": types.get(r["id"]) or r.get("label")} for r in summary]
            return self._ranked_result(
                args, summary, metric="pagerank", label=label, source_kind="precomputed_analysis_v2",
                note=f"PageRank on the {_NETWORKS[network][1]} ({network}).",
            )

        scored: list[tuple[float, dict[str, str]]] = []
        for r in table:
            if label != "Mixed" and network == "N4" and r.get("label") != label:
                continue
            try:
                value = float(r.get(measured) or "nan")
            except ValueError:
                continue
            if value == value:  # skip NaN
                scored.append((value, r))
        if not scored:
            return self._unavailable_measure(
                args, f"{METRIC_LABELS.get(measured, measured)} was not computed for the {_NETWORKS[network][1]} ({network})."
            )
        scored.sort(key=lambda item: (-item[0], item[1]["id"]))
        rows = []
        for value, r in scored[:lim]:
            row = {"id": r["id"], "name": r.get("name") or r["id"],
                   "type": r.get("label") or _KIND_LABEL.get(r["id"].split(":", 1)[0]) or label,
                   measured: int(value) if measured in ("degree", "in_corpus_citations") else value}
            if measured != "degree":
                row["degree"] = int(float(r.get("degree") or 0))
            rows.append(row)
        data = self._load_json(self.analysis_dir / "ranking" / f"ranking-{network}.json") or {}
        note = (
            f"Ranked all {len(scored)} nodes of the {_NETWORKS[network][1]} ({network}) by "
            f"{METRIC_LABELS[measured]}; showing the top {len(rows)}."
        )
        if data.get("sparsity_note"):
            note += f" {data['sparsity_note']}"
        return self._ranked_result(
            args, rows, metric=measured, label=label, source_kind="precomputed_analysis_v2",
            note=note, total_count=len(scored),
        )

    def _scoped_rank(
        self, args: dict[str, Any], network: str, scope: str, measure: str, label: str, limit: int,
    ) -> ToolResult:
        target = "Researcher" if label == "Researcher" else "Organization"
        subject_id, subject_kind, subject_name = self._resolve_scope_subject(scope)
        if measure in ("paper_count", "citations"):
            if not subject_id or not subject_kind:
                return self._unavailable_measure(args, f"No topic, method, task or dataset matches {scope!r}.")
            return self._counted_rank(args, network, target, measure, (subject_id, subject_kind), limit)
        if measure not in ("lift", "rca", "ppr_score"):
            return self._unavailable_measure(
                args,
                f"{METRIC_LABELS.get(measure, measure)} was computed for whole networks, not for one subject. "
                "Within a subject: lift, RCA, personalized PageRank, publications or citations.",
            )
        anchor = [subject_id] if subject_id else []
        args["measure"] = measure

        if self._ppr_cache is None:
            self._ppr_cache = self._load_json(self.analysis_dir / "ranking" / "personalized-pagerank.json") or {}
        candidate_names = {scope.strip().lower()}
        if subject_name:
            candidate_names.add(subject_name.strip().lower())
        for cname in list(candidate_names):
            candidate_names.update(str(m["name"]).strip().lower() for m in self._display_alias_map().get(cname, []) if m.get("name"))

        if measure == "lift":
            subjects = self._ppr_cache.get("subjects", {})
            matched: tuple[str, str, dict[str, Any]] | None = None
            for kind, items in subjects.items():
                for sid, data in items.items():
                    if sid in (scope, subject_id) or (
                        ":" not in scope and str(data.get("name", "")).strip().lower() in candidate_names
                    ):
                        matched = (kind, sid, data)
                        break
                if matched:
                    break
            if matched:
                kind, sid, data = matched
                rows = list(data.get("top", {}).get(target, []))[:limit]
                return self._ranked_result(
                    args, rows, metric="lift", label=target,
                    source_kind=("precomputed_analysis_v2" if self.analysis_version == "analysis-final-exam-v2" else
                                 self.analysis_version), anchor_ids=[sid],
                    note=(
                        f"Precomputed personalized PageRank lift ({self.analysis_version}) for "
                        f"{kind} {data['name']!r} ({data['papers']} papers)."
                    ),
                )

        if measure in ("lift", "ppr_score") and subject_id:
            calculator = self._get_ppr_compute()
            was_cached = calculator.is_cached(subject_id)
            computed = calculator.compute(subject_id, kind=subject_kind)
            if computed:
                key = "top_by_raw_ppr" if measure == "ppr_score" else "top"
                rows = list(computed.get(key, {}).get(target, []))[:limit]
                if rows:
                    return self._ranked_result(
                        args, rows, metric=measure, label=target, source_kind="on_demand_ppr", anchor_ids=anchor,
                        note=(
                            f"On-demand {METRIC_LABELS[measure].lower()} on N4 (damping=0.85, same definition as "
                            f"{self.analysis_version}{', cached' if was_cached else ''}) for "
                            f"{computed['kind']} {computed['name']!r} ({computed['papers']} papers)."
                        ),
                    )

        if measure in ("lift", "rca") and target == "Organization":
            rca_rows, rca_name = self._rca_fallback_rows(subject_id=subject_id, candidate_names=candidate_names, limit=limit)
            if rca_rows:
                args["measure"] = "rca"
                stand_in = " Lift was not available, so this is a different measure." if measure == "lift" else ""
                return self._ranked_result(
                    args, rca_rows, metric="rca", label=target, source_kind="rca_fallback_group_interest", anchor_ids=anchor,
                    note=(
                        f"Ranked by revealed comparative advantage (RCA) from trends/group-interest.csv for "
                        f"{rca_name or subject_name or scope!r}.{stand_in}"
                    ),
                    caveats=[stand_in.strip()] if stand_in else [],
                )

        return self._unavailable_measure(args, f"No specialization records (precomputed, on-demand PPR, or RCA) found for scope {scope!r}.")

    # 7. community(id)
    def community(self, node_or_community_id: str, network: str | None = None) -> ToolResult:
        # Check research communities (Phase 3) first, then N1/N2 S3 communities
        if self._research_comms_cache is None:
            self._research_comms_cache = self._load_json(self.rag_dir / "research-communities.json") or {}

        cid_q = node_or_community_id.strip()
        if cid_q.startswith("research:") or (self._research_comms_cache and cid_q in (self._research_comms_cache.get("communities") or {})):
            comms = self._research_comms_cache.get("communities") or {}
            c = comms.get(cid_q)
            if c:
                members = [
                    {"id": m["id"], "name": m["name"], "type": m.get("label"), "paper_count": m.get("papers")}
                    for m in c.get("members", [])
                ]
                papers = [p["id"] for p in c.get("top_papers", [])]
                nodes, edges = subject_graph(
                    self.backend, members, value_key="paper_count", metric_label="Papers", papers_by_id={},
                )
                paper_nodes, paper_edges = self._community_evidence(nodes, papers)
                return ToolResult(
                    tool="community",
                    args={"node_or_community_id": cid_q, "network": "research"},
                    title=f"Research community {cid_q}",
                    columns=[column("name", "Member"), column("type", "Type"), column("paper_count", "Papers", "int")],
                    chart=bars("paper_count", "Papers") if len(members) > 1 else {},
                    rows=members[:25],
                    ids=[m["id"] for m in members],
                    paper_ids=papers,
                    subgraph_nodes=paper_nodes or nodes,
                    subgraph_edges=paper_edges or edges,
                    source_kind="precomputed_rag_v1",
                    empty=not members,
                    note=(
                        f"Research-graph community {cid_q} (level {c.get('level')}, {c.get('size')} entities, "
                        f"{c.get('paper_count')} papers). The rows show its {min(25, len(members))} leading members."
                    ),
                    result_kind="community",
                    metric="paper_count",
                    metric_label="Papers",
                    total_count=c.get("size"),
                    details={
                        "community_id": cid_q, "level": c.get("level"), "size": c.get("size"),
                        "paper_count": c.get("paper_count"), "papers_by_year": c.get("papers_by_year"),
                        "top_organizations": c.get("top_organizations"),
                    },
                )

        # Check N1/N2 membership CSVs and communities JSON
        nets = [network] if network in ("N1", "N2") else ["N1", "N2"]
        for net in nets:
            cm = self._load_json(self.analysis_dir / "communities" / f"communities-{net}.json")
            if not cm:
                continue
            target_comm: str | None = None
            if cid_q.isdigit():
                target_comm = cid_q
            elif cid_q.startswith(f"{net.lower()}:") or cid_q.startswith(f"{net}:"):
                target_comm = cid_q.split(":", 1)[1]
            else:
                # Look up node ID in membership CSV
                for row in self._load_csv(self.analysis_dir / "communities" / f"membership-{net}.csv.gz"):
                    if row["id"] == cid_q:
                        target_comm = row["level0"]
                        break
            if target_comm is not None:
                labels = (cm.get("labels") or {}).get(target_comm, {})
                ki = (cm.get("key_individuals") or {}).get(target_comm, {})
                members_rows = [r["id"] for r in self._load_csv(self.analysis_dir / "communities" / f"membership-{net}.csv.gz") if r["level0"] == target_comm]
                if members_rows:
                    pagerank = {row["id"]: float(row["pagerank"]) for row in self._scores(net) if row.get("pagerank")}
                    members_rows.sort(key=lambda nid: (-pagerank.get(nid, 0), nid))
                    positions = {nid: index for index, nid in enumerate(members_rows, 1)}
                    display = members_rows[:25]
                    if cid_q in positions and cid_q not in display:
                        display[-1] = cid_q
                    sample = self.backend.get_nodes_by_ids(display)
                    report = self.community_report(f"{net}:{target_comm}")
                    report_title = report.rows[0].get("title", report.title) if report.rows else None
                    members = [{"id": n["id"], "name": n["name"], "type": n["label"], "rank": positions[n["id"]],
                                "pagerank": pagerank.get(n["id"]), "community_report": report_title} for n in sample]
                    nodes, edges = subject_graph(
                        self.backend, members, value_key=None, metric_label=None, papers_by_id={},
                    )
                    return ToolResult(
                        tool="community",
                        args={"node_or_community_id": cid_q, "network": net},
                        title=f"{net} community {target_comm}",
                        columns=[column("name", "Member"), column("rank", "Community rank", "int"),
                                 column("type", "Type"), metric_column("pagerank"), column("community_report", "Report")],
                        rows=members,
                        ids=members_rows,
                        subgraph_nodes=nodes,
                        subgraph_edges=[edge_dict(e) for e in self.backend.induced_edges(
                            [n["id"] for n in nodes], ["COAUTHORED_WITH", "COLLABORATED_WITH"])],
                        source_kind="precomputed_analysis_v2",
                        empty=False,
                        note=f"{net} Leiden community {target_comm} ({len(members_rows)} members, ordered by network PageRank).",
                        result_kind="community",
                        total_count=len(members_rows),
                        details={
                            "community_id": f"{net}:{target_comm}", "network": net, "size": len(members_rows),
                            "labels": labels, "key_individuals": ki, "report_title": report_title,
                        },
                    )

        return ToolResult(tool="community", args={"node_or_community_id": cid_q, "network": network}, empty=True,
                          note=f"No community found for {cid_q!r}.")

    def _community_evidence(self, member_nodes: list[dict[str, Any]], paper_ids: list[str]) -> tuple[list, list]:
        """A community's leading members with its leading papers and the stored links between them."""
        if not paper_ids or not member_nodes:
            return [], []
        papers = [
            node_dict(p["id"], "Paper", p["title"], role="evidence", year=p.get("year"))
            for p in self.backend.paper_rows(paper_ids[:8], limit=8)
        ]
        if not papers:
            return [], []
        nodes = member_nodes + papers
        edges = self.backend.induced_edges(
            [n["id"] for n in nodes], ["HAS_TOPIC", "USES_METHOD", "ADDRESSES_TASK", "USES_DATASET"])
        return nodes, [edge_dict(e) for e in edges]

    # 8. community_report(cid)
    def community_report(self, cid: str) -> ToolResult:
        if self._reports_cache is None:
            data = self._load_json(self.rag_dir / "community-reports.json") or {}
            self._reports_cache = {r["community_id"]: r for r in data.get("reports", [])}
        rep = self._reports_cache.get(cid)
        if not rep:
            return ToolResult(tool="community_report", args={"cid": cid}, empty=True,
                              note=f"Community report {cid!r} not found.")
        findings = [
            {"claim": kf.get("claim"), "paper_ids": list(kf.get("paper_ids") or [])}
            for kf in rep.get("key_findings", [])
        ]
        pids = list(dict.fromkeys(pid for kf in findings for pid in kf["paper_ids"]))
        nodes, edges = papers_and_subjects_graph(self.backend, pids)
        return ToolResult(
            tool="community_report",
            args={"cid": cid},
            title=f"Community report: {rep.get('title')}",
            columns=[column("claim", "Finding (AI-generated)")],
            rows=findings,
            ids=[cid],
            paper_ids=pids,
            subgraph_nodes=nodes,
            subgraph_edges=edges,
            source_kind="precomputed_rag_v1",
            empty=False,
            note=f"AI-generated community report '{rep.get('title')}'. {rep.get('summary') or ''}".strip(),
            result_kind="report",
            details={
                "community_id": cid, "title": rep.get("title"), "summary": rep.get("summary"),
                "paper_count": rep.get("paper_count"),
            },
        )

    # 9. trend(subject, period)
    def trend(
        self,
        subject_or_kind: str,
        period: tuple[int, int] | list[int] | None = None,
        trend_class: str | None = None,
        limit: int = 25,
        sort_by: str | None = None,
        measure: str | None = None,
    ) -> ToolResult:
        """Yearly paper counts and shares of subjects, over the whole corpus or a period of it.

        Every change measure is computed over the requested years only. The rising, declining
        and emerging classes were fitted on all five years, so for a shorter period rising and
        declining mean the sign of that period's own slope.
        """
        lim = max(1, min(int(limit), 100))
        if measure not in (None, "share", "paper_count"):
            raise UnsupportedRequest("Trend charts support share or paper_count.")
        if sort_by and sort_by not in TREND_SORTS:
            raise UnsupportedRequest(f"Trends can be ordered by {', '.join(TREND_SORTS)}, not {sort_by!r}.")
        if trend_class and trend_class not in TREND_CLASSES:
            raise UnsupportedRequest(f"trend_class is one of {', '.join(TREND_CLASSES)}, not {trend_class!r}.")
        years = self._period_years(period)
        whole = (years[0], years[-1]) == CORPUS_YEARS
        single = len(years) == 1
        change_sorts = ("slope_of_share", "share_change", "count_change", "cagr_of_share")
        if single and sort_by in change_sorts:
            raise UnsupportedRequest("A change needs at least two years; give a longer period.")
        if not whole and trend_class == "emerging":
            raise UnsupportedRequest("Emerging subjects are defined over 2021 to 2025 only; leave out the period.")
        if single and trend_class:
            raise UnsupportedRequest("Rising and declining need at least two years; give a longer period.")
        q = subject_or_kind.strip()
        q_low = q.lower()
        kinds = ("Topic", "Method", "Task", "Dataset")
        summary = self._load_json(self.analysis_dir / "trends" / "trends-summary.json") or {}
        caveats = list(summary.get("caveats", []))[:2]
        class_note = summary.get("classification_note", "descriptive (p <= 0.10 per subject, no multiple-testing correction)")
        if not whole:
            caveats.append(
                f"Change measures use {years[0]} to {years[-1]} only. The stored trend classes describe 2021 to 2025."
            )

        def _rows_for(kind: str) -> list[dict[str, Any]]:
            if kind not in self._trends_cache:
                self._trends_cache[kind] = self._load_csv(self.analysis_dir / "trends" / f"trends-{kind.lower()}.csv")
            return self._trends_cache[kind]

        args = {"subject_or_kind": subject_or_kind, "period": None if whole else [years[0], years[-1]]}
        if measure is not None:
            args["measure"] = measure
        matched_kind = next((k for k in kinds if k.lower() in (q_low, q_low.rstrip("s"))), None)
        if matched_kind is not None:
            order = sort_by or (
                "total_papers" if single else
                {"rising": "slope_of_share", "declining": "slope_of_share",
                 "emerging": "recent_window_papers"}.get(trend_class or "", "total_papers")
            )
            args.update(trend_class=trend_class, sort_by=order)
            filtered = []
            for raw in _rows_for(matched_kind):
                if trend_class and whole and raw["class"] != trend_class:
                    continue
                row = self._format_trend_row(raw, years)
                if trend_class and not whole:
                    slope = row.get("slope_of_share") or 0.0
                    if not (slope > 0 if trend_class == "rising" else slope < 0):
                        continue
                filtered.append(row)
            if not whole:
                filtered = [r for r in filtered if r["total_papers"]]
            ascending = trend_class == "declining"

            def _order_key(r: dict[str, Any]) -> tuple[int, float, int, str]:
                value = r.get(order)
                if value is None:
                    return (1, 0.0, -r["total_papers"], r["id"])
                return (0, float(value) if ascending else -float(value), -r["total_papers"], r["id"])

            filtered.sort(key=_order_key)
            rows = [{**r, "rank": position} for position, r in enumerate(filtered[:lim], 1)]
            group = f"{trend_class} " if trend_class else ""
            note = (
                f"{len(filtered)} {group}{matched_kind.lower()}s, {years[0]} to {years[-1]}, "
                f"ordered by {METRIC_LABELS[order].lower()} ({class_note if whole else 'sign of the slope over this period'})."
            )
            return self._trend_result(args, rows, len(filtered), order, note, caveats, years,
                                      title=f"{group.capitalize() or ''}{matched_kind} trends".strip())

        alias_ids = {m["id"] for m in self._display_alias_map().get(q_low, [])}
        variants = _stem_variants(q_low)
        matches = []
        for kind in kinds:
            for r in _rows_for(kind):
                nm_l = r["name"].strip().lower()
                if r["id"] == q or nm_l == q_low or r["id"] in alias_ids or nm_l in variants:
                    matches.append(self._format_trend_row(r, years))
        if not matches and ":" not in q:
            for kind in kinds:
                for r in _rows_for(kind):
                    if q_low in r["name"].strip().lower():
                        matches.append(self._format_trend_row(r, years))
        matches.sort(key=lambda r: (-r["total_papers"], r["id"]))
        note = (
            f"Matched {len(matches)} subject trend(s), {years[0]} to {years[-1]}."
            if matches else f"No trend is recorded for {subject_or_kind!r}."
        )
        title = f"Trend of {matches[0]['name']}" if len(matches) == 1 else f"Trends matching '{q}'"
        return self._trend_result(args, matches[:lim], len(matches), "total_papers", note, caveats, years, title=title)

    def _trend_result(
        self, args: dict[str, Any], rows: list[dict[str, Any]], total: int, order: str, note: str,
        caveats: list[str], years: list[int], *, title: str,
    ) -> ToolResult:
        papers_by_id: dict[str, list[str]] = {}
        for row in rows[:4]:
            found = self.backend.matching_paper_ids({
                f"{row['type'].lower()}_id": [row["id"]], "year_min": years[0], "year_max": years[-1],
            })
            papers_by_id[row["id"]] = [p["id"] for p in self.backend.paper_rows(found, limit=3)]
        nodes, edges = subject_graph(
            self.backend, rows, value_key=order, metric_label=METRIC_LABELS[order], papers_by_id=papers_by_id,
        ) if rows else ([], [])
        columns = [column("name", "Subject"), column("type", "Kind"), column("total_papers", "Papers", "int"),
                   column("papers_by_year", "Papers by year")]
        if len(years) > 1:
            columns += [
                column("first_share", f"Share {years[0]}", "share"), column("last_share", f"Share {years[-1]}", "share"),
                metric_column("share_change", "Change in share"), metric_column("count_change", "Change in papers"),
                metric_column("cagr_of_share"),
            ]
        else:
            columns.append(column("last_share", f"Share {years[0]}", "share"))
        if any(r.get("class") for r in rows):
            columns.append(column("class", "Trend over 2021-2025"))
        measure = args.get("measure")
        chart: dict[str, Any] = {}
        if rows:
            if len(years) == 1:
                chart = bars("total_papers", "Papers")
            elif measure is None:
                chart = {"type": "lines", "points": "share_by_year", "format": "share", "label": "Share of papers"}
            else:
                chart = {"type": "lines", "points": "papers_by_year" if measure == "paper_count" else "share_by_year",
                         "measure": measure, "format": _METRIC_FORMATS[measure], "label": METRIC_LABELS[measure]}
        return ToolResult(
            tool="trend",
            args=args,
            title=title,
            columns=columns,
            chart=chart,
            rows=rows,
            ids=[r["id"] for r in rows],
            paper_ids=list(dict.fromkeys(p for ids in papers_by_id.values() for p in ids)),
            subgraph_nodes=nodes,
            subgraph_edges=edges,
            source_kind="precomputed_analysis_v2",
            empty=not rows,
            note=note,
            result_kind="trend",
            metric=order,
            metric_label=METRIC_LABELS[order],
            total_count=total,
            caveats=caveats,
        )

    @staticmethod
    def _period_years(period: Any) -> list[int]:
        if period in (None, "", [], ()):
            return list(range(CORPUS_YEARS[0], CORPUS_YEARS[1] + 1))
        if isinstance(period, dict):
            low, high = period.get("year_min") or CORPUS_YEARS[0], period.get("year_max") or CORPUS_YEARS[1]
        elif isinstance(period, (list, tuple)) and len(period) == 2:
            low, high = period
        else:
            raise UnsupportedRequest("period is [first year, last year].")
        years = [y for y in range(CORPUS_YEARS[0], CORPUS_YEARS[1] + 1) if int(low) <= y <= int(high)]
        if not years:
            raise UnsupportedRequest(
                f"The period {low} to {high} is outside the corpus, which covers {CORPUS_YEARS[0]} to {CORPUS_YEARS[1]}."
            )
        return years

    def _format_trend_row(self, r: dict[str, str], years: list[int]) -> dict[str, Any]:
        papers = {y: int(r[f"papers_{y}"]) for y in years}
        shares = {y: float(r[f"share_{y}"]) for y in years}
        whole = (years[0], years[-1]) == CORPUS_YEARS
        first, last = years[0], years[-1]
        slope = cagr = share_change = count_change = None
        if len(years) > 1:
            share_change = round(shares[last] - shares[first], 6)
            count_change = papers[last] - papers[first]
            if whole:
                slope = float(r["slope_of_share"]) if r.get("slope_of_share") else None
                cagr = float(r["cagr_of_share_2021_2025"]) if r.get("cagr_of_share_2021_2025") else None
            else:
                mean_year = sum(years) / len(years)
                mean_share = sum(shares.values()) / len(years)
                slope = round(
                    sum((y - mean_year) * (shares[y] - mean_share) for y in years)
                    / sum((y - mean_year) ** 2 for y in years), 8)
                # Growth from a share of zero has no rate.
                cagr = round((shares[last] / shares[first]) ** (1 / (last - first)) - 1, 6) if shares[first] > 0 else None
        row = {
            "id": r["id"],
            "name": r["name"],
            "type": r["kind"],
            "class": r["class"] if whole else None,
            "total_papers": int(r["total_papers"]) if whole else sum(papers.values()),
            "first_share": shares[first],
            "last_share": shares[last],
            "share_change": share_change,
            "count_change": count_change,
            "slope_of_share": slope,
            "cagr_of_share": cagr,
            "papers_by_year": {str(y): n for y, n in papers.items()},
            "share_by_year": {str(y): v for y, v in shares.items()},
        }
        if whole:
            row.update(
                base_window_papers=int(r["base_window_papers"]),
                recent_window_papers=int(r["recent_window_papers"]),
                slope_p_value=float(r["slope_p_value"]) if r.get("slope_p_value") else None,
            )
        return row

    def call(self, tool_name: str, **kwargs) -> ToolResult:
        if tool_name not in self.TOOL_NAMES:
            raise ValueError(f"Unknown tool {tool_name!r}; allowed: {self.TOOL_NAMES}")
        return getattr(self, tool_name)(**kwargs)
