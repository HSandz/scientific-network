import pytest

from scientific_network.rag.constraints import detect_conditions, unapplied_claims
from scientific_network.rag.countries import country_code


@pytest.mark.parametrize(("question", "condition"), [
    ("Which papers list her as lead author?", "author_position"),
    ("Trường nào có nhiều bài báo mà cô là tác giả đầu tiên?", "author_position"),
    ("Find the papers with the most authors.", "team_size"),
    ("Bài báo nào có số lượng tác giả lớn nhất?", "team_size"),
    ("Who cites this work?", "citing_direction"),
    ("Show papers cited by those studies.", "citing_direction"),
    ("Bài báo nào được trích dẫn bởi nhóm đó?", "citing_direction"),
    ("List international publications.", "multi_country"),
    ("Which papers have authors from more than one country?", "multi_country"),
    ("Tìm những bài báo có liên kết ở nhiều quốc gia.", "multi_country"),
])
def test_explicit_unsupported_conditions(question, condition):
    assert detect_conditions(question).unsupported == (condition,)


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


def test_unapplied_condition_claim_is_rejected():
    assert unapplied_claims("We counted only papers with a first author from France.")
    assert not unapplied_claims("We can't count papers with a first author from France.")
    assert not unapplied_claims("These papers have the most citations.")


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
