"""Exercise the real Phase 4 loopback API and deterministic GraphRAG tools."""
import argparse
from contextlib import closing
from dataclasses import replace
import json
from pathlib import Path
import sys
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

from scientific_network.collect.storage import write_json
from scientific_network.quality.phase4_bundle import API_PORT, read, read_bundle, require
from scientific_network.quality.phase4_staging import checked_identity, password
from scientific_network.rag.affiliations import AffiliationIndex
from scientific_network.rag.tools import Neo4jToolBackend, RAGToolset, UnsupportedRequest

opener = build_opener(ProxyHandler({}))


def verify(run, manifest):
    checked_identity(run)
    bundle = read_bundle(manifest, Path.cwd())
    paths = bundle["paths"]
    evidence = read(run / "database-receipt.json")["smoke_examples"]
    author, citation = evidence["author"], evidence["citation"]
    statuses = {}

    def api(route, params=None, body=None, status=200):
        url = f"http://127.0.0.1:{API_PORT}/api/{route}"
        if params:
            url += "?" + urlencode(params, doseq=True)
        data = json.dumps(body).encode() if body is not None else None
        request = Request(url, data=data, headers={"Content-Type": "application/json"})
        try:
            with opener.open(request, timeout=35) as response:
                require(response.status == status and response.headers["X-Release-Status"] == bundle["status"]
                        and response.headers["X-Graph-Version"] == bundle["graph_version"], f"API binding differs: {route}")
                result = json.load(response)
                observed = response.status
        except HTTPError as exc:
            require(exc.code == status, f"{route}: expected HTTP {status}, observed {exc.code}")
            observed, result = exc.code, None
        statuses[route] = observed
        return result

    health = api("health")
    require(health["status"] == "ok" and health["database_verified"]
            and health["expected_graph_version"] == bundle["graph_version"]
            and health["expected_graph_sha256"] == bundle["graph_sha256"]
            and health["observed_graph_versions"] == [bundle["graph_version"]]
            and health["total_nodes"] == 50356 and health["total_edges"] == 243343
            and health["rag_index_nodes"] == bundle["index_nodes"], "staging API health differs")
    for mode, count, version, sha in (
        ("v4", (48088, 227030), bundle["base_graph_version"], bundle["base_graph_sha256"]),
        ("enriched", (50356, 243343), bundle["graph_version"], bundle["graph_sha256"]),
    ):
        summary = api("graph/summary", {"graph": mode})
        require((summary["total_nodes"], summary["total_edges"]) == count and summary["graph_version"] == version
                and summary["graph_sha256"] == sha and not summary["quality"].get("edge_precision"),
                f"{mode} summary differs")
    api("graph/schema", {"graph": "enriched"})
    api("graph/overview")
    api("analytics/overview")
    api("views/researchers", {"limit": 15})
    api("views/organizations", {"limit": 15})
    api("views/citations", {"limit": 15})
    api(f"nodes/{author['source_id']}", {"graph": "enriched"})
    api(f"nodes/{citation['source_id']}/neighbors", {"relations": "CITES"})
    api("nodes/dataset:Q3979425", {"graph": "enriched"}, status=404)
    proof = api(f"edges/{author['edge_id']}/evidence")
    require(proof["ledger_source"] == "artifact_ledger"
            and {r["id"] for r in proof["evidence_records"]} == set(author["evidence_ids"])
            and all("data/raw/" not in (r["source_locator"] or "") for r in proof["evidence_records"]),
            "candidate author evidence API differs")
    citation_proof = api(f"edges/{citation['edge_id']}/evidence")
    require({r["id"] for r in citation_proof["evidence_records"]} == set(citation["evidence_ids"]),
            "candidate citation evidence differs")
    papers = api("papers", {"id": evidence["quarantined_papers"]})["papers"]
    require(papers.keys() == set(evidence["quarantined_papers"])
            and all(not p["authors"] and p["in_corpus_citations"] == 0 and p["url"] for p in papers.values()),
            "quarantined papers API contains provider-derived facts")
    api("trends", {"kind": "Topic", "limit": 10})
    api("groups", {"sector": "nonprofit", "limit": 10})
    amii = api(f"groups/{evidence['amii_id']}")
    require(amii["profile"]["sector"] == "nonprofit", "Amii sector API differs")
    science = api("network-science")
    require(science["graph_version"] == bundle["graph_version"] and science["config_version"] == "analysis-final-exam-phase4-v1"
            and all(science[k] for k in ("smallworld", "degree_tail", "ranking", "communities_summary", "cores")),
            "S1–S3 payload is incomplete")
    api("communities", {"source": "research_L1", "limit": 5})
    about = api("about-data")
    require(about["evaluation_status"] == "unavailable" and about["runtime_model"]["provider"] == "disabled"
            and not about.get("e4_v3_quality") and not about.get("qa_eval_v1"), "historical quality leaked into candidate")
    require(api("ask/demos")["demos"] == [], "historical demo leaked into candidate")
    ask = api("ask", body={"question": "Count papers in the candidate.", "stream": False, "use_cache": True})
    require(ask["status"] == "llm_unavailable" and not ask["from_cache"] and not ask["paper_ids"],
            "staging Ask unexpectedly used an answer provider")

    affiliations = AffiliationIndex.load(paths["source"] / "affiliations.json.gz")
    require(affiliations is not None and affiliations.has_authorships, "candidate affiliation lookup missing")
    with closing(Neo4jToolBackend(uri=bundle["neo4j_uri"], username="neo4j", password=password(run),
                          affiliations=affiliations, load_environment=False)) as backend:
        tools = RAGToolset(backend, analysis_dir=paths["analysis"], rag_dir=paths["rag"],
                           graph_path=paths["graph"], analysis_version=science["config_version"])
        cite_path = tools.path(citation["source_id"], citation["target_id"], max_len=1, predicates=["CITES"])
        require(cite_path.total_count == 1 and set(cite_path.paper_ids) == {citation["source_id"], citation["target_id"]}
                and set(cite_path.evidence_ids) == set(citation["evidence_ids"]), "grounded citation path differs")
        org_set = tools.papers({"organization_id": evidence["amii_id"]}, limit=5)
        require(set(org_set.ids) == set(evidence["amii_paper_ids"]), "organization attribution differs from graph ledger")
        require(tools.papers({"dataset_id": "dataset:Q3979425"}, limit=1).empty, "removed dataset retrieved papers")
        try:
            tools.papers({"funded_by": "fixture"})
        except UnsupportedRequest:
            pass
        else:
            raise ValueError("deterministic backend accepted an unsupported filter")

    sys.path.insert(0, str(Path("apps/research-explorer").resolve()))
    from backend.config import load_settings
    from backend.repositories.neo4j_repo import Neo4jRepository

    import os
    os.environ["EXPLORER_CANDIDATE_BUNDLE"] = str(manifest.resolve())
    os.environ["EXPLORER_CANDIDATE_PASSWORD"] = password(run)
    settings = load_settings()
    stale = replace(settings, candidate_bundle={**settings.candidate_bundle, "index_version": "stale-test-version"})
    repo = Neo4jRepository(stale)
    try:
        observed = repo.verify_inventory(use_cache=False)
        require(not observed["database_verified"]
                and any("stale-test-version" in m for m in observed["warnings"]), "stale expected index did not fail closed")
    finally:
        repo.close()
    return {"status": "passed", "health": health, "http_status_by_route": statuses,
            "deterministic": {"citation_path_exact": True, "amii_paper_count": org_set.total_count,
                              "removed_dataset_abstained": True, "unsupported_filter_rejected": True,
                              "index_mismatch_rejected": True, "ask_disabled": True}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, required=True)
    args = parser.parse_args()
    write_json(args.run / "api-smoke.json", verify(args.run, args.bundle))
