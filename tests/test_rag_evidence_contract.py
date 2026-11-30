"""Tool results must show what their numbers mean (D047): one test per evidence or metric defect found.

The corpus and the independent reference counts are those of the acceptance suite.
"""

import json
from pathlib import Path

import pytest

from scientific_network.rag.tools import InMemoryGraphBackend, RAGToolset, UnsupportedRequest
from test_rag_ask_acceptance import GNN, ORG, RL, graph, pid, reference_papers

ADA = "researcher:openalex:A1"


@pytest.fixture()
def toolset(tmp_path: Path) -> RAGToolset:
    return RAGToolset(InMemoryGraphBackend(graph()), analysis_dir=tmp_path, rag_dir=tmp_path)


def roles(result):
    return {n["id"]: n["role"] for n in result.subgraph_nodes}


def test_an_affiliation_is_drawn_only_for_the_papers_that_listed_it(toolset):
    # Ada's only Beta-filtered papers are none: Ada listed Alpha and Gamma, never Beta.
    result = toolset.papers(filters={"organization_id": ORG["beta"]})
    links = [e for e in result.subgraph_edges if e["relation"] == "AFFILIATED_WITH"]
    assert links
    for edge in links:
        assert edge["kind"] == "paper_affiliation"
        assert set(edge["paper_ids"]) <= reference_papers("beta") if edge["target"] == ORG["beta"] else True
    assert not [e for e in links if e["source"] == ADA and e["target"] == ORG["beta"]]


def test_a_stored_collaboration_beside_a_filtered_count_claims_no_filtered_support(toolset):
    result = toolset.aggregate(by="organization", filters={"method_id": GNN}, limit=10)
    stored = [e for e in result.subgraph_edges if e["relation"] == "COLLABORATED_WITH"]
    assert all(e["support_count"] is None and e["scope"] == "whole_corpus" for e in stored)


def test_each_computed_link_counts_only_what_its_own_two_ends_share(toolset):
    # Either method may match, so an organization's total is not its count with each one.
    result = toolset.aggregate(by="organization", filters={"method_id": [GNN, RL]}, limit=10)
    keys = {v: k for k, v in ORG.items()}
    computed = [e for e in result.subgraph_edges if e.get("kind") == "computed" and e["source"] in keys]
    assert {e["target"] for e in computed} == {GNN, RL}
    for edge in computed:
        assert edge["support_count"] == len(reference_papers(keys[edge["source"]], method=edge["target"]))
    alpha = next(r for r in result.rows if r["id"] == ORG["alpha"])
    assert alpha["paper_count"] > max(e["support_count"] for e in computed if e["source"] == ORG["alpha"])


def test_a_count_under_two_restrictions_says_so_on_each_link(toolset):
    result = toolset.aggregate(by="researcher", filters={"organization_id": ORG["alpha"], "method_id": GNN})
    computed = [e for e in result.subgraph_edges if e.get("kind") == "computed"]
    assert computed and all(e["joint_with"] for e in computed)


def test_an_organization_scoped_share_counts_numerator_and_denominator_the_same_way(toolset):
    result = toolset.aggregate(by="researcher", metric="share", filters={"organization_id": ORG["alpha"]}, limit=10)
    total = len(reference_papers("alpha"))
    for row in result.rows:
        assert row["denominator"] == total
        assert row["share"] == pytest.approx(row["paper_count"] / total, abs=1e-6)
        assert row["share"] <= 1
    ada = next(r for r in result.rows if r["id"] == ADA)
    assert ada["paper_count"] == 4, "papers 1, 2, 4 and 5; not those Ada wrote while listing Gamma"


def test_a_count_increase_is_not_filtered_by_the_share(toolset):
    options = {"method_id": GNN, "after_year": 2022, "only_increased": True,
               "min_post_total_papers": 1, "min_post_subject_papers": 0}
    for metric in ("count_growth", "share_growth"):
        result = toolset.aggregate(by="organization", metric=metric, filters=dict(options), limit=10)
        key = result.metric
        assert all(r[key] > 0 for r in result.rows), metric
    by_count = toolset.aggregate(by="organization", metric="count_growth", filters=dict(options), limit=10)
    # Alpha's graph-network papers went from 1 to 2 while their share of Alpha's papers did not rise.
    alpha = next(r for r in by_count.rows if r["id"] == ORG["alpha"])
    assert alpha["post_subject_papers"] > alpha["pre_subject_papers"]
    assert alpha["share_delta"] <= 0


def test_citations_are_counted_for_the_whole_set_only_when_they_are_the_measure(toolset, monkeypatch):
    asked: list[int] = []
    real = toolset.backend.citation_counts
    monkeypatch.setattr(toolset.backend, "citation_counts", lambda ids: asked.append(len(ids)) or real(ids))
    every = len(toolset.backend.matching_paper_ids({}))
    toolset.aggregate(by="method", limit=1)
    assert asked and max(asked) < every, "only papers behind a listed row"
    asked.clear()
    toolset.aggregate(by="method", metric="citations", limit=1)
    assert asked and asked[0] == every


def _trend_files(directory: Path) -> None:
    (directory / "trends").mkdir(exist_ok=True)
    counts = {2021: 1, 2022: 8, 2023: 2, 2024: 3, 2025: 4}
    shares = {2021: 0.01, 2022: 0.50, 2023: 0.10, 2024: 0.20, 2025: 0.30}
    header = ["kind", "id", "name", "class", "total_papers", "base_window_papers", "recent_window_papers",
              "cagr_of_share_2021_2025", "slope_of_share", "slope_p_value",
              *[f"papers_{y}" for y in counts], *[f"share_{y}" for y in counts]]
    row = ["Method", GNN, "graph neural networks", "rising", sum(counts.values()), 9, 7, 1.34, 0.03, 0.05,
           *counts.values(), *shares.values()]
    (directory / "trends" / "trends-method.csv").write_text(
        ",".join(header) + "\n" + ",".join(map(str, row)) + "\n")


def test_a_restricted_period_changes_every_trend_measure(toolset, tmp_path):
    _trend_files(tmp_path)
    row = toolset.trend("graph neural networks", period=[2023, 2025]).rows[0]
    assert row["total_papers"] == 9
    assert row["share_change"] == pytest.approx(0.20)
    assert row["count_change"] == 2
    assert row["slope_of_share"] == pytest.approx(0.10)
    assert row["cagr_of_share"] == pytest.approx(3 ** 0.5 - 1, abs=1e-5)
    assert not row.get("class"), "the stored class describes all five years"
    assert list(row["share_by_year"]) == ["2023", "2024", "2025"]


def test_a_single_year_has_no_change(toolset, tmp_path):
    _trend_files(tmp_path)
    row = toolset.trend("graph neural networks", period=[2024, 2024]).rows[0]
    assert row["share_change"] is None and row["slope_of_share"] is None and row["cagr_of_share"] is None


def test_a_trend_has_evidence_papers_in_its_period(toolset, tmp_path):
    _trend_files(tmp_path)
    result = toolset.trend("graph neural networks", period=[2024, 2025])
    assert result.paper_ids and set(result.paper_ids) <= {
        p for p in toolset.backend.linked_paper_ids("method", [GNN]) if p.split(":")[2] in ("2024", "2025")}
    assert GNN in roles(result) and result.subgraph_edges


def test_a_community_report_comes_with_the_graph_behind_its_findings(toolset, tmp_path):
    (tmp_path / "community-reports.json").write_text(json.dumps({"reports": [{
        "community_id": "research:L1:0", "title": "Graphs", "summary": "Graph research.",
        "key_findings": [{"claim": "Graph networks are used.", "paper_ids": [pid(1), pid(4)]}],
    }]}))
    result = toolset.community_report("research:L1:0")
    assert result.rows[0] == {"claim": "Graph networks are used.", "paper_ids": [pid(1), pid(4)]}
    assert {pid(1), pid(4)} <= set(roles(result)) and result.subgraph_edges


def test_a_mixed_ranking_draws_each_entity_as_its_own_kind(toolset, tmp_path):
    (tmp_path / "ranking").mkdir()
    (tmp_path / "ranking" / "ranking-N4.json").write_text(json.dumps({"top_by_label": {
        "Organization": [{"id": ORG["alpha"], "name": "Alpha University", "pagerank": 0.4}],
        "Method": [{"id": GNN, "name": "graph neural networks", "pagerank": 0.6}],
    }}))
    result = toolset.rank("N4")
    assert [(r["id"], r["type"]) for r in result.rows] == [(GNN, "Method"), (ORG["alpha"], "Organization")]
    drawn = {n["id"]: n["label"] for n in result.subgraph_nodes}
    assert drawn[GNN] == "Method" and drawn[ORG["alpha"]] == "Organization"


@pytest.mark.parametrize("kwargs", [
    {"by": "organization"}, {"by": "researcher", "metric": "citations"},
    {"by": "organization", "metric": "share", "filters": {"method_id": RL}},
])
def test_every_ranked_node_names_its_own_metric_and_value(toolset, kwargs):
    result = toolset.aggregate(limit=3, **kwargs)
    ranked = [n for n in result.subgraph_nodes if n["role"] == "result"]
    assert ranked
    for node in ranked:
        row = next(r for r in result.rows if r["id"] == node["id"])
        assert node["metric"] == result.metric and node["metric_label"] == result.metric_label
        assert node["value"] == row[result.metric]


def test_a_first_year_that_leaves_nothing_before_the_split_is_read_as_the_split(toolset):
    options = {"method_id": GNN, "min_post_total_papers": 1, "min_post_subject_papers": 0}
    asked = toolset.aggregate(by="organization", metric="share_growth", filters={**options, "year_min": 2023})
    meant = toolset.aggregate(by="organization", metric="share_growth", filters={**options, "after_year": 2022})
    assert asked.rows and asked.rows == meant.rows
    assert asked.note.startswith("The filter year_min 2023 was read as the split year")
    assert "year_min" not in asked.args["filters"] and asked.args["filters"]["after_year"] == 2022
    # A different split stated outright is not overridden.
    with pytest.raises(UnsupportedRequest):
        toolset.aggregate(by="organization", metric="share_growth", filters={**options, "year_min": 2024, "after_year": 2022})
