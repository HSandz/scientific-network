"""qa-benchmark-v2 reference rules. Every graph here is invented; none of it is a measured result."""

import pytest

from scientific_network.evaluation import qa_benchmark_v2 as qb


def _graph():
    nodes = [{"id": f"paper:aaai:{y}:{n}", "label": "Paper", "name": f"P{y}{n}", "properties": {"year": y}}
             for y, n in [(2021, 1), (2022, 2), (2022, 3), (2023, 4)]]
    nodes += [{"id": "method:m1", "label": "Method", "name": "Alpha net", "properties": {}},
              {"id": "dataset:d1", "label": "Dataset", "name": "Data one", "properties": {}},
              {"id": "dataset:d2", "label": "Dataset", "name": "Data two", "properties": {}},
              {"id": "venue:aaai", "label": "Venue", "name": "AAAI", "properties": {}}]
    nodes += [{"id": f"organization:o{i}", "label": "Organization", "name": f"Org {i}", "properties": {}} for i in range(1, 8)]
    e = lambda rel, s, t, **p: {"relation": rel, "source_id": s, "target_id": t, "validation_status": "accepted", "properties": p}  # noqa: E731
    edges = [e("USES_METHOD", f"paper:aaai:{y}:{n}", "method:m1") for y, n in [(2021, 1), (2022, 2), (2022, 3), (2023, 4)]]
    edges += [e("USES_DATASET", "paper:aaai:2021:1", "dataset:d1"), e("USES_DATASET", "paper:aaai:2023:4", "dataset:d2"),
              e("USES_DATASET", "paper:aaai:2022:2", "dataset:d1")]
    edges += [e("PUBLISHED_IN", f"paper:aaai:{y}:{n}", "venue:aaai") for y, n in [(2021, 1), (2022, 2), (2022, 3), (2023, 4)]]
    edges += [e("COLLABORATED_WITH", "organization:o1", f"organization:o{i}", support_count=s) for i, s in [(2, 9), (3, 8), (4, 7), (5, 6), (6, 5), (7, 5)]]
    # organizations are credited only through affiliation triples of the paper
    triples = [("paper:aaai:2021:1", "organization:o2"), ("paper:aaai:2021:1", "organization:o3"),
               ("paper:aaai:2022:2", "organization:o2"), ("paper:aaai:2023:4", "organization:o4")]
    obs = [{"paper_id": p, "organization_id": o, "researcher_id": "researcher:x"} for p, o in triples]
    return {"nodes": nodes, "edges": edges, "affiliation_observations": obs, "graph_version": "invented"}


def test_references_follow_the_rules():
    g = qb.Graph(_graph())
    assert qb._t1c(g, "method:m1") is None  # four papers: below the minimum for a count question
    assert qb._t1g(g, "dataset:d1") is None  # two papers: too few for a first-year question
    assert qb._t2a(g, "method:m1") == [{"id": "dataset:d1", "name": "Data one"}, {"id": "dataset:d2", "name": "Data two"}]
    assert qb._t2h(g, "method:m1", "AAAI", 2022) is None  # no task edges: no question
    # fifth and sixth collaborators tie at 5, so no top-5 question exists
    assert qb._t1e(g, "organization:o1") is None


def test_organizations_are_credited_per_paper():
    g = qb.Graph(_graph())
    counts = qb._attributed(g, g.papers_linking("USES_METHOD", "method:m1"))
    assert counts == {"organization:o2": 2, "organization:o3": 1, "organization:o4": 1}
    assert qb._t3a(g, "method:m1") is None  # fewer than five credited organizations
    both = qb._t3d(g, "organization:o2", "method:m1")
    assert both == [{"id": "dataset:d1", "name": "Data one"}]  # only papers whose triples name o2
    assert qb._t3c(g, "organization:o1", "method:m1") == [{"id": f"organization:o{i}", "name": f"Org {i}"} for i in (2, 3, 4)]


def test_ranked_needs_a_strict_gap_after_the_last_place():
    g = qb.Graph(_graph())
    assert qb._ranked(g, {"organization:o2": 5, "organization:o3": 4, "organization:o4": 3}, 2)[0]["score"] == 5
    assert qb._ranked(g, {"organization:o2": 5, "organization:o3": 4, "organization:o4": 4}, 2) is None
    assert qb._ranked(g, {"organization:o2": 5}, 2) is None


def test_build_excludes_names_and_is_seeded():
    graph = _graph()
    a = qb.build(graph, set(), seed=1)
    b = qb.build(graph, set(), seed=1)
    assert a == b
    assert all(not r["reference_answer"] in (None, []) for r in a[1])
    none = qb.build(graph, {"alpha net"}, seed=1)
    assert not any("Alpha net" in q["text"] for q in none[0])
    with pytest.raises(KeyError):
        qb.Graph({"nodes": [], "edges": [{"relation": "X"}]})


def test_vague_extraction_artifacts_are_not_asked_about():
    assert qb._vague("our approach") and qb._vague("Proposed model") and not qb._vague("Graph Transformer")
