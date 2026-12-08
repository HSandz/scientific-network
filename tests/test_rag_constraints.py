from types import SimpleNamespace
import pytest

from scientific_network.rag import agent
from scientific_network.rag.affiliations import AffiliationIndex
from scientific_network.rag.countries import country_code
from scientific_network.rag.self_check import render_executed_plan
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
    assert toolset.papers(filters={"organization_id": ["organization:A"], "citing_direction": "cited_by"}).ids == ["paper:aaai:2024:4", "paper:ijcai:2023:2"]
    assert toolset.papers(filters={"multi_country": True}).ids == ["paper:aaai:2024:1"]
    assert toolset.papers(filters={"co_sector": ["academia", "industry"]}).ids == ["paper:aaai:2024:1"]
    res_vc = toolset.aggregate(entity_ids=["topic:ml"], by="venue", filters={"venue": ["AAAI", "IJCAI"], "venue_compare": True})
    assert [(r["id"], r["paper_count"], r["total_papers"], r["share"]) for r in res_vc.rows] == [
        ("venue:aaai", 1, 2, 0.5),
        ("venue:ijcai", 1, 3, 0.3333),
    ]


def test_render_executed_plan_surfaces_open_bounds_and_whole_collection():
    rendered = render_executed_plan([
        {
            "step": 2, "tool": "papers", "status": "ok", "result_kind": "paper_list",
            "population_papers": 2, "row_count": 2,
            "args": {"filters": {"venue": ["venue:ijcai"], "year_min": 2023, "country": ["JP"]}},
            "rows": [{"id": "paper:ijcai:2023:2", "name": "P2"}],
        },
        {
            "step": 3, "tool": "papers", "status": "ok", "result_kind": "paper_list",
            "population_papers": 5, "row_count": 5,
            "args": {"filters": {"author_position": "first"}},
            "rows": [],
        },
    ], {})
    assert "OPEN upper bound" in rendered
    assert "Japan (JP)" in rendered
    assert "NO organization/researcher/country/sector filter" in rendered


def test_self_check_replans_r25_japan_open_year_bound():
    toolset = _fixture_toolset()
    decisions = [
        {
            "language": "en", "question": "How many IJCAI 2023 papers have authors from Japan?",
            "action": "call_tools", "then": "answer", "message": "", "answer_steps": [1],
            "calls": [{"tool": "papers", "args": {"filters": {"venue": ["IJCAI"], "year_min": 2023, "country": ["JP"]}}}],
        },
        {
            "language": "en", "question": "How many IJCAI 2023 papers have authors from Japan?",
            "action": "call_tools", "then": "answer", "message": "", "answer_steps": [2],
            "calls": [{"tool": "papers", "args": {"filters": {"venue": ["IJCAI"], "year_min": 2023, "year_max": 2023, "country": ["JP"]}}}],
        },
    ]
    checks = []

    class FakeLLM:
        d_idx = 0

        def complete(self, *, prompt_version, system, user, schema=None, schema_name="answer", max_tokens=None):
            if schema_name == "decision":
                p = decisions[self.d_idx]; self.d_idx += 1
                return SimpleNamespace(content="{}", parsed=p, prompt_tokens=10, completion_tokens=10, cache_hit=False)
            if schema_name == "self_check":
                checks.append(user)
                if "OPEN upper bound" in user:
                    return SimpleNamespace(content="{}", parsed={"answers_question": False, "problem": "year_max=2023 missing"}, prompt_tokens=10, completion_tokens=10, cache_hit=False)
                return SimpleNamespace(content="{}", parsed={"answers_question": True, "problem": ""}, prompt_tokens=10, completion_tokens=10, cache_hit=False)
            return SimpleNamespace(content="1 matching paper [step 2].", parsed=None, prompt_tokens=10, completion_tokens=10, cache_hit=False)

    res = agent.run_ask("How many IJCAI 2023 papers have authors from Japan?", toolset=toolset, llm=FakeLLM())
    assert res["outcome"] == "answered"
    assert len(checks) == 2
    assert res["self_check"]["replanned"] is True
    assert res["self_check"]["fixed"] is True
    assert res["self_check"]["final_ok"] is True
    assert res["answer_steps"] == [2]
    assert res["steps"][1]["population_papers"] == 1


def test_self_check_replans_r25_tsinghua_dropped_org_and_declines_if_still_wrong():
    toolset = _fixture_toolset()
    decisions = [
        {
            "language": "en", "question": "How many papers did Tsinghua University publish with a Tsinghua first author?",
            "action": "call_tools", "then": "answer", "message": "", "answer_steps": [1],
            "calls": [{"tool": "papers", "args": {"filters": {"author_position": "first"}}}],
        },
        {
            "language": "en", "question": "How many papers did Tsinghua University publish with a Tsinghua first author?",
            "action": "call_tools", "then": "answer", "message": "", "answer_steps": [2],
            "calls": [{"tool": "papers", "args": {"filters": {"organization_id": ["organization:A"], "author_position": "first"}}}],
        },
    ]

    class FixLLM:
        d_idx = 0

        def complete(self, *, prompt_version, system, user, schema=None, schema_name="answer", max_tokens=None):
            if schema_name == "decision":
                p = decisions[self.d_idx]; self.d_idx += 1
                return SimpleNamespace(content="{}", parsed=p, prompt_tokens=10, completion_tokens=10, cache_hit=False)
            if schema_name == "self_check":
                ok = "Tsinghua University (organization:A)" in user
                return SimpleNamespace(content="{}", parsed={"answers_question": ok, "problem": "" if ok else "missing organization:A"}, prompt_tokens=10, completion_tokens=10, cache_hit=False)
            return SimpleNamespace(content="2 matching papers [step 2].", parsed=None, prompt_tokens=10, completion_tokens=10, cache_hit=False)

    res = agent.run_ask("How many papers did Tsinghua University publish with a Tsinghua first author?", toolset=toolset, llm=FixLLM())
    assert res["outcome"] == "answered"
    assert res["self_check"]["fixed"] is True
    assert res["steps"][1]["population_papers"] == 2

    class StillWrongLLM:
        def complete(self, *, prompt_version, system, user, schema=None, schema_name="answer", max_tokens=None):
            if schema_name == "decision":
                return SimpleNamespace(content="{}", parsed=decisions[0], prompt_tokens=10, completion_tokens=10, cache_hit=False)
            if schema_name == "self_check":
                return SimpleNamespace(content="{}", parsed={"answers_question": False, "problem": "missing organization:A"}, prompt_tokens=10, completion_tokens=10, cache_hit=False)
            return SimpleNamespace(content="5 matching papers [step 1].", parsed=None, prompt_tokens=10, completion_tokens=10, cache_hit=False)

    declined = agent.run_ask("How many papers did Tsinghua University publish with a Tsinghua first author?", toolset=toolset, llm=StillWrongLLM())
    assert declined["outcome"] == "unsupported"
    assert declined["stopped_reason"] == "self_check_failed"
    assert declined["answer_steps"] == []
    assert "missing organization:A" in declined["answer"]


def test_self_check_skips_chat_replies():
    toolset = _fixture_toolset()
    seen_schemas = []

    class ChatLLM:
        def complete(self, *, prompt_version, system, user, schema=None, schema_name="answer", max_tokens=None):
            seen_schemas.append(schema_name)
            return SimpleNamespace(content="{}", parsed={
                "language": "en", "question": "hello", "action": "decline", "then": "stop",
                "message": "Hello! Ask me about AAAI or IJCAI papers.", "answer_steps": [], "calls": [],
            }, prompt_tokens=10, completion_tokens=10, cache_hit=False)

    res = agent.run_ask("hello", toolset=toolset, llm=ChatLLM())
    assert res["mode"] == "chat"
    assert "self_check" not in seen_schemas
