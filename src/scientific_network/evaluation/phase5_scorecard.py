"""Deterministic full-corpus scorecard and optional frozen/candidate paired ID alignment."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from scientific_network.quality.provenance import sha256_file


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def build_deterministic_scorecard(
    protocol: dict[str, Any],
    enriched_graph: dict[str, Any],
    base_graph: dict[str, Any],
    position_ledger_path: Path,
    quarantine_path: Path,
) -> dict[str, Any]:
    """Reconcile full-corpus deterministic candidate metrics, strata, and integrity checks."""
    nodes = enriched_graph["nodes"]
    edges = enriched_graph["edges"]
    evidence = enriched_graph.get("evidence", [])
    aff_obs = enriched_graph.get("affiliation_observations", [])

    node_labels = Counter(n["label"] for n in nodes)
    edge_relations = Counter(e["relation"] for e in edges)
    evidence_kinds = Counter(ev.get("kind") for ev in evidence)

    papers = [n for n in nodes if n["label"] == "Paper"]
    pub_in = {e["source_id"]: e["target_id"] for e in edges if e["relation"] == "PUBLISHED_IN"}
    has_topic_papers = {e["source_id"] for e in edges if e["relation"] == "HAS_TOPIC"}
    has_ext_papers = {
        e["source_id"] for e in edges if e["relation"] in {"USES_METHOD", "USES_DATASET", "ADDRESSES_TASK"}
    }

    quarantine_rows = _load_jsonl(quarantine_path)
    quarantine_ids = {r["paper_id"] for r in quarantine_rows}

    ledger_rows = _load_jsonl(position_ledger_path)
    pos_statuses = Counter()
    affiliated_positions = 0
    strata_pos: dict[tuple[str, int], Counter[str]] = {}

    for row in ledger_rows:
        cand = row.get("scenarios", {}).get("corrected")
        if cand is None:
            raise ValueError("Position ledger missing 'corrected' scenario")
        status = cand.get("status")
        is_affiliated = bool(cand.get("organization_ids"))
        pos_statuses[status] += 1
        if is_affiliated:
            affiliated_positions += 1
        vy = row["venue_year"]
        parts = vy.split()
        key = (parts[0].upper(), int(parts[1]))
        c = strata_pos.setdefault(key, Counter())
        c["official_positions"] += 1
        c[f"status_{status}"] += 1
        if is_affiliated:
            c["affiliated_positions"] += 1

    # Organization breakdown
    orgs = [n for n in nodes if n["label"] == "Organization"]
    base_orgs = [n for n in orgs if n.get("properties", {}).get("source") != "wikidata_parent"]
    parent_orgs = [n for n in orgs if n.get("properties", {}).get("source") == "wikidata_parent"]
    base_sectors = Counter(n.get("properties", {}).get("sector") for n in base_orgs)

    # Concept entity linking breakdown
    linking_counts: dict[str, dict[str, int]] = {}
    for lbl in ("Method", "Task", "Dataset"):
        ents = [n for n in nodes if n["label"] == lbl]
        linked = sum(1 for n in ents if n.get("properties", {}).get("linked") is True)
        linking_counts[lbl] = {"total": len(ents), "linked": linked, "unlinked": len(ents) - linked}

    # Strata reconciliation across all 10 venue x year strata
    strata_table: list[dict[str, Any]] = []
    paper_strata_counts = Counter()
    topic_strata_counts = Counter()
    ext_strata_counts = Counter()
    quar_strata_counts = Counter()
    for p in papers:
        pid = p["id"]
        venue = pub_in[pid].split(":")[-1].upper()
        year = int(p["properties"]["year"])
        k = (venue, year)
        paper_strata_counts[k] += 1
        if pid in has_topic_papers:
            topic_strata_counts[k] += 1
        if pid in has_ext_papers:
            ext_strata_counts[k] += 1
        if pid in quarantine_ids:
            quar_strata_counts[k] += 1

    aff_strata_counts = Counter()
    paper_vy = {
        p["id"]: (pub_in[p["id"]].split(":")[-1].upper(), int(p["properties"]["year"])) for p in papers
    }
    for obs in aff_obs:
        aff_strata_counts[paper_vy[obs["paper_id"]]] += 1

    for (venue, year) in sorted(paper_strata_counts):
        sc = strata_pos.get((venue, year), Counter())
        strata_table.append(
            {
                "venue": venue,
                "year": year,
                "official_papers": paper_strata_counts[(venue, year)],
                "quarantined_title_only_papers": quar_strata_counts[(venue, year)],
                "eligible_openalex_works": paper_strata_counts[(venue, year)] - quar_strata_counts[(venue, year)],
                "papers_with_has_topic": topic_strata_counts[(venue, year)],
                "papers_without_has_topic": paper_strata_counts[(venue, year)] - topic_strata_counts[(venue, year)],
                "papers_with_extracted_entity": ext_strata_counts[(venue, year)],
                "official_positions": sc["official_positions"],
                "resolved_positions": sc["status_resolved"],
                "ambiguous_positions": sc["status_ambiguous"],
                "unresolved_positions": sc["status_unresolved"],
                "affiliated_positions": sc["affiliated_positions"],
                "affiliation_observations": aff_strata_counts[(venue, year)],
            }
        )

    # Structural integrity checks
    node_ids = {n["id"] for n in nodes}
    edge_ids = [e["edge_id"] for e in edges]
    ev_ids = {ev["id"] for ev in evidence}
    dangling_endpoints = sum(
        1 for e in edges if e["source_id"] not in node_ids or e["target_id"] not in node_ids
    )
    dangling_evidence = sum(
        1 for e in edges for eid in e.get("evidence_ids", []) if eid not in ev_ids
    )

    measured_totals = {
        "official_papers": len(papers),
        "official_author_positions": len(ledger_rows),
        "eligible_openalex_works": len(papers) - len(quarantine_ids),
        "quarantined_title_only_papers": len(quarantine_ids),
        "application_nodes": len(nodes),
        "application_relations": len(edges),
        "evidence_records": len(evidence),
        "resolved_author_positions": pos_statuses["resolved"],
        "ambiguous_author_positions": pos_statuses["ambiguous"],
        "unresolved_author_positions": pos_statuses["unresolved"],
        "affiliated_positions": affiliated_positions,
        "affiliation_observations": len(aff_obs),
        "base_organizations": len(base_orgs),
        "base_organizations_unknown_sector": base_sectors.get("unknown", 0),
        "has_topic_edges": edge_relations.get("HAS_TOPIC", 0),
        "extracted_evidence_records": evidence_kinds.get("extracted", 0),
    }

    expected_totals = protocol.get("verified_reference_totals", {})
    reconciliation_diffs = {
        k: {"expected": expected_totals[k], "measured": measured_totals.get(k)}
        for k in expected_totals
        if measured_totals.get(k) != expected_totals[k]
    }
    if reconciliation_diffs:
        raise ValueError(f"Candidate totals failed reconciliation: {reconciliation_diffs}")

    return {
        "scorecard_version": "phase5-scorecard-v1",
        "evaluation_status": "NOT_STARTED",
        "real_review_labels": 0,
        "real_semantic_metrics": "not_measured",
        "targeted_risk_sample": "none",
        "pilot_status": "NOT_RUN",
        "graph_binding": {
            "base_graph_version": base_graph.get("graph_version"),
            "enriched_graph_version": enriched_graph.get("graph_version"),
            "base_nodes": len(base_graph.get("nodes", [])),
            "base_edges": len(base_graph.get("edges", [])),
        },
        "reconciled_totals": measured_totals,
        "reconciliation_passed": True,
        "node_labels": dict(sorted(node_labels.items())),
        "edge_relations": dict(sorted(edge_relations.items())),
        "evidence_kinds": dict(sorted((str(k), v) for k, v in evidence_kinds.items())),
        "organization_breakdown": {
            "total_organizations": len(orgs),
            "base_organizations": len(base_orgs),
            "wikidata_parent_organizations": len(parent_orgs),
            "base_sectors": dict(sorted((str(k), v) for k, v in base_sectors.items())),
        },
        "concept_entity_linking": linking_counts,
        "strata_reconciliation": strata_table,
        "integrity_checks": {
            "unique_node_ids": len(node_ids) == len(nodes),
            "unique_edge_ids": len(set(edge_ids)) == len(edges),
            "unique_evidence_ids": len(ev_ids) == len(evidence),
            "dangling_edge_endpoints": dangling_endpoints,
            "dangling_edge_evidence_refs": dangling_evidence,
            "authored_edges_equal_resolved_positions": edge_relations.get("AUTHORED", 0) == pos_statuses["resolved"],
            "strata_paper_sum": sum(r["official_papers"] for r in strata_table),
            "strata_position_sum": sum(r["official_positions"] for r in strata_table),
        },
    }


def build_paired_id_alignment(
    frozen_enriched_path: Path,
    candidate_enriched: dict[str, Any],
) -> dict[str, Any]:
    """Compute deterministic ID alignment between frozen enriched-v3 and candidate without fabricating labels."""
    if not frozen_enriched_path.is_file():
        return {"status": "frozen_reference_unavailable", "frames": {}}

    frozen = json.loads(frozen_enriched_path.read_text(encoding="utf-8"))

    def _align(frozen_ids: set[str], cand_ids: set[str]) -> dict[str, int]:
        return {
            "frozen_count": len(frozen_ids),
            "candidate_count": len(cand_ids),
            "common_count": len(frozen_ids & cand_ids),
            "frozen_only_count": len(frozen_ids - cand_ids),
            "candidate_only_count": len(cand_ids - frozen_ids),
        }

    f_nodes = frozen["nodes"]
    c_nodes = candidate_enriched["nodes"]
    f_edges = frozen["edges"]
    c_edges = candidate_enriched["edges"]

    frames = {
        "official_papers": _align(
            {n["id"] for n in f_nodes if n["label"] == "Paper"},
            {n["id"] for n in c_nodes if n["label"] == "Paper"},
        ),
        "base_organizations": _align(
            {n["id"] for n in f_nodes if n["label"] == "Organization" and n.get("properties", {}).get("source") != "wikidata_parent"},
            {n["id"] for n in c_nodes if n["label"] == "Organization" and n.get("properties", {}).get("source") != "wikidata_parent"},
        ),
        "linked_concept_entities": _align(
            {n["id"] for n in f_nodes if n["label"] in {"Method", "Task", "Dataset"} and n.get("properties", {}).get("linked") is True},
            {n["id"] for n in c_nodes if n["label"] in {"Method", "Task", "Dataset"} and n.get("properties", {}).get("linked") is True},
        ),
        "affiliation_observations_triple": _align(
            {f"{a['researcher_id']}|{a['paper_id']}|{a['organization_id']}" for a in frozen.get("affiliation_observations", [])},
            {f"{a['researcher_id']}|{a['paper_id']}|{a['organization_id']}" for a in candidate_enriched.get("affiliation_observations", [])},
        ),
    }

    for pred in ("AUTHORED", "CITES", "HAS_TOPIC", "USES_METHOD", "USES_DATASET", "ADDRESSES_TASK", "PART_OF", "MEMBER_OF", "APPLIED_TO", "EVALUATED_ON", "RELATED_TO"):
        frames[f"edge_{pred}"] = _align(
            {e["edge_id"] for e in f_edges if e["relation"] == pred},
            {e["edge_id"] for e in c_edges if e["relation"] == pred},
        )

    return {
        "alignment_version": "phase5-paired-alignment-v1",
        "frozen_graph_version": frozen.get("graph_version"),
        "frozen_graph_sha256": sha256_file(frozen_enriched_path),
        "candidate_graph_version": candidate_enriched.get("graph_version"),
        "paired_semantic_labels": "not_measured",
        "frames": frames,
    }
