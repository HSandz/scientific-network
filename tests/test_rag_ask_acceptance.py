"""Product acceptance suite for Ask (D047): what a person asks, checked against an independent count.

This is separate from the frozen research QA benchmark and scores nothing there. The corpus is
invented. Reference values are computed here from the raw affiliation observations, never from the
code under test. The model is scripted, so a failure is a failure of the loop, tools or checks
around it; what a real model decides is measured separately with live questions.
"""

import json
import re
from pathlib import Path

import pytest

from scientific_network.rag import conversation
from scientific_network.rag.affiliations import AffiliationIndex
from scientific_network.rag import agent
from scientific_network.rag.agent import MAX_CALLS, MAX_ROUNDS, run_ask, stream_ask
from scientific_network.rag.answer import check_internal_ids, check_row_correspondence, verify_answer, writer_trace
from scientific_network.rag.llm import InvalidJSONError, LLMError, LLMResult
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
    """Answers each model call with the next reply. A call past the script is the model being down,
    which for the answer writer means the rows are laid out without a model."""

    class config:  # noqa: N801
        model = "scripted"

    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    def complete(self, *, prompt_version, system, user, schema=None, schema_name="answer", max_tokens=None):
        self.calls.append({"prompt_version": prompt_version, "system": system, "user": user, "schema": schema})
        if schema_name == "self_check":
            parsed = {"answers_question": True, "problem": ""}
            return LLMResult(json.dumps(parsed), parsed, 10, 10, "stop", False, 1, "in", "out")
        if not self.replies:
            raise LLMError("request failed: scripted model has no more replies")
        value = self.replies.pop(0)
        if isinstance(value, Exception):
            raise value
        parsed = value if isinstance(value, dict) else None
        return LLMResult(json.dumps(value) if parsed else str(value), parsed, 10, 10, "stop", False, 1, "in", "out")

    def decisions(self) -> list[str]:
        return [c["user"] for c in self.calls if c["prompt_version"].startswith("ask-agent-")]


def decide(*calls: tuple[str, dict], then: str = "answer", action: str = "call_tools", message: str = "",
           language: str = "en", question: str = "") -> dict:
    return {"language": language, "question": question, "action": action,
            "calls": [{"tool": t, "args": a} for t, a in calls], "then": then, "message": message}


def find(text: str, kind: str | None = None) -> tuple[str, dict]:
    return ("find", {"text": text, **({"entity_type": kind} if kind else {})})


RANK_ORGS = ("aggregate", {"by": "organization", "metric": "paper_count", "limit": 1})


@pytest.fixture()
def toolset(tmp_path: Path) -> RAGToolset:
    return RAGToolset(InMemoryGraphBackend(graph()), analysis_dir=tmp_path, rag_dir=tmp_path)


def ask(toolset, question, *replies, **kw):
    llm = Scripted(*replies)
    result = run_ask(question, toolset=toolset, llm=llm, **kw)
    result["_llm"] = llm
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
        elif e.get("kind") == "paper_affiliation":
            # Every paper behind the link has an author who listed that organization on it.
            assert e["relation"] == "AFFILIATED_WITH" and e["paper_ids"]
            for paper in e["paper_ids"]:
                assert paper in backend.attribution().papers_of(e["target"])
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
    return [(r["name"], r["paper_count"]) for r in result["steps"][step]["rows"]]


# --- Counting and evidence ----------------------------------------------------------------

def test_leader_is_counted_over_every_organization_with_paper_level_attribution(toolset):
    result = ask(toolset, "Which organization has the most publications?", decide(RANK_ORGS))
    expected = reference_ranking()
    step = result["steps"][-1]
    assert rows_of(result) == expected[:1]
    assert step["total_count"] == len(expected), "the ranking must cover every organization, not the ones shown"
    assert [(r["name"], r["paper_count"]) for r in step["context_rows"]] == expected[1:5]
    # The researcher-level join would also give Alpha the paper its author wrote at Gamma.
    assert pid(8) not in reference_papers("alpha")
    assert expected[0] == ("Alpha University", 6)
    assert result["answer_source"] == "fallback", "the writer was down, so the rows are laid out"
    assert "Alpha University" in result["answer"] and "6" in result["answer"]
    roles = {n["id"]: n.get("role") for n in result["subgraph_nodes"]}
    assert roles[ORG["alpha"]] == "result"
    assert "comparison" in roles.values() and not result["subgraph_edges"]
    assert result["result_papers"], "representative papers are available in the inspector"


def test_invalid_answer_step_numbers_are_reported_in_the_payload(toolset):
    decision = decide(find("Alpha University"), RANK_ORGS)
    decision["answer_steps"] = [1, 9]
    result = ask(toolset, "Which organization has the most papers?", decision)
    assert result["answer_steps"] == [2]
    assert result["invalid_answer_steps"] == [1, 9]


def test_filters_reach_the_query_as_written(toolset):
    result = ask(toolset, "Which organizations published the most graph neural networks papers in 2024?",
                 decide(find("graph neural networks", "Method"),
                        ("aggregate", {"by": "organization", "limit": 10,
                                       "filters": {"method_id": "$step1.ids[0]", "year_min": 2024, "year_max": 2024}})))
    assert rows_of(result) == reference_ranking(method=GNN, years=range(2024, 2025))
    assert result["outcome"] == "answered" and len(result["_llm"].decisions()) == 1


def test_counting_papers_reports_all_matches_not_the_listed_ones(toolset):
    result = ask(toolset, "How many AAAI 2023 papers are there?",
                 decide(("papers", {"filters": {"venue": "AAAI", "year_min": 2023, "year_max": 2023}, "limit": 1})))
    expected = sum(1 for v, y, *_ in PAPERS.values() if (v, y) == ("aaai", 2023))
    assert result["steps"][-1]["total_count"] == expected == 2
    assert len(result["steps"][-1]["rows"]) == 1


def test_comparison_reports_exactly_the_named_groups(toolset):
    result = ask(toolset, "Compare Beta Institute and Gamma Laboratory by number of papers",
                 decide(find("Beta Institute", "Organization"), find("Gamma Laboratory", "Organization"),
                        ("aggregate", {"by": "organization", "entity_ids": ["$step1.ids", "$step2.ids"]})))
    assert dict(rows_of(result)) == {ORG_NAMES[k]: len(reference_papers(k)) for k in ("beta", "gamma")}


def test_year_outside_the_corpus_is_empty_with_coverage_and_never_unrestricted(toolset):
    result = ask(toolset, "Which organizations published the most papers in 2030?",
                 decide(("aggregate", {"by": "organization", "filters": {"year_min": 2030, "year_max": 2030}})),
                 decide(action="answer"))
    assert result["steps"][-1]["rows"] == [] and result["outcome"] == "empty"
    assert "2021" in result["answer"] and not result["subgraph_nodes"]


# --- The loop: several hops, references, failures and bounds ------------------------------

def test_multi_hop_ranks_the_collaborators_the_first_step_found(toolset):
    result = ask(toolset, "Which of Alpha University's collaborators work on graph neural networks?",
                 decide(find("Alpha University", "Organization"), find("graph neural networks", "Method"),
                        ("neighbors", {"node_id": "$step1.ids[0]", "predicates": ["COLLABORATED_WITH"], "target_labels": ["Organization"]}),
                        ("aggregate", {"entity_ids": "$step3.ids", "by": "organization", "filters": {"method_id": "$step2.ids[0]"}})))
    partners = {"beta", "gamma"}  # organizations sharing a two-author paper with Alpha
    assert {r["id"] for r in result["steps"][2]["rows"]} == {ORG[p] for p in partners}
    assert dict(rows_of(result)) == {ORG_NAMES[p]: len(reference_papers(p, method=GNN)) for p in partners if reference_papers(p, method=GNN)}
    assert 3 in result["steps"][3]["depends_on"]


DROPPED_PARTNERS = (
    find("Alpha University", "Organization"), find("graph neural networks", "Method"),
    ("neighbors", {"node_id": "$step1.ids[0]", "predicates": ["COLLABORATED_WITH"], "target_labels": ["Organization"]}),
    ("aggregate", {"entity_ids": "$step1.ids", "by": "organization", "filters": {"method_id": "$step2.ids[0]"}}),
)


def test_a_chain_that_dropped_the_set_it_found_is_replanned_once(toolset):
    result = ask(toolset, "Which of Alpha University's collaborators work on graph neural networks?",
                 decide(*DROPPED_PARTNERS),
                 decide(("aggregate", {"entity_ids": "$step3.ids", "by": "organization",
                                       "filters": {"method_id": "$step2.ids[0]"}})) | {"answer_steps": [5]})
    assert "step 3 found 2 entities" in result["_llm"].decisions()[1]
    assert result["answer_steps"] == [5] and 3 in result["steps"][4]["depends_on"]
    assert {r["id"] for r in result["steps"][4]["rows"]} <= {ORG["beta"], ORG["gamma"]}
    assert result["agent"]["chain_rechecked"] and result["outcome"] == "answered" and "assumptions" not in result


def test_separate_parts_survive_the_chain_check_and_it_never_repeats(toolset):
    result = ask(toolset, "How many GNN papers has Alpha University, and who are its collaborators?",
                 decide(*DROPPED_PARTNERS), decide(action="answer") | {"answer_steps": [3, 4]})
    assert result["answer_steps"] == [3, 4] and result["outcome"] == "answered"
    assert len(result["_llm"].decisions()) == 2


def test_a_complete_chain_costs_no_extra_planning(toolset):
    result = ask(toolset, "Which of Alpha University's collaborators work on graph neural networks?",
                 decide(*DROPPED_PARTNERS[:3], ("aggregate", {"entity_ids": "$step3.ids", "by": "organization",
                                                              "filters": {"method_id": "$step2.ids[0]"}})))
    assert result["agent"]["rounds"] == 1 and not result["agent"]["chain_rechecked"]


PARTNERS_OF_ALPHA = (find("Alpha University", "Organization"),
                     ("neighbors", {"node_id": "$step1.ids[0]", "predicates": ["COLLABORATED_WITH"]}))


@pytest.mark.parametrize(("earlier", "named", "answer"), [
    ((), [2], [3]),                                                          # named the step it built on
    ((("aggregate", {"by": "organization"}),), [3], [4]),                    # named the query it then corrected
    ((("papers", {"filters": {"organization_id": "$step1.ids[0]"}}),), [3], [4, 3]),  # a separate part stays
])
def test_a_finishing_call_is_the_answer_though_the_planner_named_an_earlier_step(toolset, earlier, named, answer):
    result = ask(toolset, "Which of Alpha's collaborators publishes most?",
                 decide(*PARTNERS_OF_ALPHA, *earlier, then="continue"),
                 decide(("aggregate", {"by": "organization", "entity_ids": ["$step2.ids"]})) | {"answer_steps": named})
    assert result["answer_steps"] == answer


def test_answer_steps_that_name_the_finishing_call_are_kept_as_given(toolset):
    result = ask(toolset, "Who are Alpha's collaborators and which publishes most?",
                 decide(*PARTNERS_OF_ALPHA, then="continue"),
                 decide(("aggregate", {"by": "organization", "entity_ids": ["$step2.ids"]})) | {"answer_steps": [2, 3]})
    assert result["answer_steps"] == [2, 3]


TWO_STEPS = {"plan": [{"find": "collaborators of Alpha University", "from": [], "kind": "query"},
                      {"find": "the one with most papers", "from": [1], "kind": "query"}]}


def test_the_plan_comes_before_the_calls_and_is_shown_again_in_the_next_round(toolset):
    fields = list(agent.DECISION_SCHEMA["properties"])
    assert fields.index("plan") < fields.index("calls") and "plan" in agent.DECISION_SCHEMA["required"]
    result = ask(toolset, "Which of Alpha's collaborators publishes most?",
                 decide(*PARTNERS_OF_ALPHA, then="continue") | TWO_STEPS,
                 decide(("aggregate", {"by": "organization", "entity_ids": ["$step2.ids"]})))
    first, second = result["_llm"].decisions()
    assert "Your plan:" not in first and "Your plan: 1. collaborators of Alpha University 2. the one with most papers (from 1)" in second
    assert result["agent"]["plan"] == TWO_STEPS["plan"]
    assert ["plan" in c["schema"]["properties"] for c in result["_llm"].calls if c["schema"]] == [True, False]


def test_the_paper_total_of_a_ranked_set_counts_only_that_set(toolset):
    result = ask(toolset, "How many papers did Alpha's collaborators publish?",
                 decide(*PARTNERS_OF_ALPHA, ("aggregate", {"by": "organization", "entity_ids": ["$step2.ids"]})))
    expected = reference_papers("beta") | reference_papers("gamma")
    assert len(expected) < len(PAPERS)
    assert result["steps"][-1]["population_papers"] == len(expected)
    assert f"over {len(expected)} distinct papers" in result["steps"][-1]["note"]


def test_an_unfinished_plan_goes_back_to_the_planner_once(toolset):
    finish = decide(("aggregate", {"by": "organization", "entity_ids": ["$step2.ids"]})) | {"answer_steps": [3]}
    result = ask(toolset, "Which of Alpha's collaborators publishes most?", decide(*PARTNERS_OF_ALPHA) | TWO_STEPS, finish)
    assert "Still missing: the one with most papers" in result["_llm"].decisions()[1]
    assert result["answer_steps"] == [3] and result["agent"]["reported_incomplete"]
    kept = ask(toolset, "Which of Alpha's collaborators publishes most?", decide(*PARTNERS_OF_ALPHA) | TWO_STEPS,
               decide(action="answer") | {"answer_steps": [2]})
    assert len(kept["_llm"].decisions()) == 2 and kept["answer_steps"] == [2]


@pytest.mark.parametrize("plan", [
    [{"find": "ID of Alpha", "from": [], "kind": "lookup"}, {"find": "its collaborators", "from": [1], "kind": "query"},
     {"find": "the name of the first", "from": [2], "kind": "conclusion"}],
    [{"find": "papers of Alpha", "from": [], "kind": "query"}, {"find": "its collaborators", "from": [], "kind": "query"}],
])
def test_lookups_conclusions_and_separate_parts_do_not_make_a_plan_unfinished(toolset, plan):
    result = ask(toolset, "Who are Alpha's collaborators?", decide(*PARTNERS_OF_ALPHA) | {"plan": plan})
    assert len(result["_llm"].decisions()) == 1 and not result["agent"]["reported_incomplete"]


def test_partner_set_uses_hidden_rows_and_excludes_the_anchor(toolset):
    result = ask(toolset, "Rank Alpha's collaborators by their publications",
                 decide(find("Alpha University", "Organization"),
                        ("neighbors", {"node_id": "$step1.ids[0]", "predicates": ["COLLABORATED_WITH"], "limit": 1}),
                        ("aggregate", {"by": "organization", "entity_ids": ["$step2.ids"]})))
    _, source, ranking = result["steps"]
    assert len(source["rows"]) == 1 and source["total_count"] == 2
    assert "distinct shared papers" in source["note"]
    assert set(ranking["args"]["entity_ids"]) == {ORG["beta"], ORG["gamma"]}
    assert ranking["input_sets"] == [{"step": 2, "argument": "entity_ids", "count": 2}]
    assert "used all 2 IDs from step 2" in ranking["note"]
    own = toolset.aggregate([ORG["alpha"]], by="organization")
    assert {r["id"] for r in own.rows} == {ORG["alpha"]}
    assert "own output" in own.note


def test_expanded_set_respects_argument_bound(toolset, monkeypatch):
    monkeypatch.setattr("scientific_network.rag.agent.MAX_ENTITY_ARGUMENTS", 1)
    result = ask(toolset, "Rank Alpha's collaborators by their publications",
                 decide(find("Alpha University", "Organization"),
                        ("neighbors", {"node_id": "$step1.ids[0]", "predicates": ["COLLABORATED_WITH"]}),
                        ("aggregate", {"by": "organization", "entity_ids": ["$step2.ids"]})),
                 decide(action="answer"))
    assert [step["tool"] for step in result["steps"]] == ["find", "neighbors"]


def test_entities_that_only_led_to_the_answer_are_not_drawn_as_it(toolset):
    result = ask(toolset, "What did the most productive organization write?",
                 decide(("aggregate", {"by": "organization", "limit": 2}), then="continue"),
                 decide(("papers", {"filters": {"organization_id": "$step1.ids[0]"}})))
    drawn = {n["id"]: n for n in result["subgraph_nodes"]}
    assert {i for i, n in drawn.items() if n["role"] == "result"} <= reference_papers("alpha")
    # Beta was ranked on the way; it keeps no rank or value.
    assert ORG["beta"] not in drawn or "value" not in drawn[ORG["beta"]]


@pytest.mark.parametrize("copied,used_all", [(3, True), (2, False)])
def test_copying_the_rows_shown_of_a_longer_result_means_the_whole_result(toolset, monkeypatch, copied, used_all):
    monkeypatch.setattr(agent, "_OBSERVED_ROWS", 3)
    monkeypatch.setattr(agent, "_OBSERVED_ROWS_EARLIER", 3)
    ranked = [r["id"] for r in toolset.aggregate(by="researcher", limit=10).rows]
    assert len(ranked) > 3
    result = ask(toolset, "How many papers do those researchers have in 2024?",
                 decide(("aggregate", {"by": "researcher", "limit": 10}), then="continue"),
                 decide(("aggregate", {"by": "researcher", "entity_ids": ranked[:copied],
                                       "filters": {"year_min": 2024, "year_max": 2024}})))
    step = result["steps"][-1]
    assert set(step["args"]["entity_ids"]) == set(ranked if used_all else ranked[:copied])
    assert step["note"].startswith("Covers all ") is used_all


def test_copied_rows_are_still_recognised_beside_the_entity_the_search_started_from(toolset, monkeypatch):
    monkeypatch.setattr(agent, "_OBSERVED_ROWS", 3)
    monkeypatch.setattr(agent, "_OBSERVED_ROWS_EARLIER", 3)
    ranked = [r["id"] for r in toolset.aggregate(by="researcher", filters={"method_id": [GNN, RL]}, limit=10).rows]
    assert len(ranked) > 3
    result = ask(toolset, "How many papers do the graph neural networks researchers have?",
                 decide(find("graph neural networks", "Method"), find("reinforcement learning"),
                        ("aggregate", {"by": "researcher", "filters": {"method_id": ["$step1.ids[0]", "$step2.ids[0]"]}}),
                        then="continue"),
                 decide(("aggregate", {"by": "researcher", "entity_ids": [*ranked[:3], GNN]})))
    assert set(ranked) <= set(result["steps"][-1]["args"]["entity_ids"])


@pytest.mark.parametrize("question,applied", [("Which organizations published most?", False),
                                               ("Which organizations published most at aaai?", True)])
def test_a_venue_nobody_named_does_not_narrow_the_collection(toolset, question, applied):
    result = ask(toolset, question, decide(("aggregate", {"by": "organization", "filters": {"venue": ["AAAI"]}})))
    assert rows_of(result) == reference_ranking(**({"venue": "aaai"} if applied else {}))
    assert ("was not applied" in result["steps"][-1]["note"]) is not applied


def test_the_next_call_can_be_chosen_from_the_previous_result(toolset):
    llm_result = ask(
        toolset, "What did the most productive organization write?",
        decide(RANK_ORGS, then="continue"),
        decide(("papers", {"filters": {"organization_id": [ORG["alpha"]]}})),
    )
    assert {r["id"] for r in llm_result["steps"][-1]["rows"]} == reference_papers("alpha")
    assert "Alpha University" in llm_result["_llm"].decisions()[1], "the second decision reads the first result"
    assert llm_result["steps"][-1]["depends_on"] == [1]


def test_path_keeps_every_link_in_order(toolset):
    result = ask(toolset, "How are Beta Institute and Gamma Laboratory connected?",
                 decide(find("Beta Institute", "Organization"), find("Gamma Laboratory", "Organization"),
                        ("path", {"source_id": "$step1.ids[0]", "target_id": "$step2.ids[0]"})))
    hops = result["steps"][-1]["rows"]
    order = [n["id"] for n in sorted(result["subgraph_nodes"], key=lambda n: n["position"])]
    assert order[0] == ORG["beta"] and order[-1] == ORG["gamma"]
    # Each link joins the two entities next to each other, in whichever direction it is stored.
    assert [{h["source"], h["target"]} for h in hops] == [{a, b} for a, b in zip(order, order[1:])]
    assert len(result["subgraph_edges"]) == len(hops)


def test_independent_step_runs_when_another_finds_nothing_and_the_answer_is_partial(toolset):
    result = ask(
        toolset, "Compare reinforcement learning organizations and the Nowhere Society",
        decide(find("Nowhere Society", "Organization"), find("reinforcement learning", "Method"),
               ("papers", {"filters": {"organization_id": "$step1.ids"}}),
               ("aggregate", {"by": "organization", "filters": {"method_id": "$step2.ids[0]"}}), then="continue"),
        decide(action="answer"))
    assert [s["status"] for s in result["steps"]] == ["empty", "ok", "skipped", "ok"]
    assert result["outcome"] == "partial"
    assert dict(rows_of(result)) == dict(reference_ranking(method=RL))


def test_a_name_the_graph_does_not_hold_is_reported_not_replaced(toolset):
    result = ask(toolset, "Which organizations published the most papers on quantum farming?",
                 decide(find("quantum farming", "Topic"),
                        ("aggregate", {"by": "organization", "filters": {"topic_id": "$step1.ids"}})),
                 decide(action="answer"))
    assert result["outcome"] == "not_found"
    assert [s["status"] for s in result["steps"]] == ["empty", "skipped"]


def test_a_lookup_under_the_wrong_kind_still_finds_the_name_and_says_so(toolset):
    result = ask(toolset, "Which organizations publish on graph neural networks?",
                 decide(find("graph neural networks", "Dataset"),
                        ("aggregate", {"by": "organization", "filters": {"method_id": "$step1.ids[0]"}})))
    assert result["steps"][0]["rows"][0]["id"] == GNN
    assert "No Dataset is named" in result["steps"][0]["note"]
    assert dict(rows_of(result)) == dict(reference_ranking(method=GNN))


@pytest.mark.parametrize("filters", [
    {"method_id": ["Q1"]},                       # an ID written without its kind
    {"topic_id": [GNN]},                         # an ID filed under another kind's key
    {"method_id": GNN, "venue": ["AAAI", "IJCAI"]},  # both venues are no restriction
])
def test_ids_and_filters_are_normalised_by_what_they_are(toolset, filters):
    result = ask(toolset, "graph neural network organizations",
                 decide(find("graph neural networks", "Method"),
                        ("aggregate", {"by": "organization", "limit": 10, "filters": filters})))
    assert dict(rows_of(result)) == dict(reference_ranking(method=GNN))


@pytest.mark.parametrize("bad_call, complaint", [
    (("papers", {"filters": {"organization_id": "Alpha University"}}), "is a name"),
    (("papers", {"filters": {"organization_id": "organization:I999"}}), "was not returned"),
    (("papers", {"sort": "mood"}), "mood"),
    (("papers", {"colour": "red"}), "colour"),
])
def test_a_call_that_cannot_run_is_explained_to_the_model_and_never_run(toolset, bad_call, complaint):
    result = ask(toolset, "papers", decide(bad_call), decide(("papers", {"filters": {"venue": "IJCAI"}})))
    assert len(result["steps"]) == 1, "the rejected call left no step"
    assert complaint in result["_llm"].decisions()[1]


def test_lookups_alone_do_not_end_the_loop(toolset):
    result = ask(toolset, "How many papers does Beta Institute have?",
                 decide(find("Beta Institute", "Organization")),  # says "answer", but only looked a name up
                 decide(("papers", {"filters": {"organization_id": [ORG["beta"]]}})))
    assert result["steps"][-1]["total_count"] == len(reference_papers("beta"))
    assert "Name lookups only resolve entities" in result["_llm"].decisions()[1]


@pytest.mark.parametrize("second", [decide(action="answer"), InvalidJSONError("invalid", 1, 1)])
def test_lookup_candidates_are_kept_out_of_the_writer(toolset, second):
    result = ask(toolset, "Which universities publish with Beta Institute?",
                 decide(find("Beta Institute", "Organization")), second)
    assert result["outcome"] == "partial"
    assert result["answer_steps"] == []
    assert result["steps"][0]["rows"][0]["id"] == ORG["beta"]
    assert "Name matches" in result["answer"]
    assert len(result["_llm"].calls) == len(result["_llm"].decisions()) == 2


def test_the_model_cannot_answer_before_anything_was_retrieved(toolset):
    result = ask(toolset, "Which organization publishes most?", decide(RANK_ORGS))
    actions = result["_llm"].calls[0]["schema"]["properties"]["action"]["enum"]
    assert "answer" not in actions and "call_tools" in actions


def test_the_same_call_is_not_run_twice_and_the_loop_is_bounded(toolset):
    again = decide(RANK_ORGS, then="continue")
    result = ask(toolset, "Which organization publishes most?", *[again] * 20)
    assert len(result["steps"]) == 1
    assert len(result["_llm"].decisions()) <= MAX_ROUNDS


def test_the_number_of_calls_is_bounded(toolset):
    rounds = [decide(*[("papers", {"filters": {"year_min": 2021}, "limit": 4 * r + i + 1}) for i in range(4)], then="continue")
              for r in range(4)]
    result = ask(toolset, "papers", *rounds)
    assert len(result["steps"]) == MAX_CALLS


def test_no_new_round_starts_after_the_time_budget(toolset):
    ticks = iter([0.0, 500.0, 1000.0])
    result = ask(toolset, "papers", decide(("papers", {}), then="continue"), decide(("papers", {"limit": 1})),
                 clock=lambda: next(ticks))
    assert len(result["steps"]) == 1 and result["outcome"] == "partial"


def test_an_unrunnable_question_runs_nothing_in_its_place(toolset):
    nonsense = decide(("rank", {"network": "N2", "measure": "happiness"}))
    result = ask(toolset, "Which organization is the happiest?", *[nonsense] * MAX_ROUNDS)
    assert result["outcome"] == "unsupported"
    assert [(s["tool"], s["status"], s["rows"]) for s in result["steps"]] == [("rank", "unsupported", [])]


def test_unreadable_model_output_is_reported(toolset):
    result = ask(toolset, "Which organization publishes most?", InvalidJSONError("bad", 1, 1))
    assert result["outcome"] == "unsupported" and result["steps"] == []


def test_model_down_before_any_result_is_an_error_not_an_answer(toolset):
    with pytest.raises(LLMError):
        run_ask("Tell me something about collaboration", toolset=toolset, llm=Scripted())


@pytest.mark.parametrize("action", ["decline", "clarify"])
def test_a_reply_that_is_not_from_results_may_state_no_numbers(toolset, action):
    first = decide(action=action)
    reply = decide(action="decline", message="I can look into these papers.")
    plain = ask(toolset, "hello", first, reply)
    assert plain["mode"] == "chat" and plain["category"] == "out_of_scope" and plain["steps"] == []
    assert plain["answer"] == "I can look into these papers." and len(plain["_llm"].calls) == 2
    invented = ask(toolset, "hello", first, decide(action="decline", message="Alpha University has 940 papers."))
    assert "940" not in invented["answer"]


@pytest.mark.parametrize("action", ["clarify", "decline"])
def test_the_loop_tries_an_answerable_reading_before_replying(toolset, action):
    result = ask(toolset, "Beta Institute", decide(action=action),
                 decide(find("Beta Institute"), ("profile", {"entity_id": "$step1.first_id"}),
                        message="Read the name as a request for a profile."))
    assert result["outcome"] == "answered"
    assert "run the most likely interpretation" in result["_llm"].decisions()[1]
    assert result["_llm"].calls[1]["schema"]["properties"]["action"]["enum"] == ["call_tools", "decline"]
    assert result["steps"][1]["note"].startswith("Assumption: Read the name as a request for a profile.")


def test_an_empty_non_english_lookup_prompts_one_canonical_retry(toolset):
    query = ("papers", {"filters": {"method_id": "$step2.first_id"}})
    result = ask(toolset, "Mạng nơ-ron đồ thị", decide(find("mạng nơ-ron đồ thị"), language="vi"),
                 decide(find("graph neural networks", "Method"), query, language="vi"))
    assert [s["status"] for s in result["steps"]] == ["empty", "ok", "ok"]
    assert result["outcome"] == "answered"
    assert "canonical English name" in result["_llm"].decisions()[1]
    result = ask(toolset, "Kỹ thuật bí ẩn", decide(find("kỹ thuật bí ẩn"), language="vi"),
                 decide(find("mystery method")), decide(action="clarify", message="Bạn muốn nói đến phương pháp nào?"))
    assert result["category"] == "clarify"
    assert sum("canonical English name" in prompt for prompt in result["_llm"].decisions()) == 1


def test_same_name_researchers_ask_the_person_and_the_choice_is_used(toolset):
    steps = decide(find("Wen Park", "Researcher"), ("papers", {"filters": {"researcher_id": "$step1.ids[0]"}}))
    asked = ask(toolset, "Which papers did Wen Park write?", steps)
    assert asked["status"] == "needs_disambiguation"
    assert len(asked["disambiguation"][0]["candidates"]) == 2
    assert len(asked["_llm"].calls) == 1, "nothing more is decided before the person chooses"
    chosen = ask(toolset, "Which papers did Wen Park write?", steps,
                 resolved_overrides={"Wen Park": "researcher:openalex:A7"})
    assert [r["id"] for r in chosen["steps"][-1]["rows"]] == [pid(9)]


@pytest.mark.parametrize("mode, tool", [("local", "search_text"), ("global", "search_communities")])
def test_a_forced_view_runs_its_tool_whatever_the_model_chose(toolset, mode, tool):
    result = ask(toolset, "Which organization publishes most?", decide(RANK_ORGS), decide(action="answer"), mode=mode,
                 reports_path=toolset.rag_dir / "no-reports.json")
    assert result["steps"][0]["tool"] == tool


def test_events_arrive_in_order(toolset):
    events = list(stream_ask("Which organization has the most publications?", toolset=toolset, llm=Scripted(decide(RANK_ORGS))))
    kinds = [e["event"] for e in events]
    assert kinds.index("plan") < kinds.index("step") < kinds.index("token") < kinds.index("done")
    stages = [e["data"]["stage"] for e in events if e["event"] == "stage"]
    assert stages == ["parsing", "retrieving", "synthesizing"]


# --- Answers ------------------------------------------------------------------------------

def test_a_model_answer_that_passes_the_checks_is_shown(toolset):
    result = ask(toolset, "Which organization has the most publications?", decide(RANK_ORGS),
                 "Alpha University has the most papers, with 6 [step 1].")
    assert result["answer_source"] == "model" and result["answer"].startswith("Alpha University")


@pytest.mark.parametrize("wrong", [
    "Alpha University has the most papers, with 61 [step 1].",
    "Omega Polytechnic Institute has the most papers, with 6 [step 1].",
    "Alpha University has the most papers, with 6 [step 4].",
])
def test_a_model_answer_that_fails_the_checks_twice_is_replaced_by_the_rows(toolset, wrong):
    result = ask(toolset, "Which organization has the most publications?", decide(RANK_ORGS), wrong, wrong)
    assert result["answer_source"] == "fallback" and result["rejected_answer_errors"]
    assert wrong not in result["answer"] and "Alpha University" in result["answer"]


@pytest.mark.parametrize("language", ["en", "vi"])
def test_the_same_checks_apply_in_every_language(toolset, language):
    trace = writer_trace(ask(toolset, "q", decide(RANK_ORGS))["steps"], {1})
    good = {"en": "Alpha University leads with 6 papers [step 1].", "vi": "Alpha University dẫn đầu với 6 bài [step 1]."}[language]
    bad = good.replace("6", "7", 1)
    assert verify_answer(good, trace, "q") == []
    assert verify_answer(bad, trace, "q")


def test_vietnamese_question_gets_vietnamese_fixed_text_and_stored_names(toolset):
    result = ask(toolset, "Tổ chức nào có nhiều bài báo nhất?", decide(RANK_ORGS, language="vi"))
    assert result["language"] == "vi" and "Alpha University" in result["answer"]
    assert re.search("[àáảãạăâđèéêìíòóôơùúưỳ]", result["answer"])


def test_internal_ids_are_rejected_and_community_labels_are_not():
    assert check_internal_ids("organization:I123 leads", "who leads?")
    assert check_internal_ids("Community N1:87 and research:L0:105 focus on vision", "themes?") == []


def test_a_number_from_another_row_is_rejected_on_a_line_that_names_one_row():
    trace = {"steps": [{"rows": [{"Organization": "Alpha University", "Papers": "6"}, {"Organization": "Beta Institute", "Papers": "4"}]}]}
    assert check_row_correspondence("1. Alpha University: 4 papers", trace, "top?")
    assert check_row_correspondence("1. Alpha University: 6 papers", trace, "top?") == []


# --- Conversation -------------------------------------------------------------------------

def three_leaders(toolset):
    return ask(toolset, "Top 3 organizations by publications", decide(("aggregate", {"by": "organization", "limit": 3})))


def test_follow_up_context_carries_ids_order_and_calls_but_no_values(toolset):
    first = three_leaders(toolset)
    context = conversation.result_context(first)
    assert [(e["name"], e["rank"]) for e in context["entities"] if not e.get("next")] == [
        (n, i) for i, (n, _) in enumerate(reference_ranking()[:3], 1)]
    assert [e["rank"] for e in context["entities"] if e.get("next")] == [4], "the one shown after the three is marked"
    assert [c["tool"] for c in context["calls"]] == ["aggregate"]
    history = [{"question": first["question"], **context}]
    known = conversation.known_entities(history, toolset)
    assert set(known) >= {e["id"] for e in context["entities"]}
    text = conversation.history_text(history, known)
    assert f"2. Beta Institute (Organization, {ORG['beta']})" in text
    assert "= 6" not in text, "a new answer needs a new query"


def test_a_follow_up_may_use_ids_the_conversation_carried(toolset):
    first = three_leaders(toolset)
    history = [{"question": first["question"], **conversation.result_context(first)}]
    follow = ask(toolset, "Show me what the second one wrote",
                 decide(("papers", {"filters": {"organization_id": [ORG["beta"]]}}),
                        question="Show me what Beta Institute wrote"), history=history)
    assert {r["id"] for r in follow["steps"][-1]["rows"]} == reference_papers("beta")
    assert follow["read_as"] == "Show me what Beta Institute wrote"


@pytest.mark.parametrize(("question", "filters"), [
    ("Use 2023 figures?", {"venue": ["AAAI"], "year_min": 2023, "year_max": 2023,
                          "method_id": [GNN]}),
    ("Across all subjects?", {"venue": ["AAAI"], "year_min": 2024, "year_max": 2024}),
    ("At IJCAI instead?", {"venue": ["IJCAI"], "year_min": 2024, "year_max": 2024,
                          "method_id": [GNN]}),
])
def test_follow_up_sees_applied_filters_and_chooses_what_changes(toolset, question, filters):
    applied = {"venue": ["AAAI"], "year_min": 2024, "year_max": 2024,
               "method_id": [GNN]}
    history = [{"question": "How many AAAI papers used this method in 2024?", **conversation.result_context({
        "status": "ok",
        "answer_steps": [2],
        "steps": [
            {"step": 1, "tool": "aggregate", "rows": [{}], "args": {"by": "year"}},
            {"step": 2, "tool": "aggregate", "rows": [{}], "args": {
                "by": "organization", "metric": "paper_count", "filters": applied,
            }},
        ],
    })}]
    known = conversation.known_entities(history, toolset)
    record, = [json.loads(line.split("ran: ", 1)[1])
               for line in conversation.history_text(history, known).splitlines()
               if line.startswith("  ran: ")]
    assert record == {"tool": "aggregate", "args": {
        "by": "organization", "metric": "paper_count", "filters": applied,
    }}
    result = ask(toolset, question, decide(("papers", {"filters": filters})), history=history)
    assert result["steps"][0]["args"]["filters"] == filters


def test_ids_the_browser_invents_are_ignored(toolset):
    history = [{"question": "x", "entities": [{"id": "organization:I999", "name": "Forged"}, {"id": ORG["beta"], "name": "Wrong name"}]}]
    assert conversation.known_entities(history, toolset) == {ORG["beta"]: {"name": "Beta Institute", "type": "Organization"}}


@pytest.mark.parametrize("rewrite", [
    "Show the 940 papers of Beta Institute",                     # a number nobody said
    "Show the papers of the Beta Institute",                     # the same words with an article
])
def test_a_rewrite_that_adds_a_number_or_nothing_is_not_shown(toolset, rewrite):
    history = [{"question": "Which organizations publish most?", "results": []}]
    result = ask(toolset, "Show the papers of Beta Institute",
                 decide(("papers", {"filters": {"venue": "AAAI"}}), question=rewrite), history=history)
    assert "read_as" not in result and result["question"] == "Show the papers of Beta Institute"


# --- Tool semantics reachable through the loop ---------------------------------------------

def test_a_share_with_no_earlier_papers_is_undefined_not_zero(toolset):
    result = ask(toolset, "Which organizations increased their share of reinforcement learning papers after 2023?",
                 decide(find("reinforcement learning", "Method"),
                        ("aggregate", {"by": "organization", "metric": "share_growth", "after_year": 2023,
                                       "min_post_total_papers": 1, "min_post_subject_papers": 0,
                                       "filters": {"method_id": "$step1.ids[0]"}})))
    step = result["steps"][-1]
    assert "Gamma Laboratory" not in [r["name"] for r in step["rows"]]
    assert any("undefined" in note for note in step["caveats"])


def test_the_first_index_format_degrades_in_the_open(toolset):
    """A deployment may still mount the index without authorship triples. Counts of an
    organization's papers stay exact; who is behind them is then disclosed, not assumed."""
    full = toolset.backend.attribution()
    toolset.backend.affiliations = AffiliationIndex({org: full.papers_of(org) for org in ORG.values()})
    assert not toolset.backend.attribution().has_authorships

    ranked = toolset.aggregate(by="organization", metric="paper_count", limit=10)
    assert [(r["name"], r["paper_count"]) for r in ranked.rows] == reference_ranking()
    assert not [e for e in ranked.subgraph_edges if e.get("kind") == "paper_affiliation"]

    people = toolset.aggregate(by="researcher", filters={"organization_id": ORG["alpha"]})
    assert any("outside co-authors included" in note for note in people.caveats)


@pytest.mark.parametrize("venue", ["AAAI 2023", "venue:aaai 2023", "aaai-2023"])
def test_a_venue_written_with_its_year_keeps_both_restrictions(toolset, venue):
    for filters in ({"venue": venue}, {"venue": venue, "year_min": 2023, "year_max": 2023}):
        ranked = toolset.aggregate(by="organization", filters=filters, limit=10)
        assert [(r["name"], r["paper_count"]) for r in ranked.rows] == reference_ranking(venue="aaai", years=range(2023, 2024))


def test_a_venue_year_that_contradicts_the_year_bounds_is_refused(toolset):
    with pytest.raises(UnsupportedRequest, match="Unknown venue"):
        toolset.aggregate(by="organization", filters={"venue": "AAAI 2023", "year_min": 2024, "year_max": 2024})


@pytest.mark.parametrize("misplaced", [
    {"filters": {"venue": ["AAAI"], "sort": "citations", "limit": 1}},
    {"venue": ["AAAI"], "sort": "citations", "limit": 1},
])
def test_an_argument_written_one_level_off_is_put_where_it_belongs(toolset, misplaced):
    result = ask(toolset, "Which AAAI paper is cited most?", decide(("papers", misplaced)))
    step = result["steps"][-1]
    assert step["status"] == "ok" and len(step["rows"]) == 1
    assert step["total_count"] == sum(1 for venue, *_ in PAPERS.values() if venue == "aaai")


def test_a_claim_that_nothing_was_found_is_rejected_when_rows_were(toolset):
    refusal = "The results contain no information about this."
    result = ask(toolset, "Which organization published most?", decide(RANK_ORGS), refusal, refusal)
    assert result["answer_source"] == "fallback"
    assert any("names none of their rows" in e for e in result["rejected_answer_errors"])


def test_a_linked_name_can_supply_the_id_without_a_lookup_step(toolset):
    result = ask(toolset, f"Which publications belong to {ORG_NAMES['alpha']}?",
                 decide(("papers", {"filters": {"organization_id": [ORG["alpha"]]}})))
    assert result["outcome"] == "answered"
    assert [step["tool"] for step in result["steps"]] == ["papers"]
    prompt = result["_llm"].decisions()[0]
    matches = json.loads(prompt.splitlines()[1])[0]["matches"]
    assert matches[0] == {"id": ORG["alpha"], "name": ORG_NAMES["alpha"], "type": "Organization"}


def test_single_word_links_distinguish_names_from_ordinary_words():
    from scientific_network.rag.linking import MentionIndex

    index = MentionIndex([{
        "id": "organization:care", "name": "Centre for Applied Reasoning and Evaluation", "label": "Organization",
    }, {"id": "dataset:rain", "name": "Rain", "label": "Dataset"}])
    assert index.search("Tell me about CARE")[0]["candidates"][0]["id"] == "organization:care"
    assert index.search("How much care is available?") == []
    assert index.search("Is there rain today?") == []
    assert index.search("Which projects use Rain?")[0]["candidates"][0]["id"] == "dataset:rain"


def test_typed_tool_arguments_use_closed_graph_ids_without_changing_the_decision_fields():
    import re
    from scientific_network.rag.agent import decision_schema

    schema = decision_schema(False)
    assert set(schema["required"]) == {"language", "question", "plan", "action", "calls", "then", "message", "answer_steps"}
    branches = {branch["properties"]["tool"]["const"]: branch["properties"]["args"]
                for branch in schema["properties"]["calls"]["items"]["anyOf"]}
    assert branches["series"]["additionalProperties"] is False
    assert branches["profile"]["required"] == ["entity_id"]
    ordinary, growth = branches["aggregate"]["anyOf"]
    assert "after_year" not in ordinary["properties"]
    assert "after_year" in growth["required"]
    assert set(growth["properties"]["metric"]["enum"]) == {"share_growth", "count_growth"}
    pattern = branches["series"]["properties"]["entity_ids"]["items"]["pattern"]
    assert re.fullmatch(pattern, "organization:synthetic") and re.fullmatch(pattern, "$step1.ids[0]")
    assert not re.fullmatch(pattern, "ordinarywords:synthetic")


def test_text_writer_drops_a_topic_absent_from_the_retrieved_excerpt(toolset):
    class Excerpts:
        def search(self, kind, vector, *, top_k):
            if kind != "abstract_chunk":
                return []
            return [{"text": "We evaluate graph neural networks for matching.",
                     "metadata": {"paper_id": pid(4)}}]

    result = ask(
        toolset, "What does the retrieved passage discuss?",
        decide(("search_text", {"query": "graph neural networks"})),
        "The passage identifies the topic Quantum Orchard Planning [step 1].",
        f"Study number 4 evaluates graph neural networks for matching [{pid(4)}].",
        vector_store=Excerpts(), embed_fn=lambda _: [1.0],
    )
    assert result["answer_source"] == "model"
    assert result["agent"]["writer_attempts"] == 2
    assert "Quantum Orchard Planning" not in result["answer"]
    assert all(row["type"] == "Paper" for row in result["steps"][0]["rows"])


def test_filtered_neighbor_count_uses_distinct_papers_after_repeated_support(tmp_path):
    fixture = graph()
    first, second = "researcher:openalex:A2", "researcher:openalex:A3"
    additions = [
        {**edge, "edge_id": f"repeat-{edge['edge_id']}"}
        for edge in fixture["edges"]
        if edge["relation"] == "AUTHORED" and edge["target_id"] == pid(3)
    ]
    fixture["edges"].extend(additions)
    fixture["edges"].append({
        "edge_id": "coauthors", "relation": "COAUTHORED_WITH", "source_id": first, "target_id": second,
        "evidence_ids": [], "properties": {"support_count": len(additions) * 2},
    })
    tools = RAGToolset(InMemoryGraphBackend(fixture), analysis_dir=tmp_path, rag_dir=tmp_path)
    result = tools.neighbors(first, predicates=["COAUTHORED_WITH"], filters={"year_min": 2023, "year_max": 2023})
    assert [(row["id"], row["support_count"]) for row in result.rows] == [(second, 1)]
    assert result.paper_ids == [pid(3)]


@pytest.fixture
def country_toolset():
    fixture = graph()
    countries = {"alpha": "CA", "beta": "JP", "gamma": "JP"}
    for node in fixture["nodes"]:
        for key, code in countries.items():
            if node["id"] == ORG[key]:
                node["properties"].update(country_code=code, sector="industry" if key == "beta" else "academia")
                node["name"] = "Shared Name"  # Identical names never merge affiliation observations.
    return RAGToolset(InMemoryGraphBackend(fixture))


def test_country_affiliations_rank_years_and_pair_without_merging(country_toolset):
    ca = reference_papers("alpha")
    jp = reference_papers("beta") | reference_papers("gamma")
    assert country_toolset.papers({"country": ["JP"]}).population_papers == len(jp)
    ranked = country_toolset.aggregate(by="country")
    assert {row["id"]: row["paper_count"] for row in ranked.rows} == {"CA": len(ca), "JP": len(jp)}
    trend = country_toolset.aggregate(by="country_year", filters={"country": ["JP"]})
    assert {row["year"]: row["paper_count"] for row in trend.rows} == {2021: 0, 2022: 0, 2023: 1, 2024: 3, 2025: 3}
    pairs = country_toolset.aggregate(by="country_pair")
    assert [(row["id"], row["paper_count"]) for row in pairs.rows] == [("CA+JP", len(ca & jp))]
    assert any("10 of 13,617 papers" in caveat and "lower bounds" in caveat for caveat in ranked.caveats)


def test_country_lookup_and_organization_filter_use_country_code(country_toolset):
    match = country_toolset.find("Organization", "Japanese")
    assert match.rows[0]["id"] == "country:JP"
    rows = country_toolset.aggregate(by="organization", filters={"country": ["JP"], "sector": ["industry"]}).rows
    assert [row["id"] for row in rows] == [ORG["beta"]]


def test_planner_uses_country_and_sector_options_directly(country_toolset):
    model = Scripted(decide(("aggregate", {"by": "country"})))
    result = run_ask("Which countries publish the most papers?", toolset=country_toolset, llm=model)
    assert model.calls[0]["schema"] == agent.decision_schema(False)
    assert model.calls[0]["system"] == agent.system_prompt()
    assert '"country":' in json.dumps(model.calls[0]["schema"])
    step, = result["steps"]
    assert step["args"]["by"] == "country"
    assert "Country counts are lower bounds." in result["answer"]


def test_country_and_sector_filters_reach_executed_aggregate(country_toolset):
    model = Scripted(decide(("aggregate", {
        "by": "organization", "filters": {"country": ["JP"], "sector": ["industry"]},
    })))
    result = run_ask("Rank Japanese companies by publications", toolset=country_toolset, llm=model)
    assert result["answer_steps"] == [1]
    assert result["steps"][0]["args"]["filters"] == {"country": ["JP"], "sector": ["industry"]}
    assert result["steps"][0]["rows"][0]["id"] == ORG["beta"]


def test_country_population_total_with_papers_tool(country_toolset):
    model = Scripted(decide(("papers", {
        "limit": 1, "filters": {"country": ["JP"], "year_min": 2024, "year_max": 2024},
    })))
    result = run_ask("How many 2024 papers have an affiliation in Japan?", toolset=country_toolset, llm=model)
    step, = result["steps"]
    assert step["tool"] == "papers"
    assert step["population_papers"] == 3


def test_country_rank_keeps_unknown_sector_affiliations(country_toolset):
    country_toolset.backend.nodes[ORG["gamma"]]["properties"].pop("sector")
    model = Scripted(decide(("aggregate", {"by": "organization", "filters": {"country": ["JP"]}})))
    result = run_ask("Rank the three organizations in Japan", toolset=country_toolset, llm=model)
    assert result["steps"][0]["args"]["filters"] == {"country": ["JP"]}
    assert {row["id"] for row in result["steps"][0]["rows"]} == {ORG["beta"], ORG["gamma"]}


def test_sector_filter_restricts_organization_rows_automatically(country_toolset):
    ranking = ("aggregate", {"by": "organization", "filters": {"sector": ["industry"]}})
    result = run_ask("Rank companies by their publications", toolset=country_toolset, llm=Scripted(decide(ranking)))
    assert ORG["alpha"] not in {row["id"] for row in result["steps"][0]["rows"]}
    assert ORG["beta"] in {row["id"] for row in result["steps"][0]["rows"]}
