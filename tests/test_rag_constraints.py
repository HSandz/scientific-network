from types import SimpleNamespace
import pytest

from scientific_network.rag import agent
from scientific_network.rag.affiliations import AffiliationIndex
from scientific_network.rag.countries import country_code
from scientific_network.rag.tools import InMemoryGraphBackend, RAGToolset


def _fixture_toolset() -> RAGToolset:
    affs = AffiliationIndex(
        {"organization:A": {"paper:aaai:2024:1", "paper:aaai:2024:4"},
         "organization:B": {"paper:aaai:2024:1", "paper:ijcai:2023:2", "paper:ijcai:2024:5"},
         "organization:C": {"paper:aaai:2024:1"},
         "organization:D": {"paper:ijcai:2023:3"}},
        {
            "organization:A": {"paper:aaai:2024:1": frozenset({"researcher:1"}), "paper:aaai:2024:4": frozenset({"researcher:3"})},
            "organization:B": {"paper:aaai:2024:1": frozenset({"researcher:2"}), "paper:ijcai:2023:2": frozenset({"researcher:2"}), "paper:ijcai:2024:5": frozenset({"researcher:2"})},
            "organization:C": {"paper:aaai:2024:1": frozenset({"researcher:1"})},
            "organization:D": {"paper:ijcai:2023:3": frozenset({"researcher:1", "researcher:3"})},
        },
    )
    backend = InMemoryGraphBackend(
        {
            "nodes": [
                {"id": "organization:A", "label": "Organization", "name": "Tsinghua University", "properties": {"country_code": "CN", "sector": "academia"}},
                {"id": "organization:B", "label": "Organization", "name": "Org B", "properties": {"country_code": "JP", "sector": "industry"}},
                {"id": "organization:C", "label": "Organization", "name": "Org C", "properties": {"country_code": "US", "sector": "academia"}},
                {"id": "organization:D", "label": "Organization", "name": "Org D", "properties": {"country_code": None, "sector": "nonprofit"}},
                {"id": "researcher:1", "label": "Researcher", "name": "Wei Zhang"},
                {"id": "researcher:2", "label": "Researcher", "name": "Wei Zhang"},
                {"id": "researcher:3", "label": "Researcher", "name": "Alice Lee"},
                {"id": "venue:aaai", "label": "Venue", "name": "AAAI"},
                {"id": "venue:ijcai", "label": "Venue", "name": "IJCAI"},
                {"id": "topic:ml", "label": "Topic", "name": "Machine learning"},
                {"id": "paper:aaai:2024:1", "label": "Paper", "name": "P1", "title": "P1", "properties": {"year": 2024, "venue": "AAAI", "official_author_count": 2}},
                {"id": "paper:ijcai:2023:2", "label": "Paper", "name": "P2", "title": "P2", "properties": {"year": 2023, "venue": "IJCAI", "official_author_count": 1}},
                {"id": "paper:ijcai:2023:3", "label": "Paper", "name": "P3", "title": "P3", "properties": {"year": 2023, "venue": "IJCAI", "official_author_count": 2}},
                {"id": "paper:aaai:2024:4", "label": "Paper", "name": "P4", "title": "P4", "properties": {"year": 2024, "venue": "AAAI", "official_author_count": 3}},
                {"id": "paper:ijcai:2024:5", "label": "Paper", "name": "P5", "title": "P5", "properties": {"year": 2024, "venue": "IJCAI", "official_author_count": 5}},
            ],
            "edges": [
                {**edge, "edge_id": f"e{idx}"}
                for idx, edge in enumerate([
                    {"source_id": "researcher:1", "target_id": "paper:aaai:2024:1", "relation": "AUTHORED", "properties": {"byline_position": 1}},
                    {"source_id": "researcher:2", "target_id": "paper:aaai:2024:1", "relation": "AUTHORED", "properties": {"byline_position": 2}},
                    {"source_id": "researcher:2", "target_id": "paper:ijcai:2023:2", "relation": "AUTHORED", "properties": {"byline_position": 1}},
                    {"source_id": "researcher:1", "target_id": "paper:ijcai:2023:3", "relation": "AUTHORED", "properties": {"byline_position": 1}},
                    {"source_id": "researcher:3", "target_id": "paper:ijcai:2023:3", "relation": "AUTHORED", "properties": {"byline_position": 2}},
                    {"source_id": "researcher:3", "target_id": "paper:aaai:2024:4", "relation": "AUTHORED", "properties": {"byline_position": 1}},
                    {"source_id": "researcher:2", "target_id": "paper:ijcai:2024:5", "relation": "AUTHORED", "properties": {"byline_position": 1}},
                    {"source_id": "paper:aaai:2024:1", "target_id": "venue:aaai", "relation": "PUBLISHED_IN"},
                    {"source_id": "paper:ijcai:2023:2", "target_id": "venue:ijcai", "relation": "PUBLISHED_IN"},
                    {"source_id": "paper:ijcai:2023:3", "target_id": "venue:ijcai", "relation": "PUBLISHED_IN"},
                    {"source_id": "paper:aaai:2024:4", "target_id": "venue:aaai", "relation": "PUBLISHED_IN"},
                    {"source_id": "paper:ijcai:2024:5", "target_id": "venue:ijcai", "relation": "PUBLISHED_IN"},
                    {"source_id": "paper:aaai:2024:1", "target_id": "topic:ml", "relation": "HAS_TOPIC"},
                    {"source_id": "paper:ijcai:2023:2", "target_id": "topic:ml", "relation": "HAS_TOPIC"},
                    {"source_id": "paper:aaai:2024:4", "target_id": "paper:aaai:2024:1", "relation": "CITES"},
                    {"source_id": "paper:ijcai:2023:2", "target_id": "paper:aaai:2024:1", "relation": "CITES"},
                    {"source_id": "paper:aaai:2024:1", "target_id": "paper:aaai:2024:1", "relation": "CITES"},
                ])
            ],
        },
        affiliations=affs,
    )
    return RAGToolset(backend)


def test_r27_planner_filter_options():
    toolset = _fixture_toolset()
    assert country_code("French") == "FR"
    assert country_code("AI") is None
    assert toolset.papers(filters={"country": ["Japan"], "venue": ["IJCAI"], "year_min": 2023, "year_max": 2023}).ids == ["paper:ijcai:2023:2"]
    assert toolset.papers(filters={"team_size_min": 3}).ids == ["paper:aaai:2024:4", "paper:ijcai:2024:5"]
    assert toolset.papers(filters={"team_size_max": 1}).ids == ["paper:ijcai:2023:2"]
    assert toolset.papers(filters={"researcher_id": ["researcher:3"], "author_position": "first"}).ids == ["paper:aaai:2024:4"]
    assert toolset.papers(filters={"organization_id": ["organization:A"], "citing_direction": "incoming"}).ids == ["paper:aaai:2024:4", "paper:ijcai:2023:2"]
    with pytest.raises(Exception, match="incoming"):
        toolset.papers(filters={"organization_id": ["organization:A"], "citing_direction": "cited_by"})
    assert toolset.papers(filters={"multi_country": True}).ids == ["paper:aaai:2024:1"]
    assert toolset.papers(filters={"co_sector": ["academia", "industry"]}).ids == ["paper:aaai:2024:1"]
    res_vc = toolset.aggregate(entity_ids=["topic:ml"], by="venue", filters={"venue": ["AAAI", "IJCAI"], "venue_compare": True})
    assert [(r["id"], r["paper_count"], r["total_papers"], r["share"]) for r in res_vc.rows] == [
        ("venue:aaai", 1, 2, 0.5),
        ("venue:ijcai", 1, 3, 0.3333),
    ]
