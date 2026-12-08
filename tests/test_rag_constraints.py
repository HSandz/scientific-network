import pytest

from scientific_network.rag.constraints import detect_conditions, unapplied_claims
from scientific_network.rag.countries import country_code


@pytest.mark.parametrize(("question", "field", "expected"), [
    ("Which papers list her as lead author?", "author_position", "first"),
    ("Trường nào có nhiều bài báo mà cô là tác giả đầu tiên?", "author_position", "first"),
    ("Count AAAI 2022 papers where the last author is from Carnegie Mellon University.", "author_position", "last"),
    ("How many IJCAI 2025 papers had exactly two authors?", "team_size", 2),
    ("For AAAI in 2023, give the count of solo-authored papers (one author).", "team_size", 1),
    ("Who cites this work?", "citing_direction", "incoming"),
    ("Identify the papers that cite AAAI 2023 publications from Stanford University.", "citing_direction", "incoming"),
    ("Bài báo nào được trích dẫn bởi nhóm đó?", "citing_direction", "incoming"),
    ("Which papers have authors from more than one country?", "multi_country", True),
    ("Tìm những bài báo có liên kết ở nhiều quốc gia.", "multi_country", True),
    ("How many IJCAI 2024 papers were co-authored by both academia and industry?", "co_sector", ("academia", "industry")),
    ("Compare AAAI and IJCAI on Representation learning papers: give counts and shares.", "venue_compare", True),
])
def test_explicit_code_conditions_detected(question, field, expected):
    cond = detect_conditions(question)
    assert getattr(cond, field) == expected
    assert cond.active
    assert not cond.unsupported


@pytest.mark.parametrize("question", [
    "Which papers have been most cited?",
    "Show the top coauthors and their publication counts.",
    "What are the common approaches in AI?",
    "Show cross-validation and team formation methods.",
    "Phương pháp nào được trích dẫn nhiều nhất?",
])
def test_ordinary_paper_questions_do_not_gain_a_constraint(question):
    conditions = detect_conditions(question)
    assert not (conditions.filters or conditions.grouping or conditions.unsupported)


def test_deterministic_affiliation_scope_uses_linked_name_boundaries():
    conditions = detect_conditions(
        "Compare Canadian universities with Beta Industrial Laboratory in Japan",
        ("Beta Industrial Laboratory",),
    )
    assert conditions.filters == {"country": ["CA", "JP"], "sector": ["academia"]}
    assert detect_conditions("Show work from VN and researchers at a company").filters == {
        "country": ["VN"], "sector": ["industry"],
    }
    assert detect_conditions("Bài báo theo năm ở Nhật Bản").grouping == "country_year"
    assert detect_conditions("How many organizations in Japan publish each year?").grouping is None
    assert detect_conditions("Which countries collaborate with Brazil?").grouping == "country_pair"
    assert country_code("French") == "FR"
    assert country_code("country:IN") == "IN"
    assert country_code("AI") is None


def test_co_sector_does_not_trigger_on_sector_comparison():
    cond = detect_conditions("How does industry compare with academia in number of papers over the years?")
    assert cond.co_sector == ()
    assert cond.sectors == ("industry", "academia")
    assert unapplied_claims("These papers have the most citations.") == []


def test_quantified_kind_and_country_population_are_distinct():
    assert detect_conditions("Rank the five countries with the most publications.").grouping == "country"
    assert detect_conditions("How many conference papers have an affiliation in Japan?").paper_total
    assert not detect_conditions("Which three organizations in Japan have the most papers?").paper_total
    assert not detect_conditions("How many papers per year came from Japan?").paper_total


def test_conditions_active_property():
    assert not detect_conditions("Who published the most papers on diffusion models at AAAI 2024?").active
    assert detect_conditions("Top universities on diffusion models").active
    assert detect_conditions("Papers from Japan in 2024").active
    assert detect_conditions("Who are the first authors on diffusion models?").active


def test_no_condition_multi_round_emits_no_scope_metadata_and_find_blocks_country():
    from types import SimpleNamespace
    from scientific_network.rag import agent
    from scientific_network.rag.affiliations import AffiliationIndex
    from scientific_network.rag.tools import InMemoryGraphBackend, RAGToolset

    backend = InMemoryGraphBackend(
        {
            "nodes": [
                {"id": "method:Q1", "label": "Method", "name": "diffusion models"},
                {"id": "organization:O1", "label": "Organization", "name": "Alpha (Japan)", "country_code": "JP", "sector": "academia"},
                {"id": "venue:aaai", "label": "Venue", "name": "AAAI"},
                {"id": "paper:aaai:2024:1", "label": "Paper", "name": "Diffusion Study", "title": "Diffusion Study", "properties": {"year": 2024, "venue": "AAAI"}},
            ],
            "edges": [
                {"source_id": "paper:aaai:2024:1", "target_id": "method:Q1", "relation": "USES_METHOD"},
                {"source_id": "paper:aaai:2024:1", "target_id": "venue:aaai", "relation": "PUBLISHED_IN"},
            ],
        },
        affiliations=AffiliationIndex({"organization:O1": {"paper:aaai:2024:1"}}),
    )
    toolset = RAGToolset(backend)
    assert toolset.find("Organization", "Japan").ids == ["country:JP"]

    calls = [
        {
            "language": "en", "question": "Who published the most papers on diffusion models at AAAI 2024?",
            "action": "call_tools", "then": "continue", "message": "", "answer_steps": [],
            "calls": [{"tool": "find", "args": {"text": "diffusion models", "entity_type": "Method"}}],
        },
        {
            "language": "en", "question": "Who published the most papers on diffusion models at AAAI 2024?",
            "action": "call_tools", "then": "answer", "message": "", "answer_steps": [2],
            "calls": [{"tool": "aggregate", "args": {"by": "organization", "entity_ids": ["$step1.ids[0]"], "filters": {"venue": ["AAAI"], "year_min": 2024, "year_max": 2024}}}],
        },
    ]
    seen_users: list[str] = []

    class ScriptedLLM:
        def __init__(self):
            self.idx = 0

        def complete(self, *, prompt_version, system, user, schema=None, schema_name="answer", max_tokens=None):
            seen_users.append(user)
            if schema_name == "decision":
                parsed = calls[self.idx]
                self.idx += 1
                return SimpleNamespace(content="{}", parsed=parsed, prompt_tokens=10, completion_tokens=10, cache_hit=False)
            return SimpleNamespace(
                content="Alpha (Japan) published 1 paper [step 2].", parsed=None,
                prompt_tokens=10, completion_tokens=10, cache_hit=False,
            )

    res = agent.run_ask(
        "Who published the most papers on diffusion models at AAAI 2024?",
        toolset=toolset, llm=ScriptedLLM(),
    )
    assert res["status"] == "ok"
    assert len(seen_users) == 3  # round 1, round 2 after find, writer
    assert "applied_scope" not in seen_users[2]
    assert all("scope_rewrites" not in step and "planned_call" not in step for step in res["steps"])


def test_r24_code_side_executors_on_fixture():
    from scientific_network.rag.affiliations import AffiliationIndex
    from scientific_network.rag.tools import InMemoryGraphBackend, RAGToolset

    # Fixture covers:
    # - Same-name researchers (r1, r2 both named "Wei Zhang") at different orgs (org:A academia US, org:B industry CN)
    # - Multiple affiliations for first author (r1 at org:A and org:C on p1 -> p1 counted once)
    # - Paper with no country (p3 at org:D with country_code=None)
    # - Self-citation within org:A (p4 -> p1) and self-loop excluded (p1 -> p1), plus external citation (p2 -> p1)
    # - Team sizes (p1: 2 authors, p2: 1 author, p3: 2 authors, p4: 3 authors)
    # - Co-sector (p1 has org:A academia + org:B industry; p2 has org:B industry only)
    # - Venue compare (AAAI vs IJCAI on topic:ml)
    affs = AffiliationIndex(
        {"organization:A": {"paper:aaai:2024:1", "paper:aaai:2024:4"},
         "organization:B": {"paper:aaai:2024:1", "paper:ijcai:2024:2"},
         "organization:C": {"paper:aaai:2024:1"},
         "organization:D": {"paper:ijcai:2024:3"}},
        {
            "organization:A": {"paper:aaai:2024:1": frozenset({"researcher:1"}), "paper:aaai:2024:4": frozenset({"researcher:3"})},
            "organization:B": {"paper:aaai:2024:1": frozenset({"researcher:2"}), "paper:ijcai:2024:2": frozenset({"researcher:2"})},
            "organization:C": {"paper:aaai:2024:1": frozenset({"researcher:1"})},
            "organization:D": {"paper:ijcai:2024:3": frozenset({"researcher:1", "researcher:3"})},
        },
    )
    backend = InMemoryGraphBackend(
        {
            "nodes": [
                {"id": "organization:A", "label": "Organization", "name": "Org A", "properties": {"country_code": "US", "sector": "academia"}},
                {"id": "organization:B", "label": "Organization", "name": "Org B", "properties": {"country_code": "CN", "sector": "industry"}},
                {"id": "organization:C", "label": "Organization", "name": "Org C", "properties": {"country_code": "US", "sector": "academia"}},
                {"id": "organization:D", "label": "Organization", "name": "Org D", "properties": {"country_code": None, "sector": "nonprofit"}},
                {"id": "researcher:1", "label": "Researcher", "name": "Wei Zhang"},
                {"id": "researcher:2", "label": "Researcher", "name": "Wei Zhang"},
                {"id": "researcher:3", "label": "Researcher", "name": "Alice Lee"},
                {"id": "venue:aaai", "label": "Venue", "name": "AAAI"},
                {"id": "venue:ijcai", "label": "Venue", "name": "IJCAI"},
                {"id": "topic:ml", "label": "Topic", "name": "Machine learning"},
                {"id": "paper:aaai:2024:1", "label": "Paper", "name": "P1", "title": "P1", "properties": {"year": 2024, "venue": "AAAI", "official_author_count": 2}},
                {"id": "paper:ijcai:2024:2", "label": "Paper", "name": "P2", "title": "P2", "properties": {"year": 2024, "venue": "IJCAI", "official_author_count": 1}},
                {"id": "paper:ijcai:2024:3", "label": "Paper", "name": "P3", "title": "P3", "properties": {"year": 2024, "venue": "IJCAI", "official_author_count": 2}},
                {"id": "paper:aaai:2024:4", "label": "Paper", "name": "P4", "title": "P4", "properties": {"year": 2024, "venue": "AAAI", "official_author_count": 3}},
            ],
            "edges": [
                {**edge, "edge_id": f"e{idx}"}
                for idx, edge in enumerate([
                    {"source_id": "researcher:1", "target_id": "paper:aaai:2024:1", "relation": "AUTHORED", "properties": {"byline_position": 1}},
                    {"source_id": "researcher:2", "target_id": "paper:aaai:2024:1", "relation": "AUTHORED", "properties": {"byline_position": 2}},
                    {"source_id": "researcher:2", "target_id": "paper:ijcai:2024:2", "relation": "AUTHORED", "properties": {"byline_position": 1}},
                    {"source_id": "researcher:1", "target_id": "paper:ijcai:2024:3", "relation": "AUTHORED", "properties": {"byline_position": 1}},
                    {"source_id": "researcher:3", "target_id": "paper:ijcai:2024:3", "relation": "AUTHORED", "properties": {"byline_position": 2}},
                    {"source_id": "researcher:3", "target_id": "paper:aaai:2024:4", "relation": "AUTHORED", "properties": {"byline_position": 1}},
                    {"source_id": "paper:aaai:2024:1", "target_id": "venue:aaai", "relation": "PUBLISHED_IN"},
                    {"source_id": "paper:ijcai:2024:2", "target_id": "venue:ijcai", "relation": "PUBLISHED_IN"},
                    {"source_id": "paper:ijcai:2024:3", "target_id": "venue:ijcai", "relation": "PUBLISHED_IN"},
                    {"source_id": "paper:aaai:2024:4", "target_id": "venue:aaai", "relation": "PUBLISHED_IN"},
                    {"source_id": "paper:aaai:2024:1", "target_id": "topic:ml", "relation": "HAS_TOPIC"},
                    {"source_id": "paper:ijcai:2024:2", "target_id": "topic:ml", "relation": "HAS_TOPIC"},
                    {"source_id": "paper:aaai:2024:4", "target_id": "paper:aaai:2024:1", "relation": "CITES"},
                    {"source_id": "paper:ijcai:2024:2", "target_id": "paper:aaai:2024:1", "relation": "CITES"},
                    {"source_id": "paper:aaai:2024:1", "target_id": "paper:aaai:2024:1", "relation": "CITES"},
                ])
            ],
        },
        affiliations=affs,
    )
    toolset = RAGToolset(backend)

    # 1. Author position: first author at org:A -> p1 and p4; at org:C -> p1 once
    res_first = toolset.papers(filters={"organization_id": ["organization:A"], "author_position": "first"})
    assert res_first.ids == ["paper:aaai:2024:1", "paper:aaai:2024:4"]
    assert toolset.papers(filters={"organization_id": ["organization:C"], "author_position": "first"}).ids == ["paper:aaai:2024:1"]
    # Last author at org:B -> p1 (r2 is pos 2) and p2 (r2 is pos 1 = max)
    res_last = toolset.papers(filters={"organization_id": ["organization:B"], "author_position": "last"})
    assert res_last.ids == ["paper:aaai:2024:1", "paper:ijcai:2024:2"]
    # Same-name disambiguation: org:B has r2, NOT r1, so first author at org:B is p2 only (not p1 where r1 is first)
    assert toolset.papers(filters={"organization_id": ["organization:B"], "author_position": "first"}).ids == ["paper:ijcai:2024:2"]

    # 2. Team size
    assert toolset.papers(filters={"team_size": 1}).ids == ["paper:ijcai:2024:2"]
    assert toolset.papers(filters={"team_size": 2}).ids == ["paper:aaai:2024:1", "paper:ijcai:2024:3"]

    # 3. Citing direction (includes self-citation p4->p1 within org:A, excludes p1->p1 self-loop, emits caveat)
    res_cite = toolset.papers(filters={"organization_id": ["organization:A"], "venue": "AAAI", "year": 2024, "citing_direction": "incoming"})
    assert res_cite.ids == ["paper:aaai:2024:4", "paper:ijcai:2024:2"]
    assert any("self-citations" in c.lower() for c in res_cite.caveats)

    # 4. Multi-country (p1 has US+CN; p3 has no country; coverage caveat emitted)
    res_mc = toolset.papers(filters={"multi_country": True})
    assert res_mc.ids == ["paper:aaai:2024:1"]
    assert any("lower bounds" in c.lower() for c in res_mc.caveats)

    # 5. Co-sector (academia + industry -> p1 only)
    assert toolset.papers(filters={"co_sector": ["academia", "industry"]}).ids == ["paper:aaai:2024:1"]

    # 6. Venue compare (AAAI: 1/2 = 0.5, IJCAI: 1/2 = 0.5)
    res_vc = toolset.aggregate(entity_ids=["topic:ml"], by="venue", filters={"venue": ["venue:aaai", "venue:ijcai"], "venue_compare": True})
    assert res_vc.result_kind == "venue_compare"
    assert [(r["id"], r["paper_count"], r["total_papers"], r["share"]) for r in res_vc.rows] == [
        ("venue:aaai", 1, 2, 0.5),
        ("venue:ijcai", 1, 2, 0.5),
    ]


@pytest.mark.parametrize("action", ["decline", "clarify"])
def test_condition_fallback_recovers_on_decline_or_clarify(action):
    from types import SimpleNamespace
    from scientific_network.rag import agent
    from scientific_network.rag.affiliations import AffiliationIndex
    from scientific_network.rag.tools import InMemoryGraphBackend, RAGToolset

    affs = AffiliationIndex(
        {"organization:A": {"paper:aaai:2024:1"}, "organization:B": {"paper:aaai:2024:1"}},
    )
    backend = InMemoryGraphBackend(
        {
            "nodes": [
                {"id": "organization:A", "label": "Organization", "name": "Org A", "properties": {"sector": "academia"}},
                {"id": "organization:B", "label": "Organization", "name": "Org B", "properties": {"sector": "industry"}},
                {"id": "venue:aaai", "label": "Venue", "name": "AAAI"},
                {"id": "paper:aaai:2024:1", "label": "Paper", "name": "P1", "title": "P1", "properties": {"year": 2024, "venue": "AAAI"}},
            ],
            "edges": [
                {"edge_id": "e1", "source_id": "paper:aaai:2024:1", "target_id": "venue:aaai", "relation": "PUBLISHED_IN"},
            ],
        },
        affiliations=affs,
    )
    toolset = RAGToolset(backend)

    class FallbackLLM:
        def complete(self, *, prompt_version, system, user, schema=None, schema_name="answer", max_tokens=None):
            parsed = {
                "language": "en",
                "question": "Count the AAAI 2024 papers with affiliations in both academia and industry.",
                "action": action,
                "then": "stop",
                "message": "Not sure.",
                "answer_steps": [],
                "calls": [],
            }
            return SimpleNamespace(content="{}", parsed=parsed, prompt_tokens=10, completion_tokens=10, cache_hit=False)

    res = agent.run_ask(
        "Count the AAAI 2024 papers with affiliations in both academia and industry.",
        toolset=toolset, llm=FallbackLLM(),
    )
    assert res["outcome"] == "answered"
    assert res["steps"][0]["tool"] == "papers"
    assert res["steps"][0]["population_papers"] == 1
    assert res["answer"].startswith("1 matching paper")
