"""Offline & mocked tests for Phase 5 Research Trend Navigator API endpoints."""

from dataclasses import replace
import gzip
import json
from pathlib import Path
import sys

from fastapi.testclient import TestClient
import pytest

APP_DIR = Path(__file__).resolve().parents[2]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from backend.config import load_settings  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.repositories.artifact_store import ArtifactStore  # noqa: E402
from backend.services import navigator_service  # noqa: E402
from backend.tests.test_unit import FakeNeo4jRepository  # noqa: E402
from scientific_network.rag.llm import LLMError, LLMResult  # noqa: E402


@pytest.fixture()
def nav_client(tmp_path: Path, monkeypatch) -> TestClient:
    rag_dir = tmp_path / "rag-v1"
    rag_dir.mkdir(parents=True)
    (rag_dir / "research-communities.json").write_text(
        json.dumps(
            {
                "communities": {
                    "research:L1:1": {
                        "community_id": "research:L1:1",
                        "network": "research",
                        "level": 1,
                        "parent_id": None,
                        "size": 12,
                        "paper_count": 40,
                        "papers_by_year": {"2021": 5, "2025": 15},
                        "members": [
                            {"id": "method:Q3621696", "label": "Method", "name": "Large Language Models (LLMs)", "papers": 40}
                        ],
                        "top_entities": [{"id": "method:Q3621696", "label": "Method", "name": "Large Language Models (LLMs)", "papers": 40}],
                        "top_papers": [{"id": "paper:aaai:2024:1", "title": "Sample Paper", "year": 2024, "in_corpus_citations": 5}],
                        "top_organizations": [{"id": "organization:I19820366", "name": "Chinese Academy of Sciences", "papers": 10}],
                        "children": [],
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    (rag_dir / "community-reports.json").write_text(
        json.dumps(
            {
                "reports": [
                    {
                        "community_id": "research:L1:1",
                        "network": "research",
                        "level": 1,
                        "size": 12,
                        "paper_count": 40,
                        "title": "LLM Reasoning Cluster",
                        "summary": "Large Language Models cluster summary.",
                        "key_findings": [{"claim": "Covers 40 papers.", "paper_ids": ["paper:aaai:2024:1"]}],
                        "centrality_rating": 8,
                        "ai_generated_label": "AI-generated from graph data",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    (rag_dir / "entity-descriptions.json").write_text(
        json.dumps(
            {
                "descriptions": [
                    {
                        "id": "method:Q3621696",
                        "label": "Method",
                        "name": "Large Language Models (LLMs)",
                        "description": "Transformer-based foundation language models.",
                        "source_kind": "wikipedia",
                        "provenance_label": "Wikipedia (rev 1)",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    (rag_dir / "demo-cache.json").write_text(
        json.dumps(
            {
                "generated_at": "2026-11-25T00:00:00+00:00",
                "demos": [
                    {
                        "demo_id": "demo-01-worked-example",
                        "mode": "auto",
                        "question": "Which organizations collaborating with Tsinghua University increased their share of large-language-model papers after 2022?",
                        "latency_seconds": 1.2,
                        "result": {
                            "mode": "local_multihop",
                            "answer": "Example Partner increased share from 0.1 to 0.5 [paper:aaai:2024:1].",
                            "plan": [{"tool": "find", "args": {"type": "Organization", "text": "Tsinghua University"}}],
                            "steps": [
                                {
                                    "tool": "find",
                                    "rows": [{"id": "organization:I99065089", "name": "Tsinghua University"}],
                                    "evidence_ids": ["organization:I99065089"],
                                }
                            ],
                            "subgraph": {"nodes": [{"id": "organization:I99065089", "label": "Organization", "name": "Tsinghua University"}], "edges": []},
                            "citations": ["paper:aaai:2024:1"],
                            "faithfulness": {"passed": True, "errors": []},
                            "linked": {},
                            "ambiguous": [],
                            "ai_generated_label": "AI-generated from graph data",
                        },
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    cfg = replace(load_settings(), rag_reports_dir=rag_dir, rag_vectors_sqlite=tmp_path / "absent.sqlite")
    store = ArtifactStore(
        summary_path=cfg.summary_artifact_path,
        analysis_path=cfg.analysis_artifact_path,
        network_views_path=cfg.network_views_path,
        audit_results_path=cfg.audit_results_path,
        graph_artifact_path=Path("/nonexistent/graph.json"),
    )
    app = create_app(cfg, repo=FakeNeo4jRepository(), store=store, background_warmup=False)
    return TestClient(app)


def test_trends_subjects_and_aliases(nav_client: TestClient):
    res = nav_client.get("/api/trends", params={"kind": "Topic", "period": "2021-2025"})
    assert res.status_code == 200
    data = res.json()
    assert "descriptive" in data["classification_note"].lower()
    assert data["period"] == "2021-2025"
    assert len(data["items"]) > 0
    assert len(data["heatmap"]) > 0

    subj_search = nav_client.get("/api/subjects", params={"q": "node classification"})
    assert subj_search.status_code == 200
    s_items = subj_search.json()["items"]
    assert len(s_items) >= 1

    det = nav_client.get("/api/subjects/topic:representation-learning")
    assert det.status_code == 200
    d = det.json()
    assert d["ppr_primary_rank_by"] == "lift"
    assert d["ppr_source"] == "precomputed"
    assert "analysis-final-exam-v2" in (d.get("ppr_method_note") or "")
    assert len(d["top_organizations"]) > 0
    assert "lift" in d["top_organizations"][0]

    # Subject outside precomputed top-30 falls back to on-demand PPR or RCA
    det_od = nav_client.get("/api/subjects/method:Q50818671")
    assert det_od.status_code == 200
    d_od = det_od.json()
    assert d_od["ppr_source"] in {"on_demand", "rca_fallback"}
    assert d_od["ppr_method_note"]
    assert len(d_od["top_organizations"]) > 0


def test_groups_communities_network_science_and_about(nav_client: TestClient):
    grp = nav_client.get("/api/groups", params={"limit": 10})
    assert grp.status_code == 200
    gd = grp.json()
    assert "State Council" in gd["government_exclusion_note"]
    assert len(gd["organizations"]) == 10
    assert gd["org_anchored_communities"][0]["size_tier"] in {"large", "standard"}

    gdet = nav_client.get("/api/groups/organization:I19820366")
    assert gdet.status_code == 200
    assert gdet.json()["profile"]["name"] == "Chinese Academy of Sciences"

    comm = nav_client.get("/api/communities", params={"source": "research_L1"})
    assert comm.status_code == 200
    cd = comm.json()
    assert len(cd["supernodes"]) == 1
    assert cd["supernodes"][0]["ai_generated_label"] == "AI-generated from graph data"

    members = nav_client.get("/api/communities/research:L1:1/members")
    assert members.status_code == 200
    assert members.json()["total"] == 12 or members.json()["members"][0]["id"] == "method:Q3621696"

    ns = nav_client.get("/api/network-science")
    assert ns.status_code == 200
    nsd = ns.json()
    assert nsd["smallworld"]["networks"]["N1"]["decision"]["small_world_holds"] is True
    assert nsd["ranking"]["N3"]["sparsity_note"]
    assert "igraph average local clustering" in nsd["clustering_definition"]

    ab = nav_client.get("/api/about-data")
    assert ab.status_code == 200
    abd = ab.json()
    assert abd["versions"]["v5_enriched"] == "enriched-cb371912e308"
    assert "not human annotations" in abd["ai_assessment_disclosure"].lower()


def test_node360_explorer_enriched_and_ask_cache_and_sse(nav_client: TestClient):
    n360 = nav_client.get("/api/node360/researcher:openalex:A5017743551")
    assert n360.status_code == 200
    assert n360.json()["name"] == "Bo An"

    sch = nav_client.get("/api/explorer-enriched/schema")
    assert sch.status_code == 200
    assert "Method" in sch.json()["labels"]
    assert len(sch.json()["predicates"]) == 18

    demos = nav_client.get("/api/ask/demos")
    assert demos.status_code == 200
    assert len(demos.json()["demos"]) == 7

    q = "Which organizations collaborating with Tsinghua University increased their share of large-language-model papers after 2022?"
    ask_json = nav_client.post("/api/ask", json={"question": q, "mode": "auto", "stream": False, "use_cache": True})
    assert ask_json.status_code == 200
    body = ask_json.json()
    assert body["from_cache"] is True
    assert body["faithfulness"]["passed"] is True
    # 2026-11-26 evidence labelling: a legacy cached paper-ID list is relabelled from the trace. The
    # share claim is an aggregate and its paper is not a row of any step, so it is not a citation.
    assert body["evidence_labelling"] == "evidence-labels-v1"
    assert body["citations"] == []
    assert "paper:aaai:2024:1" not in body["answer"]
    assert isinstance(body["result_papers"], list)

    ask_sse = nav_client.post("/api/ask", json={"question": q, "mode": "auto", "stream": True, "use_cache": True})
    assert ask_sse.status_code == 200
    assert "text/event-stream" in ask_sse.headers["content-type"]
    assert "event: final" in ask_sse.text
    assert '"result_papers"' in ask_sse.text and '"evidence_labelling"' in ask_sse.text

    # Guardrails: /api/paths still enforces 4096 byte limit, /api/ask allows up to 16384
    assert nav_client.post("/api/paths", content=b"x" * 4097).status_code == 413
    assert nav_client.post("/api/ask", content=b"x" * 16385).status_code == 413


def test_hosted_llm_env_config_and_graceful_fallback(tmp_path: Path, monkeypatch, nav_client: TestClient):
    monkeypatch.setenv("EXPLORER_LLM_BASE_URL", "https://openrouter.example.invalid/v1")
    monkeypatch.setenv("EXPLORER_LLM_MODEL", "qwen/qwen3.5-9b")
    monkeypatch.setenv("EXPLORER_LLM_PROVIDER", "openrouter")
    monkeypatch.setenv("EXPLORER_LLM_API_KEY_ENV", "TEST_HOSTED_LLM_SECRET")
    monkeypatch.delenv("TEST_HOSTED_LLM_SECRET", raising=False)

    svc = nav_client.app.state.navigator_service if hasattr(nav_client.app.state, "navigator_service") else None
    rag_dir = svc.rag_dir if svc is not None else Path("reports/final-exam/rag-v1")
    cfg = replace(
        load_settings(),
        rag_reports_dir=rag_dir,
        rag_vectors_sqlite=tmp_path / "absent.sqlite",
    )
    store = ArtifactStore(
        summary_path=cfg.summary_artifact_path,
        analysis_path=cfg.analysis_artifact_path,
        network_views_path=cfg.network_views_path,
        audit_results_path=cfg.audit_results_path,
        graph_artifact_path=Path("/nonexistent/graph.json"),
    )
    hosted_client = TestClient(create_app(cfg, repo=FakeNeo4jRepository(), store=store, background_warmup=False))

    about = hosted_client.get("/api/about-data").json()
    assert about["runtime_model"]["model_id"] == "qwen/qwen3.5-9b"
    assert about["runtime_model"]["provider"] == "openrouter"
    assert "TEST_HOSTED_LLM_SECRET" not in json.dumps(about)

    # 1. Scripted demo prompt falls back cleanly to cached trace when API key is missing
    demo_q = "Which organizations collaborating with Tsinghua University increased their share of large-language-model papers after 2022?"
    r_demo = hosted_client.post("/api/ask", json={"question": demo_q, "mode": "auto", "stream": False, "use_cache": False})
    assert r_demo.status_code == 200
    d_body = r_demo.json()
    assert d_body["from_cache"] is True
    assert d_body["fallback_reason"] == "llm_unavailable_served_cached_demo"

    # 2. Custom uncached prompt returns structured non-500 llm_unavailable payload (JSON & SSE)
    r_custom = hosted_client.post("/api/ask", json={"question": "Custom offline test query?", "mode": "auto", "stream": False, "use_cache": False})
    assert r_custom.status_code == 200
    c_body = r_custom.json()
    assert c_body["status"] == "llm_unavailable"
    assert len(c_body["fallback_available_demos"]) == 7

    r_sse = hosted_client.post("/api/ask", json={"question": "Custom offline test query?", "mode": "auto", "stream": True, "use_cache": False})
    assert r_sse.status_code == 200
    assert "llm_unavailable" in r_sse.text


def test_warmup_handles_unreachable_llm_and_mode_aware_health(tmp_path: Path, monkeypatch):
    from backend.config import (
        EXPECTED_ENRICHED_EDGES_BY_RELATION,
        EXPECTED_ENRICHED_GRAPH_VERSION,
        EXPECTED_ENRICHED_NODES_BY_LABEL,
        EXPECTED_GRAPH_VERSION,
    )
    from backend.repositories.neo4j_repo import Neo4jRepository

    # 1. warmup() tolerates unreachable LLM endpoint without raising
    cfg = replace(
        load_settings(),
        rag_vectors_sqlite=tmp_path / "absent.sqlite",
        llm_base_url="http://127.0.0.1:9/v1",
    )
    store = ArtifactStore(
        summary_path=cfg.summary_artifact_path,
        analysis_path=cfg.analysis_artifact_path,
        network_views_path=cfg.network_views_path,
        audit_results_path=cfg.audit_results_path,
        graph_artifact_path=Path("/nonexistent/graph.json"),
    )
    app = create_app(cfg, repo=FakeNeo4jRepository(), store=store, background_warmup=False)
    warm_info = app.state.navigator_service.warmup()
    assert warm_info["artifacts"] is True
    assert str(warm_info["llm"]).startswith("unavailable:")
    app.state.navigator_service.close()

    # 2. Enriched mode /api/health reports "ok" with RAG index nodes counted separately
    enriched_cfg = replace(load_settings(), neo4j_uri="bolt://127.0.0.1:7690")
    enriched_repo = Neo4jRepository(enriched_cfg)

    def _fake_enriched_run_read(cypher: str, params=None):
        if "labels(n)[0]" in cypher:
            rows = [{"label": k, "count": v} for k, v in EXPECTED_ENRICHED_NODES_BY_LABEL.items()]
            rows += [{"label": "RagChunk", "count": 12000}, {"label": "RagEntityDesc", "count": 4316}, {"label": "RagReport", "count": 228}]
            return rows
        if "type(r)" in cypher:
            return [{"relation": k, "count": v} for k, v in EXPECTED_ENRICHED_EDGES_BY_RELATION.items()]
        if ":Venue" in cypher:
            return [{"versions": [EXPECTED_GRAPH_VERSION]}]
        if ":Method" in cypher:
            return [{"versions": [EXPECTED_ENRICHED_GRAPH_VERSION]}]
        return []

    monkeypatch.setattr(enriched_repo, "run_read", _fake_enriched_run_read)
    enriched_app = create_app(enriched_cfg, repo=enriched_repo, store=store, background_warmup=False)
    with TestClient(enriched_app) as client:
        h = client.get("/api/health").json()
        assert h["status"] == "ok"
        assert h["graph_mode"] == "enriched"
        assert h["database_verified"] is True
        assert h["expected_graph_version"] == EXPECTED_ENRICHED_GRAPH_VERSION
        assert h["observed_graph_versions"] == [EXPECTED_ENRICHED_GRAPH_VERSION]
        assert h["total_nodes"] == 50144
        assert h["total_edges"] == 242048
        assert h["rag_index_total_nodes"] == 16544
        assert h["rag_index_nodes"]["RagChunk"] == 12000


def test_papers_lookup_returns_titles_not_ids(nav_client: TestClient):
    """Batch paper metadata for the Ask Papers tab and footnotes (WORK-2026-11-26-003)."""
    res = nav_client.get("/api/papers", params=[("id", "paper:aaai:2021:17325"), ("id", "paper:aaai:2099:0"), ("id", "not-a-paper")])
    assert res.status_code == 200
    papers = res.json()["papers"]
    assert set(papers) == {"paper:aaai:2021:17325"}
    p = papers["paper:aaai:2021:17325"]
    assert p["title"] and p["venue"] == "AAAI"
    assert isinstance(p["authors"], list)
    assert nav_client.get("/api/papers").json() == {"papers": {}}
    too_many = [("id", f"paper:aaai:2024:{i}") for i in range(61)]
    assert nav_client.get("/api/papers", params=too_many).status_code == 422


def test_pulse_strip_leaders_and_small_world(nav_client: TestClient):
    """Pulse home payload (WORK-2026-11-26-003): momentum bands, minimum evidence, no ids needed."""
    res = nav_client.get("/api/pulse")
    assert res.status_code == 200
    body = res.json()
    strip = body["strip"]
    assert 1 <= len(strip) <= 12
    classes = [s["class"] for s in strip]
    # Heating rows first, then stable, then cooling.
    order = {"emerging": 0, "rising": 0, "stable": 1, "declining": 2}
    assert [order[c] for c in classes] == sorted(order[c] for c in classes)
    for s in strip:
        assert len(s["share"]) == 5 and len(s["papers"]) == 5
        assert s["total_papers"] >= body["thresholds"]["min_subject_papers"]
        assert -1.0 <= s["t"] <= 1.0
    for lead in body["leaders"]:
        for org in lead["organizations"]:
            assert org["subject_papers"] >= body["thresholds"]["min_org_papers"]
            assert org["name"] and not org["name"].startswith("organization:")
    assert set(body["year_totals"]) == {"2021", "2022", "2023", "2024", "2025"}
    assert "holds" in body["smallworld"]


def test_subject_detail_ranks_groups_with_minimum_evidence(nav_client: TestClient):
    """Leading groups use the same rule as Pulse; researchers below the minimum are not ranked."""
    pulse = nav_client.get("/api/pulse").json()
    lead = next(l for l in pulse["leaders"] if l["organizations"])
    body = nav_client.get(f"/api/subjects/{lead['id']}").json()
    assert body["leading_groups"][: len(lead["organizations"])] == lead["organizations"]
    assert all(g["subject_papers"] >= body["min_org_papers"] for g in body["leading_groups"])
    listed = nav_client.get("/api/subjects", params={"limit": 5}).json()["items"]
    assert all(isinstance(x["shares"], list) for x in listed)
    ev = body["researcher_evidence"]
    if ev is not None:  # exact counts need the live graph
        assert all(r["subject_papers"] >= ev["min_papers"] for r in ev["ranked"])
        assert all(r["subject_papers"] <= ev["max_papers"] for r in ev["ranked"])
        for rows in body["co_mentions"].values():
            assert all(x["co_papers"] >= 2 and x["id"] != lead["id"] for x in rows)


def test_research_community_detail_adds_paper_count_and_people(nav_client: TestClient):
    """Map side panel: paper count for sizing, people only at the minimum evidence."""
    body = nav_client.get("/api/communities/research:L1:1").json()
    assert body["paper_count"] == 40
    assert body["top_people"] is None or all(x["papers"] >= 5 for x in body["top_people"])


def test_organization_papers_come_only_from_affiliation_triples(tmp_path: Path):
    """An author's other papers must not be credited to an organization; without the index the
    API returns nothing instead of falling back to the researcher-level edge."""
    from backend.scripts.build_affiliation_index import build
    from backend.services.navigator_service import NavigatorService

    graph = tmp_path / "graph.json"
    graph.write_text(
        json.dumps(
            {
                "graph_version": "synthetic",
                "affiliation_observations": [
                    {"researcher_id": "r:1", "paper_id": "paper:a", "organization_id": "org:x"},
                    {"researcher_id": "r:2", "paper_id": "paper:a", "organization_id": "org:x"},
                    {"researcher_id": "r:1", "paper_id": "paper:b", "organization_id": "org:y"},
                ],
            }
        ),
        encoding="utf-8",
    )
    assert build(graph)["organizations"] == {"org:x": ["paper:a"], "org:y": ["paper:b"]}

    out = tmp_path / "index.json.gz"
    with gzip.open(out, "wt", encoding="utf-8") as handle:
        json.dump(build(graph), handle)
    service = NavigatorService.__new__(NavigatorService)
    service.settings = replace(load_settings(), affiliation_index_path=out)
    assert service._organization_papers("org:x") == ["paper:a"]
    assert service._organization_papers("org:unknown") == []
    missing = NavigatorService.__new__(NavigatorService)
    missing.settings = replace(load_settings(), affiliation_index_path=tmp_path / "absent.gz")
    assert missing._organization_papers("org:x") is None


def test_uncomputed_metrics_stay_empty_and_computed_zero_stays_zero(tmp_path: Path) -> None:
    """Invented analysis: only the citation network computes PageRank; betweenness 0 is a result."""
    analysis = tmp_path / "analysis.json"
    scores = {"degree_strength": {"organization:test:a": 2.5}, "betweenness": {"organization:test:a": 0.0}, "pagerank": {}}
    citations = {"degree_strength": {"paper:test:a": 1.0}, "betweenness": {}, "pagerank": {"paper:test:a": 0.25}}
    analysis.write_text(
        json.dumps({"projections": {"organization_collaboration": {"centrality_scores": scores}, "core_citations": {"centrality_scores": citations}}}),
        encoding="utf-8",
    )
    missing = tmp_path / "missing.json"
    store = ArtifactStore(summary_path=missing, analysis_path=analysis, network_views_path=missing, audit_results_path=missing, graph_artifact_path=missing)
    org = store.get_node_metrics("organization:test:a")
    assert (org["degree_strength"], org["betweenness"], org["pagerank"]) == (2.5, 0.0, None)
    paper = store.get_node_metrics("paper:test:a")
    assert (paper["pagerank"], paper["betweenness"]) == (0.25, None)


def test_node_cluster_agrees_with_the_communities_tab(nav_client: TestClient) -> None:
    """A node with no cluster, or of a kind the tab does not cluster, gets none."""
    for node_id in ("method:Q3621696", "organization:test:nowhere"):
        body = nav_client.get(f"/api/communities/of/{node_id}").json()
        assert body == {"node_id": node_id, "cluster": None}
    # From the committed membership files: the cluster found is one that lists the node.
    org = "organization:I4210145761"
    cluster = nav_client.get(f"/api/communities/of/{org}").json()["cluster"]
    assert cluster["community_id"].startswith("N2:")
    listed: set[str] = set()
    for offset in range(0, cluster["size"], 200):
        page = nav_client.get(f"/api/communities/{cluster['community_id']}/members", params={"limit": 200, "offset": offset}).json()
        listed.update(m["id"] for m in page["members"])
    assert org in listed


def test_openrouter_production_model_is_disclosed_without_relabelling_frozen_eval(nav_client: TestClient, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("EXPLORER_LLM_PROVIDER_ORDER", "primeintellect/flex")
    monkeypatch.setenv("EXPLORER_LLM_SERVICE_TIER", "flex")
    routing = load_settings()
    service = nav_client.app.state.navigator_service
    service.settings = replace(
        service.settings, llm_base_url="https://openrouter.ai/api/v1",
        llm_model="qwen/qwen3.5-9b", llm_provider="openrouter",
        llm_api_key_env="OPENROUTER_API_KEY",
        llm_provider_order=routing.llm_provider_order,
        llm_service_tier=routing.llm_service_tier,
    )
    about = nav_client.get("/api/about-data").json()
    assert about["runtime_model"]["model_id"] == "qwen/qwen3.5-9b"
    assert "exceeds the course 9B limit" in about["runtime_model"]["production_exception"]
    assert "not evaluations of this hosted runtime" in about["runtime_model"]["production_exception"]
    body = service._get_llm()._body([], None, "", None)
    assert body["reasoning"] == {"effort": "none"}
    assert body["provider"] == {"order": ["primeintellect/flex"], "allow_fallbacks": False}
    assert body["service_tier"] == "flex"
    thinking = service._get_llm(thinking=True)._body([], None, "", 600)
    assert thinking["reasoning"] == {"max_tokens": 1024} and thinking["max_tokens"] == 600 + 1024
    assert thinking["chat_template_kwargs"] == {"enable_thinking": True}
    assert thinking["provider"] == body["provider"] and thinking["service_tier"] == "flex"
    assert service._get_llm()._body([], None, "", None) == body, "the normal client is unchanged"


@pytest.mark.parametrize("override", [
    {"llm_model": "qwen/qwen3.5-4b"},
    {"llm_provider_order": "another-provider"},
    {"llm_service_tier": "default"},
])
def test_openrouter_rejects_an_unapproved_route_before_calling(nav_client: TestClient, override):
    service = nav_client.app.state.navigator_service
    service.settings = replace(service.settings, llm_provider="openrouter", llm_model="qwen/qwen3.5-9b")
    service.settings = replace(service.settings, **override)
    with pytest.raises(LLMError, match="requires Qwen3.5-9B on Prime Intellect flex"):
        service._get_llm()


def test_local_model_ignores_hosted_routing(nav_client: TestClient):
    service = nav_client.app.state.navigator_service
    service.settings = replace(
        service.settings, llm_provider="local-llama.cpp", llm_api_key_env=None,
        llm_provider_order="primeintellect/flex", llm_service_tier="flex",
    )
    assert service._get_llm().config.extra_body == {}


class _ScriptedLLM:
    """Replies in order; every call costs 110 tokens."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls: list[str] = []

    def complete(self, **kwargs):
        self.calls.append(kwargs["prompt_version"])
        value = self.replies.pop(0)
        return LLMResult(str(value), value if isinstance(value, dict) else None, 100, 10, "stop", False, 1, "in", "out")


def _events(text: str) -> list[tuple[str, dict]]:
    blocks = [b.split("\n", 1) for b in text.strip().split("\n\n")]
    return [(name.removeprefix("event: "), json.loads(data.removeprefix("data: "))) for name, data in blocks]


@pytest.fixture()
def pipeline(nav_client: TestClient, monkeypatch):
    """Stands in for the agent loop and records what reaches it. It makes two model calls."""
    asked: list[tuple[str, list]] = []

    def fake_stream_ask(question, *, llm, history, **_kwargs):
        asked.append((question, history))
        llm.complete(prompt_version="ask-agent-v1", system="s", user="u")
        yield {"event": "stage", "data": {"stage": "parsing", "mode": "auto"}}
        if history:
            yield {"event": "understood", "data": {"question": f"{question} (read with the conversation)"}}
        llm.complete(prompt_version="ask-answer-v1", system="s", user="u")
        yield {"event": "done", "data": {"status": "ok", "question": question, "mode": "multi_hop", "answer": "An answer.", "steps": [], "faithfulness_passed": True, "faithfulness_errors": []}}

    service = nav_client.app.state.navigator_service
    monkeypatch.setattr(navigator_service, "stream_ask", fake_stream_ask)
    monkeypatch.setattr(service, "_get_toolset", lambda: None)
    monkeypatch.setattr(service, "_get_vector_store", lambda: None)
    monkeypatch.setattr(service, "_get_embed_fn", lambda: None)

    def use(*replies) -> _ScriptedLLM:
        service._injected_llm = _ScriptedLLM(*replies)
        service._llm_client = None
        return service._injected_llm

    return use, asked


def test_a_message_makes_no_call_outside_the_agent_loop(nav_client: TestClient, pipeline):
    use, asked = pipeline
    llm = use("x", "x")
    events = _events(nav_client.post("/api/ask", json={"question": "Who is Bo An?"}).text)
    assert llm.calls == ["ask-agent-v1", "ask-answer-v1"]
    assert asked == [("Who is Bo An?", [])]
    assert [name for name, _ in events] == ["usage", "status", "usage", "final"]
    assert events[-1][1]["usage"]["question_tokens"] == 220


def test_thinking_is_off_unless_asked_for_and_skips_recordings(nav_client: TestClient, pipeline, monkeypatch):
    use, asked = pipeline
    use("x", "x", "x", "x")
    service = nav_client.app.state.navigator_service
    chosen: list[bool] = []
    monkeypatch.setattr(service, "_get_llm", lambda thinking=False: chosen.append(thinking) or service._injected_llm)
    monkeypatch.setattr(service, "_lookup_cached_demo", lambda question: pytest.fail("a recording was made without thinking"))
    nav_client.post("/api/ask", json={"question": "Who is Bo An?"})
    nav_client.post("/api/ask", json={"question": "Who is Bo An?", "thinking": True, "use_cache": True, "stream": False})
    assert chosen == [False, True] and len(asked) == 2


def test_follow_up_reaches_the_loop_with_its_history(nav_client: TestClient, pipeline):
    use, asked = pipeline
    use("x", "x")
    history = [{
        "question": "Which organizations published the most papers on federated learning in 2024?",
        "results": ["Zhejiang University"],
        "calls": [{"tool": "aggregate", "args": {"by": "organization", "filters": {"year_min": 2024, "year_max": 2024}}}],
    }]
    events = _events(nav_client.post("/api/ask", json={"question": "what about 2023?", "history": history}).text)
    (question, passed), = asked
    assert question == "what about 2023?", "the message is not rewritten before the loop reads it"
    assert passed[0]["question"] == history[0]["question"] and passed[0]["calls"] == history[0]["calls"]
    read_as = "what about 2023? (read with the conversation)"
    assert dict(events)["understood"]["read_as"] == read_as and dict(events)["final"]["read_as"] == read_as
    # Usage is reported as the calls happen, not only at the end.
    assert [d["question_tokens"] for n, d in events if n == "usage"] == [110, 220]


def test_conversation_token_limit(nav_client: TestClient, pipeline):
    use, asked = pipeline
    limits = nav_client.get("/api/ask/demos").json()["limits"]
    assert limits == {"token_limit": 50_000, "token_reserve": 20_000}
    llm = use()
    events = _events(nav_client.post("/api/ask", json={"question": "Who is Bo An?", "tokens_used": 30_001}).text)
    assert llm.calls == [] and asked == []
    assert [name for name, _ in events] == ["error"]
    assert events[0][1]["error"].startswith("conversation_full")
    assert nav_client.post("/api/ask", json={"question": "Who is Bo An?", "tokens_used": 30_001, "stream": False}).json()["status"] == "conversation_full"
    # Exactly the reserve left is still accepted.
    use("x", "x")
    assert "event: final" in nav_client.post("/api/ask", json={"question": "Who is Bo An?", "tokens_used": 30_000}).text


def test_recorded_answer_calls_no_model_and_uses_no_tokens(nav_client: TestClient, pipeline):
    use, asked = pipeline
    llm = use()
    q = "Which organizations collaborating with Tsinghua University increased their share of large-language-model papers after 2022?"
    body = nav_client.post("/api/ask", json={"question": q, "stream": False, "use_cache": True}).json()
    assert body["from_cache"] is True and body["usage"]["question_tokens"] == 0
    assert llm.calls == [] and asked == []


def test_history_is_capped_by_the_api(nav_client: TestClient):
    turn = {"question": "q", "results": []}
    entity = {"id": "organization:I19820366", "name": "Chinese Academy of Sciences", "type": "Organization"}
    for history in (
        [turn] * 4,
        [{"question": "q" * 301, "results": []}],
        [{"question": "q", "results": ["a"] * 11}],
        [{"question": "q", "results": ["a" * 81]}],
        [{"question": "q", "entities": [entity] * 11}],
        [{"question": "q", "subjects": [entity] * 7}],
        [{"question": "q", "calls": [{"tool": "aggregate", "args": {}}] * 5}],
        [{"question": "q", "calls": [{"tool": "DROP TABLE", "args": {}}]}],
        [{"question": "q", "calls": [{"tool": "aggregate", "args": {"note": "x" * 6001}}]}],
        [{"question": "q", "entities": [{**entity, "id": "MATCH (n) DETACH DELETE n"}]}],
        [{"question": "q", "entities": [{**entity, "name": "n" * 121}]}],
    ):
        assert nav_client.post("/api/ask", json={"question": "Who is Bo An?", "history": history}).status_code == 422
