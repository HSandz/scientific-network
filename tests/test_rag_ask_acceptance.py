"""Product acceptance suite for Ask (D046): what a person asks, checked against an independent count.

This is separate from the frozen research QA benchmark and scores nothing there. The corpus is
invented. Reference values are computed here from the raw affiliation observations, never from the
code under test. The model is scripted, so a failure is a failure of the pipeline around it.
"""

import json
import re
from pathlib import Path

import pytest

from scientific_network.rag import conversation
from scientific_network.rag.affiliations import AffiliationIndex
from scientific_network.rag.answer import check_internal_ids, check_row_correspondence, run_ask, stream_ask
from scientific_network.rag.llm import LLMError, LLMResult
from scientific_network.rag.planner import read_constraints
from scientific_network.rag.tools import InMemoryGraphBackend, RAGToolset, UnsupportedRequest

ORG = {k: f"organization:I{i}" for i, k in enumerate(("alpha", "beta", "gamma", "delta"), 1)}
ORG_NAMES = {"alpha": "Alpha University", "beta": "Beta Institute", "gamma": "Gamma Laboratory", "delta": "Delta College"}
GNN, RL = "method:Q1", "method:Q2"

# paper number: (venue, year, methods, [(researcher number, organization listed on this paper)])
PAPERS: dict[int, tuple[str, int, tuple[str, ...], list[tuple[int, str]]]] = {
    1: ("aaai", 2021, (GNN,), [(1, "alpha")]),
    2: ("aaai", 2022, (), [(1, "alpha"), (2, "alpha")]),            # two authors, one paper for Alpha
    3: ("aaai", 2023, (RL,), [(2, "alpha"), (3, "beta")]),          # one paper for each of two organizations
    4: ("aaai", 2023, (GNN,), [(1, "alpha")]),
    5: ("ijcai", 2024, (GNN,), [(1, "alpha"), (3, "beta")]),
    6: ("aaai", 2024, (GNN,), [(3, "beta")]),
    7: ("ijcai", 2024, (GNN,), [(4, "beta")]),
    8: ("aaai", 2025, (RL,), [(1, "gamma")]),                       # researcher 1 moved: not an Alpha paper
    9: ("ijcai", 2025, (RL,), [(5, "gamma")]),
    10: ("ijcai", 2025, (), [(1, "gamma"), (2, "alpha")]),
    11: ("aaai", 2021, (), [(5, "delta")]),
}
RESEARCHERS = {1: "Ada Marsh", 2: "Boris Lind", 3: "Chen Vale", 4: "Dara Moss", 5: "Eli Stone", 6: "Wen Park", 7: "Wen Park"}


def pid(number: int) -> str:
    venue, year = PAPERS[number][:2]
    return f"paper:{venue}:{year}:{number}"


def reference_papers(org: str, *, years: range | None = None, venue: str | None = None, method: str | None = None) -> set[str]:
    """Distinct papers on which some author listed the organization, counted from the raw table."""
    return {
        pid(n) for n, (v, y, methods, authorships) in PAPERS.items()
        if any(o == org for _, o in authorships)
        and (years is None or y in years) and (venue is None or v == venue) and (method is None or method in methods)
    }


def reference_ranking(**kw) -> list[tuple[str, int]]:
    counts = [(ORG_NAMES[o], len(reference_papers(o, **kw))) for o in ORG]
    return sorted([c for c in counts if c[1]], key=lambda c: -c[1])


def graph() -> dict:
    node = lambda i, label, name, **props: {"id": i, "label": label, "name": name, "properties": props}  # noqa: E731
    nodes = [node(ORG[k], "Organization", ORG_NAMES[k]) for k in ORG]
    nodes += [node(f"researcher:openalex:A{r}", "Researcher", name) for r, name in RESEARCHERS.items()]
    nodes += [node(GNN, "Method", "graph neural networks", paper_count=5), node(RL, "Method", "reinforcement learning", paper_count=3)]
    nodes += [node("venue:aaai", "Venue", "AAAI"), node("venue:ijcai", "Venue", "IJCAI")]
    edges: list[dict] = []

    def edge(relation, source, target, **props):
        edges.append({"edge_id": f"e{len(edges)}", "relation": relation, "source_id": source, "target_id": target,
                      "evidence_ids": [f"ev{len(edges)}"], "properties": props})

    observations, affiliated, pairs = [], set(), {}
    for n, (venue, year, methods, authorships) in PAPERS.items():
        nodes.append(node(pid(n), "Paper", f"Study number {n}", year=year))
        edge("PUBLISHED_IN", pid(n), f"venue:{venue}")
        for method in methods:
            edge("USES_METHOD", pid(n), method)
        for r, org in authorships:
            edge("AUTHORED", f"researcher:openalex:A{r}", pid(n))
            observations.append({"organization_id": ORG[org], "paper_id": pid(n), "researcher_id": f"researcher:openalex:A{r}"})
            affiliated.add((r, org))
        listed = sorted({o for _, o in authorships})
        if len({r for r, _ in authorships}) >= 2:
            for i, a in enumerate(listed):
                for b in listed[i + 1:]:
                    pairs.setdefault((a, b), set()).add(pid(n))
    for r, org in sorted(affiliated):
        edge("AFFILIATED_WITH", f"researcher:openalex:A{r}", ORG[org])
    for (a, b), papers in sorted(pairs.items()):
        edge("COLLABORATED_WITH", ORG[a], ORG[b], support_count=len(papers))
    # Two people with one name, so that the name alone cannot choose.
    edge("AUTHORED", "researcher:openalex:A6", pid(11))
    edge("AUTHORED", "researcher:openalex:A7", pid(9))
    return {"nodes": nodes, "edges": edges, "affiliation_observations": observations}


class Scripted:
    """Answers each model call with the next reply. A call past the script is the model being down."""

    class config:  # noqa: N801
        model = "scripted"

    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    def complete(self, *, prompt_version, system, user, schema=None, schema_name="answer", max_tokens=None):
        self.calls.append({"prompt_version": prompt_version, "user": user})
        if not self.replies:
            raise LLMError("request failed: scripted model has no more replies")
        value = self.replies.pop(0)
        if isinstance(value, Exception):
            raise value
        parsed = value if isinstance(value, dict) else None
        return LLMResult(json.dumps(value) if parsed else str(value), parsed, 10, 10, "stop", False, 1, "in", "out")


def parse(*entities: tuple[str, str]) -> dict:
    return {"entities": [{"text": t, "entity_type": k} for t, k in entities], "intent": "lookup"}


def plan(*steps: tuple[str, dict]) -> dict:
    return {"steps": [{"tool": t, "args": a} for t, a in steps]}


@pytest.fixture()
def toolset(tmp_path: Path) -> RAGToolset:
    return RAGToolset(InMemoryGraphBackend(graph()), analysis_dir=tmp_path, rag_dir=tmp_path)


def ask(toolset, question, parsed, planned, **kw):
    llm = Scripted(parsed, *planned if isinstance(planned, list) else [planned])
    result = run_ask(question, toolset=toolset, llm=llm, **kw)
    result["_calls"] = llm.calls
    check_integrity(result, toolset)
    return result


def check_integrity(result: dict, toolset: RAGToolset) -> None:
    """What every answer must satisfy, whatever was asked."""
    backend = toolset.backend
    nodes = {n["id"] for n in result.get("subgraph_nodes") or []}
    assert nodes <= set(backend.nodes), "the graph names an entity that does not exist"
    stored = {(e["relation"], e["source_id"], e["target_id"]) for e in backend.edges}
    for e in result.get("subgraph_edges") or []:
        assert e["source"] in nodes and e["target"] in nodes
        if e.get("kind") == "computed":
            assert e["relation"] in ("SHARED_PAPERS", "COOCCURS_IN_PAPERS")
        else:
            # A relationship drawn as stored must be stored, in that direction.
            assert (e["relation"], e["source"], e["target"]) in stored or e["relation"] == "COOCCURS_IN_PAPERS"
    numbers = {s["step"] for s in result.get("steps") or []}
    for ref in re.findall(r"\[step (\d+)\]", result.get("answer") or ""):
        assert int(ref) in numbers, "the answer cites a step that does not exist"
    listed = {p for s in result.get("steps") or [] for p in s.get("paper_ids") or []}
    listed |= {r["id"] for s in result.get("steps") or [] for r in s.get("rows") or [] if str(r.get("id", "")).startswith("paper:")}
    for cited in re.findall(r"\[(paper:[^\]]+)\]", result.get("answer") or ""):
        assert cited in listed, "the answer cites a paper no step returned"


def rows_of(result: dict, step: int = -1) -> list[tuple[str, int]]:
    return [(r["label"], r["paper_count"]) for r in result["steps"][step]["rows"]]


RANK_ORGS = ("aggregate", {"entity_ids": [], "by": "organization", "metric": "paper_count", "limit": 1})


def test_leader_is_counted_over_every_organization_with_paper_level_attribution(toolset):
    result = ask(toolset, "Which organization has the most publications?", parse(), plan(RANK_ORGS))
    expected = reference_ranking()
    step = result["steps"][-1]
    assert rows_of(result) == expected[:1]
    assert step["total_count"] == len(expected), "the ranking must cover every organization, not the ones shown"
    assert [(r["label"], r["paper_count"]) for r in step["context_rows"]] == expected[1:5]
    assert f"**{expected[0][0]}** has the most papers: {expected[0][1]}" in result["answer"]
    # The researcher-level join would also give Alpha the paper its author wrote at Gamma.
    assert pid(8) not in reference_papers("alpha")
    assert expected[0] == ("Alpha University", 6)
    assert result["answer_source"] == "results"
    assert len(result["_calls"]) == 2, "a counted answer needs no model to write it"
    roles = {n["id"]: n.get("role") for n in result["subgraph_nodes"]}
    assert roles[ORG["alpha"]] == "result"
    assert "comparison" in roles.values() and result["subgraph_edges"]


@pytest.mark.parametrize("question", [
    "which org publishes the most?", "Show me the organization with the highest number of papers",
    "most productive institution?",
])
def test_varied_phrasings_keep_the_plan_the_model_made(toolset, question):
    assert rows_of(ask(toolset, question, parse(), plan(RANK_ORGS))) == reference_ranking()[:1]


def test_researcher_ranking_counts_distinct_papers(toolset):
    result = ask(toolset, "Top 3 researchers by publication count", parse(),
                 plan(("aggregate", {"entity_ids": [], "by": "researcher", "limit": 10})))
    counts = {}
    for n, (*_, authorships) in PAPERS.items():
        for r, _ in authorships:
            counts.setdefault(r, set()).add(n)
    assert [v for _, v in rows_of(result)] == sorted((len(v) for v in counts.values()), reverse=True)[:3]
    assert len(rows_of(result)) == 3, "the size the question asks for is applied"


def test_filters_in_the_question_are_never_dropped(toolset):
    # The model forgot the year; the plan is repaired or rejected, never run unrestricted.
    forgetful = plan(("aggregate", {"entity_ids": [], "by": "organization", "filters": {"method_id": GNN}}))
    result = ask(toolset, "Which organizations published the most graph neural networks papers in 2024?",
                 parse(("graph neural networks", "Method")), [forgetful, forgetful])
    assert rows_of(result) == reference_ranking(method=GNN, years=range(2024, 2025))
    assert result["steps"][-1]["args"]["filters"]["year_min"] == 2024


def test_counting_papers_reports_all_matches_not_the_listed_ones(toolset):
    result = ask(toolset, "How many AAAI 2023 papers are there?", parse(),
                 plan(("papers", {"filters": {"venue": "AAAI", "year_min": 2023, "year_max": 2023}, "limit": 1})))
    expected = sum(1 for v, y, *_ in PAPERS.values() if (v, y) == ("aaai", 2023))
    assert result["steps"][-1]["total_count"] == expected == 2
    assert f"**{expected}**" in result["answer"]


@pytest.mark.parametrize("bad_plan", [
    plan(("find", {"entity_type": "Organization", "text": "top organization"}), ("papers", {"filters": {"organization_id": "$step1.first_id"}})),
    plan(("papers", {"filters": {"organization_id": "top organization"}})),
    plan(RANK_ORGS),
])
def test_papers_of_the_top_organization_survives_three_kinds_of_bad_plan(toolset, bad_plan):
    result = ask(toolset, "Which papers did the top organization publish?", parse(), [bad_plan, bad_plan])
    assert result["steps"][-1]["tool"] == "papers"
    assert {r["id"] for r in result["steps"][-1]["rows"]} == reference_papers("alpha")


def test_comparison_and_a_single_named_count_claim_nothing_about_first_place(toolset):
    names = parse(("Beta Institute", "Organization"), ("Gamma Laboratory", "Organization"))
    result = ask(toolset, "Compare Beta Institute and Gamma Laboratory by number of papers", names,
                 plan(("aggregate", {"entity_ids": [ORG["beta"], ORG["gamma"]], "by": "organization"})))
    assert dict(rows_of(result)) == {ORG_NAMES[k]: len(reference_papers(k)) for k in ("beta", "gamma")}
    one = ask(toolset, "How many papers does Beta Institute have?", parse(("Beta Institute", "Organization")),
              plan(("aggregate", {"entity_ids": [ORG["beta"]], "by": "organization", "limit": 1})))
    assert "Beta Institute" in one["answer"] and "most" not in one["answer"]


def test_multi_hop_ranks_the_collaborators_the_first_step_found(toolset):
    result = ask(toolset, "Which of Alpha University's collaborators work on graph neural networks?",
                 parse(("Alpha University", "Organization"), ("graph neural networks", "Method")),
                 plan(("neighbors", {"node_id": ORG["alpha"], "predicates": ["COLLABORATED_WITH"], "filters": {"target_labels": ["Organization"]}}),
                      ("aggregate", {"entity_ids": "$step1.ids", "by": "organization", "filters": {"method_id": GNN}})))
    partners = {"beta", "gamma"}  # organizations sharing a two-author paper with Alpha
    assert {r["neighbor_id"] for r in result["steps"][0]["rows"]} == {ORG[p] for p in partners}
    assert dict(rows_of(result)) == {ORG_NAMES[p]: len(reference_papers(p, method=GNN)) for p in partners if reference_papers(p, method=GNN)}
    assert result["steps"][1]["depends_on"] == [1]


def test_path_keeps_every_link_in_order(toolset):
    result = ask(toolset, "How are Beta Institute and Gamma Laboratory connected?",
                 parse(("Beta Institute", "Organization"), ("Gamma Laboratory", "Organization")),
                 plan(("path", {"source_id": ORG["beta"], "target_id": ORG["gamma"], "predicates": ["COLLABORATED_WITH"]})))
    hops = result["steps"][-1]["rows"]
    assert len(hops) == 2, "Beta and Gamma are linked only through Alpha"
    assert {ORG["alpha"], ORG["beta"], ORG["gamma"]} == {n["id"] for n in result["subgraph_nodes"]}
    assert len(result["subgraph_edges"]) == 2
    # Names are written from the rows, so a model cannot exchange them between the two ends.
    assert result["answer_source"] == "results" and len(result["_calls"]) == 2
    assert all(ORG_NAMES[k] in result["answer"] for k in ("alpha", "beta", "gamma"))


def test_independent_step_runs_when_another_fails_and_the_answer_is_partial(toolset):
    result = ask(toolset, "Compare reinforcement learning organizations and the Nowhere Society", parse(("reinforcement learning", "Method")),
                 plan(("find", {"entity_type": "Organization", "text": "Nowhere Society"}),
                      ("papers", {"filters": {"organization_id": "$step1.ids"}}),
                      ("aggregate", {"entity_ids": [], "by": "organization", "filters": {"method_id": RL}})))
    assert [s["status"] for s in result["steps"]] == ["empty", "skipped", "ok"]
    assert result["outcome"] == "partial"
    assert dict(rows_of(result)) == dict(reference_ranking(method=RL))


def test_year_outside_the_corpus_is_empty_with_coverage_and_never_unrestricted(toolset):
    result = ask(toolset, "Which organizations published the most papers in 2030?", parse(),
                 plan(("aggregate", {"entity_ids": [], "by": "organization", "filters": {"year_min": 2030, "year_max": 2030}})))
    assert result["steps"][-1]["rows"] == [] and result["outcome"] == "empty"
    assert "2021" in result["answer"] and not result["subgraph_nodes"]


def test_a_name_the_graph_does_not_hold_is_reported_not_replaced(toolset):
    unrestricted = plan(("aggregate", {"entity_ids": [], "by": "organization"}))
    result = ask(toolset, "Which organizations published the most papers on quantum farming?",
                 parse(("quantum farming", "Topic")), [unrestricted, unrestricted])
    assert result["outcome"] == "not_found" and result["steps"] == []
    assert "quantum farming" in result["answer"]


def test_a_question_no_plan_answers_runs_nothing_in_its_place(toolset):
    nonsense = plan(("rank", {"network": "N2", "measure": "happiness"}))
    result = ask(toolset, "Which organization is the happiest?", parse(), [nonsense, nonsense])
    assert result["outcome"] == "unsupported" and result["steps"] == []


def test_same_name_researchers_ask_the_person(toolset):
    llm = Scripted(parse(("Wen Park", "Researcher")))
    result = run_ask("Which papers did Wen Park write?", toolset=toolset, llm=llm)
    assert result["status"] == "needs_disambiguation"
    assert len(result["disambiguation"][0]["candidates"]) == 2
    assert len(llm.calls) == 1, "nothing is planned before the person chooses"


def test_vietnamese_question_gets_vietnamese_text_and_canonical_names(toolset):
    result = ask(toolset, "Tổ chức nào có nhiều bài báo nhất?", parse(), plan(RANK_ORGS))
    assert result["language"] == "vi"
    assert "**Alpha University** có nhiều bài báo nhất: 6" in result["answer"]


def test_model_down_during_planning_is_an_error_not_an_answer(toolset):
    llm = Scripted(parse(), LLMError("request failed"), LLMError("request failed"))
    with pytest.raises(LLMError):
        run_ask("Tell me something about collaboration", toolset=toolset, llm=llm)


def test_counted_answers_survive_a_model_that_dies_after_planning(toolset):
    llm = Scripted(parse(), plan(RANK_ORGS))  # any further call raises
    result = run_ask("Which organization has the most publications?", toolset=toolset, llm=llm)
    assert result["outcome"] == "answered" and "Alpha University" in result["answer"]


def test_events_arrive_in_order_and_a_formatted_answer_claims_no_synthesis_stage(toolset):
    events = list(stream_ask("Which organization has the most publications?", toolset=toolset, llm=Scripted(parse(), plan(RANK_ORGS))))
    kinds = [e["event"] for e in events]
    assert kinds.index("plan") < kinds.index("step") < kinds.index("token") < kinds.index("done")
    assert not any(e["event"] == "stage" and e["data"]["stage"] == "synthesizing" for e in events)


# --- Conversation -------------------------------------------------------------------------

def test_follow_up_context_carries_ids_in_order_and_ids_are_not_looked_up_again(toolset):
    first = ask(toolset, "Top 3 organizations by publications", parse(),
                plan(("aggregate", {"entity_ids": [], "by": "organization", "limit": 3})))
    context = conversation.result_context(first)
    assert [(e["name"], e["rank"]) for e in context["entities"] if not e.get("next")] == [(n, i) for i, (n, _) in enumerate(reference_ranking()[:3], 1)]
    assert [e["rank"] for e in context["entities"] if e.get("next")] == [4], "the one shown after the three is marked"
    history = [{"question": first["question"], **context}]
    known = conversation.known_entities(history, toolset)
    assert [k["id"] for k in known][:len(context["entities"])] == [e["id"] for e in context["entities"]]
    text = conversation.history_text(history, "show the second one's papers")
    assert "(2) Beta Institute" in text


def test_ids_the_browser_invents_are_ignored(toolset):
    history = [{"question": "x", "entities": [{"id": "organization:I999", "name": "Forged"}, {"id": ORG["beta"], "name": "Wrong name"}]}]
    assert conversation.known_entities(history, toolset) == [{"id": ORG["beta"], "name": "Beta Institute", "type": "Organization"}]


def test_second_place_papers_follow_the_ranking(toolset):
    ranking_only = plan(("aggregate", {"entity_ids": [], "by": "organization", "limit": 2}))
    result = ask(toolset, "Show me the papers of the second most productive organization", parse(), [ranking_only, ranking_only])
    assert {r["id"] for r in result["steps"][-1]["rows"]} == reference_papers("beta")


def test_indexed_reference_selects_one_place_and_a_missing_place_is_explained(toolset):
    steps = (("aggregate", {"entity_ids": [], "by": "organization", "limit": 2}),
             ("papers", {"filters": {"organization_id": "$step1.ids[1]"}}))
    result = ask(toolset, "What did the second organization write?", parse(), plan(*steps))
    assert {r["id"] for r in result["steps"][-1]["rows"]} == reference_papers("beta")
    beyond = ask(toolset, "What did the ninth organization write?", parse(),
                 plan(steps[0], ("papers", {"filters": {"organization_id": "$step1.ids[8]"}})))
    assert beyond["outcome"] == "partial" and "no number 9" in beyond["steps"][-1]["note"]


def test_a_rewrite_that_only_adds_an_article_is_not_shown_as_a_rewrite():
    history = [{"question": "Which organizations publish most?", "results": []}]
    llm = Scripted({"category": "research_question", "needs_history": True, "standalone": "How are the Beta Institute and Gamma Laboratory connected?"})
    typed = "How are Beta Institute and Gamma Laboratory connected"
    assert conversation.rewrite_follow_up(typed, history, llm) == typed


# --- Checks on model-written text ------------------------------------------------------------

def test_internal_ids_are_rejected_and_community_labels_are_not():
    assert check_internal_ids("organization:I123 leads", "who leads?")
    assert check_internal_ids("Community N1:87 and research:L0:105 focus on vision", "themes?") == []


def test_a_number_from_another_row_is_rejected_on_a_line_that_names_one_row():
    steps = [{"rows": [{"label": "Alpha University", "paper_count": 6}, {"label": "Beta Institute", "paper_count": 4}]}]
    assert check_row_correspondence("1. Alpha University: 4 papers", steps, "top?")
    assert check_row_correspondence("1. Alpha University: 6 papers", steps, "top?") == []


def test_a_share_with_no_earlier_papers_is_not_stated_as_zero_percent(toolset):
    result = ask(toolset, "Which organizations increased their share of reinforcement learning papers after 2023?",
                 parse(("reinforcement learning", "Method")),
                 plan(("aggregate", {"entity_ids": [], "by": "organization", "metric": "share_growth",
                                     "filters": {"method_id": RL, "after_year": 2023}})))
    for line in result["answer"].splitlines():
        if "Gamma Laboratory" in line:
            assert "no papers up to 2023" in line and "0.0%" not in line


def test_the_first_index_format_degrades_in_the_open(toolset):
    """A deployment may still mount the index without authorship triples. Counts of an
    organization's papers stay exact; who is behind them is then disclosed, not assumed."""
    full = toolset.backend.attribution()
    toolset.backend.affiliations = AffiliationIndex({org: full.papers_of(org) for org in ORG.values()})
    assert not toolset.backend.attribution().has_authorships

    ranked = toolset.aggregate(by="organization", metric="paper_count", limit=10)
    assert [(r["label"], r["paper_count"]) for r in ranked.rows] == reference_ranking()
    assert not [e for e in ranked.subgraph_edges if e.get("relation") == "AFFILIATED_WITH" and e.get("kind") == "computed"]

    people = toolset.aggregate(by="researcher", filters={"organization_id": ORG["alpha"]})
    assert any("outside co-authors included" in note for note in people.caveats)


@pytest.mark.parametrize("venue", ["AAAI 2023", "venue:aaai 2023", "aaai-2023"])
def test_a_venue_written_with_its_year_keeps_both_restrictions(toolset, venue):
    """The local model writes the two as one value, with or without the year bounds as well."""
    for filters in ({"venue": venue}, {"venue": venue, "year_min": 2023, "year_max": 2023}):
        result = ask(toolset, "Which organization published the most papers at AAAI 2023?", parse(),
                     plan(("aggregate", {"entity_ids": [], "by": "organization", "filters": filters, "limit": 10})))
        assert rows_of(result) == reference_ranking(venue="aaai", years=range(2023, 2024)), filters


def test_a_venue_year_that_contradicts_the_year_bounds_is_refused(toolset):
    with pytest.raises(UnsupportedRequest, match="Unknown venue"):
        toolset.aggregate(by="organization", filters={"venue": "AAAI 2023", "year_min": 2024, "year_max": 2024})


@pytest.mark.parametrize("question, years", [
    ("Which organizations published the most papers since 2023?", range(2023, 2026)),
    ("Which organizations published the most papers after 2023?", range(2024, 2026)),
    ("Which organizations published the most papers before 2023?", range(2021, 2023)),
])
def test_an_open_year_range_is_not_closed_by_the_plan(toolset, question, years):
    named = 2023
    closed = plan(("aggregate", {"entity_ids": [], "by": "organization", "limit": 10,
                                 "filters": {"year_min": named, "year_max": named}}))
    result = ask(toolset, question, parse(), [closed, closed])
    assert rows_of(result) == reference_ranking(years=years)


def test_two_stated_years_are_left_to_the_plan():
    for question in ("papers since 2022 until 2024", "compare papers before and after 2023", "papers from 2021 to 2023"):
        assert "open_bound" not in read_constraints(question), question


def test_the_entries_shown_after_a_leader_can_be_named_by_place_but_are_not_the_answer(toolset):
    result = ask(toolset, "Which organization has the most publications?", parse(), plan(RANK_ORGS))
    context = conversation.result_context(result)
    expected = reference_ranking()
    assert [(e["name"], e.get("next", False)) for e in context["entities"]] == [
        (name, place > 0) for place, (name, _) in enumerate(expected[:5])
    ]
    text = conversation.history_text([{"question": "Which organization has the most publications?", **context}], "the second one")
    listed, shown_after = text.split("The same ranking went on")
    assert expected[0][0] in listed and expected[1][0] not in listed
    assert f"(2) {expected[1][0]}" in shown_after


def test_a_place_in_the_list_is_resolved_by_counting_not_by_the_model():
    entities = [{"id": f"organization:I{i}", "name": n, "type": "Organization", "rank": i, "next": i > 1}
                for i, n in enumerate(("Alpha University", "Beta Institute", "Gamma Laboratory"), 1)]
    history = [{"question": "Which organization has the most publications?", "entities": entities}]
    named = conversation.name_the_places
    assert named("Which papers did the second one publish?", history) == "Which papers did Beta Institute publish?"
    assert named("the third organization's papers", history) == "Gamma Laboratory's papers"
    # No such place, another kind of thing, or an ordinal that refers to no list.
    for message in ("What about the ninth one?", "the second researcher", "What was the first paper to use graphs?"):
        assert named(message, history) == message
    # The model is down: the place is still the right one.
    assert conversation.rewrite_follow_up("Show the papers of the second one", history, Scripted()) == "Show the papers of Beta Institute"
