"""Network-core tests (rubric S3 "hạt nhân", D048). Every graph here is invented; none of it is a measured result."""

import random
from pathlib import Path
from types import SimpleNamespace

import igraph as ig
import networkx as nx
import pytest
import yaml

from scientific_network.analysis import cores, fx_cli

CONFIGS = Path(__file__).parents[1] / "configs"


def _named(g: ig.Graph, prefix: str = "v") -> ig.Graph:
    g.vs["id"] = [f"{prefix}{i}" for i in range(g.vcount())]
    return g


def test_core_profile_clique_with_periphery():
    # K5 on 0-4, a tail 4-5-6 and an isolated vertex 7: core numbers 4,4,4,4,4,1,1,0
    g = _named(ig.Graph.Full(5))
    g.add_vertices(3)
    g.add_edges([(4, 5), (5, 6)])
    coreness, profile = cores.core_profile(g)
    assert coreness == [4, 4, 4, 4, 4, 1, 1, 0]
    assert [p["k"] for p in profile] == [1, 2, 3, 4]
    assert profile[0] == {"k": 1, "nodes": 7, "edges": 12, "components": 1, "largest_component": 7}
    assert profile[-1] == {"k": 4, "nodes": 5, "edges": 10, "components": 1, "largest_component": 5}


def test_simple_merges_repeated_edges_and_keeps_support():
    g = _named(ig.Graph([(0, 1), (1, 0), (1, 2), (2, 2)]))
    g.es["support"] = [1, 2, 1, 5]
    g.es["weight"] = [0.5, 0.5, 1.0, 1.0]
    h = cores.simple(g)
    assert h.ecount() == 2 and h.vs["id"] == ["v0", "v1", "v2"]
    support = {tuple(sorted(e.tuple)): e["support"] for e in h.es}
    assert support == {(0, 1): 3, (1, 2): 1}
    assert h.coreness() == [1, 1, 1]  # a repeated pair counts once: distinct neighbours only


def test_strict_variant_keeps_only_repeated_collaboration():
    g = _named(ig.Graph.Full(4))
    g.es["support"] = [2, 1, 2, 2, 1, 2]  # edges of K4 in igraph order: 01 02 03 12 13 23
    h = cores.strict(g, 2)
    assert h.vcount() == 4
    assert sorted(tuple(sorted(e.tuple)) for e in h.es) == [(0, 1), (0, 3), (1, 2), (2, 3)]  # a 4-cycle
    assert max(h.coreness()) == 2
    with pytest.raises(ValueError):
        cores.strict(_named(ig.Graph.Full(3)), 2)


def test_innermost_core_flags_a_single_paper_clique():
    # two disjoint K4s: A (v0-v3) comes from one 4-author paper; B (v4-v7) from six two-author papers (repeated collaboration)
    g = _named(ig.Graph.Full(4) + ig.Graph.Full(4))
    papers = {"pA": ["v0", "v1", "v2", "v3"]}
    papers.update({f"pB{i}{j}": [f"v{i}", f"v{j}"] for i in range(4, 8) for j in range(i + 1, 8)})
    coreness = g.coreness()
    inner = cores.innermost_core(g, coreness, papers)
    assert inner["k_max"] == 3 and inner["nodes"] == 8 and len(inner["components"]) == 2
    by_first = {min(c["vertices"]): c for c in inner["components"]}
    assert by_first[0]["largest_single_item_share"] == 1.0 and by_first[0]["largest_single_item"] == "pA"
    assert by_first[4]["largest_single_item_share"] == 0.5 and by_first[4]["items_joining_two_or_more"] == 6
    assert cores.innermost_core(g, coreness)["components"][0]["largest_single_item_share"] is None


def test_rich_club_matches_networkx():
    random.seed(11)
    g = ig.Graph.Barabasi(300, 3)
    g.simplify()
    ours = cores.rich_club(g)
    theirs = nx.rich_club_coefficient(nx.Graph(g.get_edgelist()), normalized=False)
    for k, row in ours.items():
        assert row["phi"] == pytest.approx(theirs[k])
    assert set(ours) == {k for k in theirs if sum(1 for d in g.degree() if d > k) >= 2}


def test_normalized_rich_club_detects_a_planted_club_and_is_seeded():
    # 12 hubs fully connected to each other, each also linked to 15 private leaves; a ring links the leaves so the rewiring has room to move
    random.seed(5)
    g = ig.Graph.Full(12)
    leaf = 12
    for h in range(12):
        g.add_vertices(15)
        g.add_edges([(h, leaf + i) for i in range(15)])
        leaf += 15
    g.add_edges([(v, v + 1) for v in range(12, leaf - 1)])
    a = cores.normalized_rich_club(g, replicates=8, swaps_per_edge=10, seed=7, min_club_size=5)
    b = cores.normalized_rich_club(g, replicates=8, swaps_per_edge=10, seed=7, min_club_size=5)
    assert a == b
    assert a["degrees_with_rich_club"], a["rows"]
    top = [r for r in a["rows"] if r["club_nodes"] == 12]
    assert top and top[0]["phi"] == 1.0 and top[0]["exceeds_every_replicate"] and top[0]["rho"] > 1
    assert all(r["club_nodes"] >= 5 for r in a["rows"])


def test_normalized_rich_club_on_random_graph_is_rare():
    random.seed(9)
    er = ig.Graph.Erdos_Renyi(n=400, m=1600)
    result = cores.normalized_rich_club(er, replicates=10, swaps_per_edge=10, seed=3, min_club_size=10)
    assert result["rich_club_degrees_share"] is not None and result["rich_club_degrees_share"] < 0.5


def test_community_nuclei_and_overlap():
    # community 0: K4 (0-3) plus a pendant 4; community 1: a path 5-6-7; community 2: a single vertex 8
    g = ig.Graph.Full(4)
    g.add_vertices(5)
    g.add_edges([(3, 4), (5, 6), (6, 7)])
    coreness = g.coreness()
    membership = [0, 0, 0, 0, 0, 1, 1, 1, 2]
    pagerank = [0.1, 0.3, 0.2, 0.05, 0.01, 0.1, 0.2, 0.1, 0.0]
    rows = cores.community_nuclei(g, coreness, membership, pagerank, minimum_size=3, top_n=2)
    assert [r["community"] for r in rows] == [0, 1]
    assert rows[0] == {"community": 0, "size": 5, "nucleus_k": 3, "nucleus_size": 4, "mean_coreness": pytest.approx(13 / 5), "nucleus_top": [1, 2]}
    assert rows[1]["nucleus_k"] == 1 and rows[1]["nucleus_top"] == [6, 5]
    ov = cores.core_community_overlap(coreness, membership, 3)
    assert ov == {"k": 3, "core_nodes": 4, "communities_touched": 1, "largest_community_share": 1.0, "per_community": [{"community": 0, "members": 4}]}
    assert cores.core_community_overlap(coreness, membership, 9)["largest_community_share"] is None


def test_v3_config_copies_v2_except_input_and_cores():
    v2 = yaml.safe_load((CONFIGS / "analysis-final-exam-v2.yaml").read_text())
    v3 = yaml.safe_load((CONFIGS / "analysis-final-exam-v3.yaml").read_text())
    own = {"version", "status", "declared_at", "supersedes_for_app", "input", "cores", "changes"}
    assert set(v3) - set(v2) == {"cores"}
    assert {k: v for k, v in v2.items() if k not in own} == {k: v for k, v in v3.items() if k not in own}
    assert v3["input"]["graph_version"] == v2["input"]["graph_version"]
    assert v3["input"]["source_graph_sha256"] == v2["input"]["graph_sha256"]
    assert v3["changes"][: len(v2["changes"])] == v2["changes"]
    assert v3["cores"]["networks"] == ["N1", "N2"] and v3["cores"]["rich_club"]["replicates"] == 20


@pytest.mark.parametrize("config, expect_cores", [("analysis-final-exam-v2.yaml", False), ("analysis-final-exam-v3.yaml", True)])
def test_all_runs_cores_only_when_the_config_declares_it(monkeypatch, tmp_path, config, expect_cores):
    ran = []

    class FakeContext:
        def __init__(self, args):
            self.cfg = yaml.safe_load(args.config.read_text())
            self.out = args.output
            self.metadata = {"stages": {}}
            self.inputs = SimpleNamespace(graph_version="g", graph_sha256="h")

        def log(self, _):
            pass

    monkeypatch.setattr(fx_cli, "Context", FakeContext)
    metadata_present_at_report = []

    def record(ctx, s):
        ran.append(s)
        if s == "report":
            metadata_present_at_report.append((tmp_path / "run-metadata.json").exists())
        return {}

    for stage in ("sanity", "smallworld", "ranking", "communities", "cores", "trends", "report"):
        monkeypatch.setattr(fx_cli, f"stage_{stage}", lambda ctx, s=stage: record(ctx, s))
    args = SimpleNamespace(config=CONFIGS / config, output=tmp_path, stage="all")
    fx_cli.run_final_analysis(args)
    assert ("cores" in ran) is expect_cores
    # the report stage reads run-metadata.json, so an all-stage run into an empty folder must have written it by then
    assert metadata_present_at_report == [True]
    assert ran[:4] == ["sanity", "smallworld", "ranking", "communities"] and ran[-2:] == ["trends", "report"]
    if not expect_cores:
        with pytest.raises(SystemExit):
            fx_cli.run_final_analysis(SimpleNamespace(config=CONFIGS / config, output=tmp_path, stage="cores"))


def test_peak_rss_unit_follows_the_platform(monkeypatch):
    import resource
    monkeypatch.setattr(resource, "getrusage", lambda _who: SimpleNamespace(ru_maxrss=3 * 1024 * 1024 * 1024))  # bytes on macOS, kilobytes on Linux
    assert fx_cli._peak_rss_mb("darwin") == 3072
    assert fx_cli._peak_rss_mb("linux") == 3 * 1024 * 1024 * 1024 // 1024
