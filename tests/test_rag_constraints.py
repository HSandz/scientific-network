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


def test_r28_organization_all_and_researcher_all_mean_papers_written_together():
    toolset = _fixture_toolset()
    # A and B share only P1; A alone has P4, B alone has P2 and P5.
    assert toolset.papers(filters={"organization_all": ["organization:A", "organization:B"]}).ids == ["paper:aaai:2024:1"]
    assert sorted(toolset.papers(filters={"organization_id": ["organization:A", "organization:B"]}).ids) == [
        "paper:aaai:2024:1", "paper:aaai:2024:4", "paper:ijcai:2023:2", "paper:ijcai:2024:5"]
    # Wei Zhang (1) and Alice Lee (3) co-wrote P3 only; the two same-named Wei Zhangs stay separate people.
    assert toolset.papers(filters={"researcher_all": ["researcher:1", "researcher:3"]}).ids == ["paper:ijcai:2023:3"]
    assert toolset.papers(filters={"researcher_all": ["researcher:1", "researcher:2"]}).ids == ["paper:aaai:2024:1"]
    with pytest.raises(Exception, match="declared entity kind"):
        toolset.papers(filters={"organization_all": ["organization:A", "researcher:1"]})


def test_r28_writer_view_hides_table_sizes_and_displayed_coverage_notes():
    from scientific_network.rag.answer import compact_trace, displayed_caveats, writer_trace, writer_view

    country = "1 of 5 papers have a recorded affiliation with a known country (1 of 4 organizations). Country counts are lower bounds."
    coverage = "4 of 5 papers have a recorded affiliation, so organization counts are lower bounds."
    attribution = "A paper counts for an organization only when an author listed it on that paper."
    rows = [{"id": f"paper:aaai:2024:{i}", "name": f"P{i}", "type": "Paper", "year": 2024, "cite": f"paper:aaai:2024:{i}"}
            for i in range(1, 21)]
    step = {"step": 1, "tool": "papers", "args": {"filters": {"country": ["VN"]}}, "status": "ok",
            "result_kind": "paper_list", "title": "Papers: affiliations in Vietnam", "rows": rows,
            "row_count": 26, "total_count": 26, "population_papers": 26,
            "columns": [{"key": "name", "label": "Paper"}, {"key": "year", "label": "Year"}],
            "caveats": [attribution, coverage, country]}
    view = writer_view(compact_trace(writer_trace([step], {1})), {1})["steps"][0]
    assert view["population_papers"] == 26
    assert not {"rows_shown", "rows_total", "rows_in_prompt"} & set(view)
    assert view["caveats"] == [attribution]
    assert view["order"] == "most cited inside the collection first"
    # The app shows the country note once; it already states the affiliation coverage.
    assert displayed_caveats([step]) == [country]


def test_r28_rejected_calls_do_not_use_up_the_call_budget():
    toolset = _fixture_toolset()

    class LLM:
        def __init__(self):
            self.n = 0

        def complete(self, *, prompt_version, system, user, schema=None, schema_name="answer", max_tokens=None):
            self.n += 1
            if schema_name != "decision":
                return SimpleNamespace(content="P1 is the paper [step 9].", parsed=None,
                                       prompt_tokens=1, completion_tokens=1, cache_hit=False)
            if self.n == 1:
                # Four calls with an unknown argument: all rejected before reaching a tool.
                calls = [{"tool": "papers", "args": {"nope": i}} for i in range(4)]
                return SimpleNamespace(content="{}", parsed={
                    "language": "en", "question": "q", "action": "call_tools", "then": "continue",
                    "message": "", "answer_steps": [], "calls": calls}, prompt_tokens=1, completion_tokens=1, cache_hit=False)
            assert "You have 8 more calls" in user
            return SimpleNamespace(content="{}", parsed={
                "language": "en", "question": "q", "action": "call_tools", "then": "answer", "message": "",
                "answer_steps": [1], "calls": [{"tool": "papers", "args": {"filters": {"organization_all": ["organization:A", "organization:B"]}}}]},
                prompt_tokens=1, completion_tokens=1, cache_hit=False)

    res = agent.run_ask("Which papers did Tsinghua University and Org B write together?", toolset=toolset, llm=LLM())
    assert res["agent"]["tool_calls"] == 1
    assert res["steps"][-1]["population_papers"] == 1


def test_r29_series_population_is_the_entities_own_papers():
    toolset = _fixture_toolset()
    res = toolset.series(["organization:A"], "paper_count", None, {"year_min": 2024, "year_max": 2024})
    # Org A has P1 and P4 in 2024; the five-paper collection is only each row's share denominator.
    assert res.population_papers == 2
    assert [(r["year"], r["paper_count"]) for r in res.rows] == [(2024, 2)]


def test_r29_an_entity_listed_twice_is_returned_for_correction():
    toolset = _fixture_toolset()
    seen = []

    class LLM:
        def __init__(self):
            self.n = 0

        def complete(self, *, prompt_version, system, user, schema=None, schema_name="answer", max_tokens=None):
            self.n += 1
            if schema_name != "decision":
                return SimpleNamespace(content="Org B has 3 papers [step 1].", parsed=None,
                                       prompt_tokens=1, completion_tokens=1, cache_hit=False)
            seen.append(user)
            ids = ["organization:B", "organization:B"] if self.n == 1 else ["organization:A", "organization:B"]
            return SimpleNamespace(content="{}", parsed={
                "language": "en", "question": "q", "action": "call_tools", "then": "answer", "message": "",
                "answer_steps": [1], "calls": [{"tool": "series", "args": {"entity_ids": ids, "measure": "paper_count"}}]},
                prompt_tokens=1, completion_tokens=1, cache_hit=False)

    res = agent.run_ask("Compare Tsinghua University and Org B per year", toolset=toolset, llm=LLM())
    assert any("twice" in user for user in seen[1:])
    assert res["agent"]["tool_calls"] == 1
    assert {row["id"] for row in res["steps"][-1]["rows"]} == {"organization:A", "organization:B"}


def test_r29_unscoped_citation_filter_and_one_record_per_party():
    toolset = _fixture_toolset()
    with pytest.raises(Exception, match="cited papers"):
        toolset.papers(filters={"citing_direction": "incoming"})
    assert set(toolset.find("Organization", "Org").ids) >= {"organization:B", "organization:C"}
    seen = []

    class LLM:
        def __init__(self):
            self.n = 0

        def complete(self, *, prompt_version, system, user, schema=None, schema_name="answer", max_tokens=None):
            if schema_name != "decision":
                return SimpleNamespace(content="Tsinghua University and Org B wrote P1 [step 4].", parsed=None,
                                       prompt_tokens=1, completion_tokens=1, cache_hit=False)
            self.n += 1
            seen.append(user)
            if self.n == 1:
                calls = [{"tool": "find", "args": {"text": "Tsinghua University", "entity_type": "Organization"}},
                         {"tool": "find", "args": {"text": "Org", "entity_type": "Organization"}}]
                then = "continue"
            else:
                party = ["organization:B", "organization:C"] if self.n == 2 else ["organization:B"]
                calls = [{"tool": "papers", "args": {"filters": {"organization_all": ["organization:A", *party]}}}]
                then = "answer"
            return SimpleNamespace(content="{}", parsed={
                "language": "en", "question": "q", "action": "call_tools", "then": then, "message": "",
                "answer_steps": [3], "calls": calls}, prompt_tokens=1, completion_tokens=1, cache_hit=False)

    res = agent.run_ask("Which papers did Tsinghua University and Org write together?", toolset=toolset, llm=LLM())
    assert any("one party" in user for user in seen[2:])
    assert res["steps"][-1]["population_papers"] == 1
