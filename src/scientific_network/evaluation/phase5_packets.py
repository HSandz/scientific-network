"""Unlabeled reviewer packet and blind paper reference packet builders with strict leak guards."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Any

import yaml

from scientific_network.enrich.candidates import merge_entities
from scientific_network.evaluation.phase5_evidence import EvidenceBundleBuilder, _chmod_tree_private

_FORBIDDEN_REVIEWER_KEYS = {
    "confidence",
    "link_score",
    "cosine_similarity",
    "threshold_tau",
    "margin_delta",
    "verdict",
    "gold_label",
    "historical_verdict",
    "desired_answer",
    "predicted_topics",
    "predicted_entities",
    "extracted_entities",
    "has_topic",
    "graph_topics",
    "graph_admitted_entities",
    "proposed_sector",
    "decision_reason",
    "original_sector",
    "priority_rank",
    "scenarios",
    "eligible_original_provider_id",
    "recovered_provider_id",
}


def _assert_no_forbidden_keys(obj: Any, *, allow_keys: set[str] | None = None, path: str = "") -> None:
    allowed = allow_keys or set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in _FORBIDDEN_REVIEWER_KEYS and k not in allowed:
                raise ValueError(f"Forbidden field {k!r} leaked into reviewer packet at {path}.{k}")
            _assert_no_forbidden_keys(v, allow_keys=allowed, path=f"{path}.{k}")
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _assert_no_forbidden_keys(item, allow_keys=allowed, path=f"{path}[{idx}]")


_BLIND_KEYS = {
    "packet_version", "is_pilot", "paper_id", "venue", "year", "text_scope", "title", "abstract",
    "annotation_text", "annotation_text_sha256", "offset_indexing",
    "text_sha256", "taxonomy_version", "taxonomy_leaves", "taxonomy_parents", "annotation_rules",
    "entity_types", "entity_definitions", "annotation_status",
    "gold_entities", "gold_topics", "evaluation_status",
}

_ENTITY_DEFINITIONS = {
    "Method": {
        "definition": "Named algorithm, model architecture, mathematical technique, framework, or learning/inference procedure.",
        "include": ["Specific model architectures, algorithms, regularizers, training/inference frameworks"],
        "exclude": ["Generic nouns like 'algorithm', 'method', 'approach' without a specific named technique"],
    },
    "Task": {
        "definition": "Named scientific or computational problem, benchmark task, or application objective.",
        "include": ["Named tasks such as image classification, link prediction, machine translation, theorem proving"],
        "exclude": ["Broad field names alone unless used as a specific task"],
    },
    "Dataset": {
        "definition": "Named dataset, corpus, benchmark collection, or evaluation suite.",
        "include": ["Named corpora, image/text/graph benchmarks, standardized evaluation suites"],
        "exclude": ["Evaluation metrics alone unless also the named benchmark dataset"],
    },
}


def _assert_blind_reference_packet(packet: dict[str, Any]) -> None:
    if set(packet) != _BLIND_KEYS:
        raise ValueError(f"Blind packet has unexpected or missing fields: {sorted(set(packet) ^ _BLIND_KEYS)}")
    if packet["gold_entities"] is not None or packet["gold_topics"] is not None:
        raise ValueError("Preparation-only reference packet contains labels")
    if packet["text_scope"] == "official_title_only" and packet["abstract"] is not None:
        raise ValueError("Title-only blind packet contains abstract")
    expected_text = packet["title"] if packet["abstract"] is None else f"{packet['title']}\n{packet['abstract']}"
    if isinstance(expected_text, str):
        if packet["annotation_text"] != expected_text:
            raise ValueError("Blind packet annotation_text mismatch")
        if packet["annotation_text_sha256"] != hashlib.sha256(expected_text.encode("utf-8")).hexdigest():
            raise ValueError("Blind packet annotation_text_sha256 mismatch")


def _write_private_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    with path.open("w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    os.chmod(path, 0o600)


class CandidateSourceReader:
    """Candidate-safe reader bound to Phase 4 sources, Phase 4.1 literal sidecar, and ledger.sqlite."""

    def __init__(self, protocol: dict[str, Any], repo_root: Path = Path(".")) -> None:
        cand = protocol["candidate"]
        src_dir = repo_root / cand["source_package_dir"]
        lit_dir = repo_root / cand["literal_surface_dir"]

        self.quarantine: dict[str, dict[str, Any]] = {}
        with (src_dir / "source-quarantine.jsonl").open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    r = json.loads(line)
                    self.quarantine[r["paper_id"]] = r

        self.texts: dict[str, dict[str, Any]] = {}
        with (src_dir / "texts.jsonl").open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    r = json.loads(line)
                    self.texts[r["id"]] = r

        self.text_prov: dict[str, dict[str, Any]] = {}
        with (src_dir / "text-provenance.jsonl").open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    r = json.loads(line)
                    self.text_prov[r["paper_id"]] = r

        self.accepted_works: dict[str, dict[str, Any]] = {}
        with (src_dir / "accepted-works.jsonl").open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    r = json.loads(line)
                    self.accepted_works[r["paper_id"]] = r

        self.title_variants: dict[str, dict[str, Any]] = {}
        with (src_dir / "extraction-title-variants.jsonl").open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    r = json.loads(line)
                    self.title_variants[r["id"]] = r

        self.literal_surfaces: dict[str, dict[str, Any]] = {}
        lit_path = lit_dir / "literal-surface-ledger.jsonl"
        with lit_path.open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    r = json.loads(line)
                    self.literal_surfaces[r["evidence_id"]] = r

        self.supp_prov: dict[str, list[dict[str, Any]]] = defaultdict(list)
        with (src_dir / "supplementary-provenance.jsonl").open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    r = json.loads(line)
                    if r.get("edge_id"):
                        self.supp_prov[r["edge_id"]].append(r)
                    if r.get("evidence_id"):
                        self.supp_prov[r["evidence_id"]].append(r)

        # Optional Wikipedia link leads for entity_linking
        self.wiki_leads: dict[str, str] = {}
        leads_path = repo_root / cand.get("wiki_leads_path", "data/interim/enrichment-v1/link/link-leads.jsonl")
        if leads_path.is_file():
            with leads_path.open("r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        r = json.loads(line)
                        if r.get("id") and r.get("text"):
                            self.wiki_leads[r["id"]] = r["text"]

        self.wiki_leads_sha256 = cand.get("wiki_leads_sha256")
        self.ledger_path = repo_root / cand["ledger_sqlite_path"]
        self.taxonomy = yaml.safe_load((repo_root / cand["taxonomy_config_path"]).read_text(encoding="utf-8"))

    def get_paper_text(self, paper_id: str, official_title: str) -> dict[str, Any]:
        """Return candidate-safe paper text, enforcing official_title_only for quarantined papers."""
        prov = self.text_prov.get(paper_id, {})
        trec = self.texts.get(paper_id, {})
        aw = self.accepted_works.get(paper_id, {})
        is_quar = paper_id in self.quarantine

        if is_quar:
            raw_text = trec.get("text", "")
            if raw_text and raw_text != official_title:
                raise ValueError(f"Quarantined paper {paper_id} has non-title text leak in texts.jsonl")
            ann_text = official_title
            ann_sha = hashlib.sha256(ann_text.encode("utf-8")).hexdigest()
            return {
                "paper_id": paper_id,
                "text_scope": "official_title_only",
                "title": official_title,
                "abstract": None,
                "annotation_text": ann_text,
                "annotation_text_sha256": ann_sha,
                "text_sha256": prov.get("candidate_text_sha256") or ann_sha,
                "source_type": prov.get("source_type", "official_roster_title"),
                "official_url": prov.get("official_url"),
                "is_quarantined": True,
            }

        oa = aw.get("openalex") or {}
        abstract = oa.get("abstract")
        ann_text = f"{official_title}\n{abstract}" if abstract else official_title
        ann_sha = hashlib.sha256(ann_text.encode("utf-8")).hexdigest()
        return {
            "paper_id": paper_id,
            "text_scope": "title_and_approved_abstract" if abstract else "official_title_only",
            "title": official_title,
            "abstract": abstract,
            "annotation_text": ann_text,
            "annotation_text_sha256": ann_sha,
            "text_sha256": prov.get("candidate_text_sha256") or ann_sha,
            "source_type": prov.get("source_type"),
            "official_url": prov.get("official_url"),
            "is_quarantined": False,
        }


def _fetch_sqlite_evidence(con: sqlite3.Connection, evidence_ids: list[str]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for eid in evidence_ids:
        row = con.execute("SELECT payload FROM evidence WHERE id = ?", (eid,)).fetchone()
        if not row:
            raise ValueError(f"Missing SQLite evidence: {eid}")
        out[eid] = json.loads(row[0])
    return out


def _build_evidence_items(
    evidence_ids: list[str],
    ev_map: dict[str, dict[str, Any]],
    reader: CandidateSourceReader,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for eid in evidence_ids:
        ev = ev_map[eid]
        lit = reader.literal_surfaces.get(eid)
        raw_resp_sha = ev.get("source_raw_sha256") or ev.get("raw_sha256")
        excerpt_val = ev.get("excerpt")
        supp_refs = [
            {k: v for k, v in sr.items() if k not in _FORBIDDEN_REVIEWER_KEYS}
            for sr in reader.supp_prov.get(eid, [])
        ]
        item: dict[str, Any] = {
            "evidence_id": eid,
            "kind": ev.get("kind"),
            "source": ev.get("source"),
            "source_url": ev.get("source_url"),
            "source_locator": ev.get("source_locator"),
            "source_file_sha256": raw_resp_sha,
            "raw_response_sha256": raw_resp_sha,
            "raw_sha256": raw_resp_sha,
            "canonical_excerpt_sha256": hashlib.sha256(excerpt_val.encode("utf-8")).hexdigest() if isinstance(excerpt_val, str) else None,
            "retrieved_at": ev.get("retrieved_at"),
            "excerpt": excerpt_val,
            "construction_source_overlap": True,
            "source_depth": "literal_span" if lit else ("excerpt" if excerpt_val else "locator_or_structured_metadata"),
            "supplementary_source_refs": supp_refs,
        }
        if lit:
            item["literal_surface"] = {
                "raw_surface_parts": lit.get("raw_surface_parts"),
                "canonical_surface": lit.get("canonical_surface"),
                "exact_match": lit.get("exact_match"),
                "spans": lit.get("spans"),
                "snapshot": lit.get("snapshot"),
                "text_sha256": lit.get("text_sha256"),
            }
        if ev.get("kind") == "wikidata":
            item["wikidata"] = {
                "wikidata_item": ev.get("wikidata_item"),
                "property": ev.get("property"),
                "parent_item": ev.get("parent_item"),
                "parent_instance_of": ev.get("parent_instance_of"),
            }
        if ev.get("kind") == "wikipedia":
            item["wikipedia"] = {
                "titles": ev.get("titles"),
                "directions": ev.get("directions"),
            }
        items.append(item)
    return items


def build_all_packets(
    protocol: dict[str, Any],
    enriched_graph: dict[str, Any],
    samples: dict[str, Any],
    reader: CandidateSourceReader,
    local_output_dir: Path,
    repo_root: Path = Path("."),
) -> dict[str, Any]:
    """Build unlabeled claim packets, blind paper reference packets, and separate comparator inputs."""
    nodes_by_id = {n["id"]: n for n in enriched_graph["nodes"]}
    edges_by_id = {e["edge_id"]: e for e in enriched_graph["edges"]}
    aff_by_id = {a["id"]: a for a in enriched_graph.get("affiliation_observations", [])}
    node_enrichments = enriched_graph.get("node_enrichments", {})
    pub_in = {e["source_id"]: e["target_id"] for e in enriched_graph["edges"] if e["relation"] == "PUBLISHED_IN"}

    con = sqlite3.connect(f"file:{reader.ledger_path}?mode=ro", uri=True)
    cand = protocol["candidate"]
    evidence_builder = (
        EvidenceBundleBuilder(protocol, repo_root=repo_root)
        if cand.get("works_jsonl_path")
        else None
    )
    availability_summary: dict[str, dict[str, Any]] = {}
    pilot_availability_summary: dict[str, dict[str, Any]] = {}

    def _build_claim_packet(task: str, sample_item: dict[str, Any], is_pilot: bool) -> dict[str, Any]:
        uid = sample_item["unit_id"]
        base_pkt: dict[str, Any] = {
            "packet_version": "phase5-claim-packet-v1",
            "task": task,
            "is_pilot": is_pilot,
            "unit_id": uid,
            "stratum": sample_item["stratum"],
            "inclusion_probability": sample_item["inclusion_probability"],
            "design_weight": sample_item["design_weight"],
            "stratum_population_n": sample_item["stratum_population_n"],
            "stratum_sample_n": sample_item["stratum_sample_n"],
            "verdict": None,
            "evaluation_status": "NOT_STARTED",
        }

        ev_ids: list[str] = []
        if task == "affiliation_observation":
            obs = aff_by_id[uid]
            p = nodes_by_id[obs["paper_id"]]
            r = nodes_by_id[obs["researcher_id"]]
            o = nodes_by_id[obs["organization_id"]]
            ev_ids = list(obs.get("evidence_ids", []))
            base_pkt["claim"] = {
                "subject_id": obs["researcher_id"],
                "subject_name": r["name"],
                "predicate": "AFFILIATED_ON_PAPER",
                "paper_id": obs["paper_id"],
                "paper_title": p["name"],
                "organization_id": obs["organization_id"],
                "organization_name": o["name"],
            }
            base_pkt["independent_source_status"] = "partial_publisher_or_openalex_construction"
        elif task == "organization_sector":
            org = nodes_by_id[uid]
            props = org.get("properties", {})
            enr_org = node_enrichments.get(uid, {})
            row_sec = con.execute(
                "SELECT evidence_id FROM sector_evidence WHERE organization_id = ?", (uid,)
            ).fetchall()
            ev_ids = [r[0] for r in row_sec]
            base_pkt["claim"] = {
                "organization_id": uid,
                "organization_name": org["name"],
                "stated_sector": props.get("sector"),
                "country_code": props.get("country_code"),
                "ror": props.get("ror"),
                "openalex_id": props.get("openalex_id"),
                "wikidata_qid": enr_org.get("wikidata_qid"),
                "wikidata_types": enr_org.get("wikidata_types"),
                "wikidata_description": enr_org.get("wikidata_description"),
                "wikipedia_url": enr_org.get("wikipedia_url"),
            }
            base_pkt["independent_source_status"] = (
                "local_wikidata_ror_available" if (enr_org.get("wikidata_qid") or props.get("ror")) else "external_acquisition_required_future_phase"
            )
        elif task == "entity_linking":
            ent = nodes_by_id[uid]
            props = ent.get("properties", {})
            wiki_title = props.get("wikipedia_title")
            base_pkt["claim"] = {
                "entity_id": uid,
                "entity_type": ent["label"],
                "canonical_name": ent["name"],
                "surfaces": sorted(props.get("surfaces", {}).keys()),
                "paper_count": props.get("paper_count"),
                "wikipedia_title": wiki_title,
                "wikipedia_url": props.get("wikipedia_url"),
                "wikipedia_revision_id": props.get("wikipedia_revision_id"),
                "wikidata_qid": props.get("wikidata_qid"),
                "wikipedia_lead": reader.wiki_leads.get(wiki_title) if wiki_title else None,
            }
            base_pkt["independent_source_status"] = (
                "local_wikipedia_lead_available" if (wiki_title and wiki_title in reader.wiki_leads) else "external_wikipedia_fetch_required_future_phase"
            )
        else:
            edge = edges_by_id[uid]
            src = nodes_by_id[edge["source_id"]]
            tgt = nodes_by_id[edge["target_id"]]
            ev_ids = list(edge.get("evidence_ids", []))
            props = dict(edge.get("properties", {}))
            # Strip forbidden confidence/score fields from edge properties
            for fk in ("confidence", "cosine_similarity", "threshold_tau", "margin_delta"):
                props.pop(fk, None)
            base_pkt["claim"] = {
                "source_id": edge["source_id"],
                "source_name": src["name"],
                "source_label": src["label"],
                "relation": edge["relation"],
                "target_id": edge["target_id"],
                "target_name": tgt["name"],
                "target_label": tgt["label"],
                "properties": props,
            }
            if task in {"uses_method", "uses_dataset", "addresses_task"}:
                pid = edge["source_id"]
                base_pkt["paper_context"] = reader.get_paper_text(pid, src["name"])
            elif task == "cites":
                base_pkt["paper_context"] = reader.get_paper_text(edge["source_id"], src["name"])
                base_pkt["target_paper_context"] = reader.get_paper_text(edge["target_id"], tgt["name"])
            elif task == "author_identity_assignment":
                base_pkt["paper_context"] = reader.get_paper_text(edge["target_id"], tgt["name"])
            elif task in {"applied_to", "evaluated_on"}:
                sp_ids = props.get("support_paper_ids", [])
                base_pkt["support_estimand"] = "relation_supported_by_at_least_one_eligible_paper"
                base_pkt["total_support_count"] = len(sp_ids)
                base_pkt["shown_support_count"] = len(sp_ids)
                base_pkt["multi_support_note"] = "A single failed excerpt does not refute a multi-support claim; evaluate against all supporting papers."
                base_pkt["supporting_papers"] = [
                    reader.get_paper_text(pid, nodes_by_id[pid]["name"]) for pid in sp_ids if pid in nodes_by_id
                ]
            base_pkt["independent_source_status"] = (
                "in_source_declared_frame"
                if task in {"uses_method", "uses_dataset", "addresses_task", "applied_to", "evaluated_on", "part_of", "member_of", "related_to"}
                else "construction_source_only_external_corroboration_optional"
            )

        ev_map = _fetch_sqlite_evidence(con, ev_ids)
        base_pkt["evidence"] = _build_evidence_items(ev_ids, ev_map, reader)
        if task == "entity_linking" and base_pkt["claim"].get("wikipedia_lead") and reader.wiki_leads_sha256:
            claim = base_pkt["claim"]
            lead_text = claim["wikipedia_lead"]
            lead_sha = hashlib.sha256(lead_text.encode("utf-8")).hexdigest()
            base_pkt["evidence"].append({
                "evidence_id": f"lead:{reader.wiki_leads_sha256}:{claim['wikipedia_title']}",
                "kind": "construction_source_lead",
                "evidence_level": "in_source_declared_frame",
                "source_role": "wikipedia_lead_snapshot",
                "dependency_group": "wikipedia",
                "canonical_url": claim.get("wikipedia_url"),
                "source_url": claim.get("wikipedia_url"),
                "source_locator": f"link-leads.jsonl:id={claim['wikipedia_title']}",
                "retrieval_status": "ok",
                "retrieved_at": None,
                "source_file_sha256": reader.wiki_leads_sha256,
                "raw_response_sha256": None,
                "raw_sha256": None,
                "canonical_excerpt_sha256": lead_sha,
                "text_sha256": lead_sha,
                "document_version_or_date": str(claim.get("wikipedia_revision_id")),
                "excerpt": lead_text,
                "transport_success": True,
                "parsed_record_available": True,
                "has_accessible_content": True,
                "task_evidence_usable": True,
                "eligible_for_in_source_task": True,
                "eligible_for_factual_correctness": False,
                "construction_source_overlap": True,
                "source_depth": "excerpt",
                "availability_reason": "in_source_declared_frame",
            })
        if evidence_builder is not None:
            evidence_builder.enrich_claim_packet(task, base_pkt, nodes_by_id, edges_by_id, aff_by_id, reader)
        assert base_pkt["verdict"] is None
        _assert_no_forbidden_keys(base_pkt, allow_keys={"verdict"})
        return base_pkt

    def _summarize_task_availability(rows: list[dict[str, Any]], task: str) -> dict[str, Any]:
        from collections import Counter as _Counter
        is_factual = task in {"organization_sector", "author_identity_assignment", "affiliation_observation", "cites"}
        with_const = sum(
            1 for r in rows
            if any(
                ev.get("evidence_level") in {"construction_source_fidelity", "in_source_declared_frame"}
                and ev.get("has_accessible_content") is True
                and ev.get("task_evidence_usable") is True
                for ev in r.get("evidence", [])
            )
        )
        with_same_src = sum(
            1 for r in rows
            if any(
                ev.get("evidence_level") == "same_source_refresh"
                and ev.get("has_accessible_content") is True
                for ev in r.get("evidence", [])
            )
        )
        indep_transport = sum(
            1 for r in rows
            if any(
                ev.get("evidence_level") in {"independent_corroboration", "same_source_refresh"}
                and ev.get("transport_success") is True
                for ev in r.get("evidence", [])
            )
        )
        indep_parsed = sum(
            1 for r in rows
            if any(
                ev.get("evidence_level") in {"independent_corroboration", "same_source_refresh"}
                and ev.get("parsed_record_available") is True
                for ev in r.get("evidence", [])
            )
        )
        indep_usable = sum(
            1 for r in rows
            if any(
                ev.get("evidence_level") == "independent_corroboration"
                and ev.get("has_accessible_content") is True
                and ev.get("task_evidence_usable") is True
                for ev in r.get("evidence", [])
            )
        )
        factual_eligible = sum(
            1 for r in rows
            if any(
                ev.get("has_accessible_content") is True
                and ev.get("eligible_for_factual_correctness") is True
                for ev in r.get("evidence", [])
            )
        )
        indep_blocked = sum(
            1 for r in rows
            if not any(
                ev.get("evidence_level") == "independent_corroboration"
                and ev.get("has_accessible_content") is True
                and ev.get("task_evidence_usable") is True
                for ev in r.get("evidence", [])
            )
            and any(
                ev.get("evidence_level") in {"independent_corroboration", "same_source_refresh"}
                and ev.get("retrieval_status") == "blocked"
                for ev in r.get("evidence", [])
            )
        )
        locator_or_empty = sum(
            1 for r in rows
            if is_factual
            and not any(
                ev.get("evidence_level") == "independent_corroboration"
                and ev.get("has_accessible_content") is True
                and ev.get("task_evidence_usable") is True
                for ev in r.get("evidence", [])
            )
            and any(
                ev.get("evidence_level") in {"independent_corroboration", "same_source_refresh"}
                and ev.get("parsed_record_available") is True
                and ev.get("has_accessible_content") is False
                for ev in r.get("evidence", [])
            )
        )
        reason_counts: _Counter[str] = _Counter()
        for r in rows:
            for ev in r.get("evidence", []):
                if ev.get("availability_reason"):
                    reason_counts[str(ev["availability_reason"])] += 1

        dimensions: dict[str, Any] = {}
        if task == "cites":
            dimensions = {
                "openalex_ref_present": sum(1 for r in rows if (r.get("citation_evidence_dimensions") or {}).get("construction_ref_present")),
                "crossref_transport_ok": sum(1 for r in rows if (r.get("citation_evidence_dimensions") or {}).get("crossref_transport_ok")),
                "crossref_reference_list_present": sum(1 for r in rows if (r.get("citation_evidence_dimensions") or {}).get("crossref_reference_list_present")),
                "crossref_exact_doi_match": sum(1 for r in rows if (r.get("citation_evidence_dimensions") or {}).get("crossref_exact_doi_match")),
                "crossref_title_only_match": sum(1 for r in rows if (r.get("citation_evidence_dimensions") or {}).get("crossref_title_only_match")),
                "proceedings_transport_ok": sum(1 for r in rows if (r.get("citation_evidence_dimensions") or {}).get("proceedings_transport_ok")),
                "proceedings_references_extracted": sum(1 for r in rows if (r.get("citation_evidence_dimensions") or {}).get("proceedings_references_extracted")),
            }
        elif task == "author_identity_assignment":
            dimensions = {
                "frozen_author_id_present": sum(1 for r in rows if (r.get("identity_evidence_dimensions") or {}).get("frozen_author_id_present")),
                "supplementary_recovered_author_resolved": sum(1 for r in rows if (r.get("identity_evidence_dimensions") or {}).get("supplementary_recovered_author_resolved")),
                "proceedings_structurally_aligned": sum(1 for r in rows if (r.get("identity_evidence_dimensions") or {}).get("proceedings_structurally_aligned")),
                "byline_corroboration_present": sum(1 for r in rows if (r.get("identity_evidence_dimensions") or {}).get("byline_corroboration_present")),
                "unique_identity_evidence_available": sum(1 for r in rows if (r.get("identity_evidence_dimensions") or {}).get("unique_identity_evidence_available")),
            }
        elif task == "affiliation_observation":
            dimensions = {
                "byline_position_aligned": sum(1 for r in rows if (r.get("affiliation_evidence_dimensions") or {}).get("byline_position_aligned")),
                "author_specific_institution_string_present": sum(1 for r in rows if (r.get("affiliation_evidence_dimensions") or {}).get("author_specific_institution_string_present")),
                "partial_attribution_available": sum(1 for r in rows if (r.get("affiliation_evidence_dimensions") or {}).get("partial_attribution_available")),
                "org_identity_alias_country_corroborated": sum(1 for r in rows if (r.get("affiliation_evidence_dimensions") or {}).get("org_identity_alias_country_corroborated")),
                "full_triple_factual_correctness_eligible": sum(1 for r in rows if (r.get("affiliation_evidence_dimensions") or {}).get("full_triple_factual_correctness_eligible")),
            }
        elif task == "organization_sector":
            dimensions = {
                "known_sector_n": sum(1 for r in rows if not (r.get("sector_evidence_dimensions") or {}).get("is_unknown_abstention")),
                "unknown_sector_abstention_n": sum(1 for r in rows if (r.get("sector_evidence_dimensions") or {}).get("is_unknown_abstention")),
                "ror_same_source_refresh_available": sum(1 for r in rows if (r.get("sector_evidence_dimensions") or {}).get("ror_same_source_refresh_available")),
                "wikidata_same_source_refresh_available": sum(1 for r in rows if (r.get("sector_evidence_dimensions") or {}).get("wikidata_same_source_refresh_available")),
                "independent_legal_about_document_available": sum(1 for r in rows if (r.get("sector_evidence_dimensions") or {}).get("independent_legal_about_document_available")),
            }

        return {
            "sample_n": len(rows),
            "applicable_to_factual_corroboration": is_factual,
            "transport_success": indep_transport,
            "parsed_record_available": indep_parsed,
            "construction_source_fidelity": {
                "available": with_const,
                "unavailable": len(rows) - with_const,
            },
            "same_source_refresh": {
                "available": with_same_src,
                "unavailable_or_not_applicable": len(rows) - with_same_src,
            },
            "independent_corroboration": {
                "task_evidence_usable": indep_usable,
                "eligible_for_factual_correctness": factual_eligible,
                "locator_or_empty_only": locator_or_empty,
                "blocked": indep_blocked,
                "unavailable_or_not_applicable": len(rows) - indep_usable - indep_blocked,
            },
            "dimensions": dimensions,
            "availability_reason_counts": dict(sorted(reason_counts.items())),
            "packets_with_local_evidence_or_lead": with_const,
            "packets_missing_local_evidence": len(rows) - with_const,
        }

    def _write_claim_group(group: dict[str, Any], out_subdir: Path, is_pilot: bool) -> None:
        for task, tdata in group.items():
            rows = [_build_claim_packet(task, item, is_pilot) for item in tdata["items"]]
            _write_private_jsonl(out_subdir / f"{task}.jsonl", rows)
            summary = _summarize_task_availability(rows, task)
            if is_pilot:
                pilot_availability_summary[task] = summary
            else:
                availability_summary[task] = summary

    _write_claim_group(samples["claim_tasks"], local_output_dir / "packets" / "claims", is_pilot=False)
    _write_claim_group(samples["pilot"]["claim_tasks"], local_output_dir / "packets" / "pilot" / "claims", is_pilot=True)

    # Blind paper reference packets (main 100 + pilot 8)
    taxonomy_leaves = [
        {k: t[k] for k in ("id", "name", "parent_id", "definition", "synonyms", "include", "exclude")}
        for t in reader.taxonomy["leaves"]
    ]
    taxonomy_parents = [
        {**{k: t[k] for k in ("id", "name")}, "assignable": False}
        for t in reader.taxonomy["parents"]
    ]
    if len(taxonomy_leaves) != 16 or len(taxonomy_parents) != 4:
        raise ValueError("Unexpected taxonomy leaf/parent population")

    def _build_blind_paper_packets(items: list[dict[str, Any]], is_pilot: bool) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for item in items:
            pid = item["unit_id"]
            pnode = nodes_by_id[pid]
            text_info = reader.get_paper_text(pid, pnode["name"])
            pkt = {
                "packet_version": "phase5-blind-paper-packet-v3",
                "is_pilot": is_pilot,
                "paper_id": pid,
                "venue": pub_in[pid].split(":")[-1].upper(),
                "year": int(pnode["properties"]["year"]),
                "text_scope": text_info["text_scope"],
                "title": text_info["title"],
                "abstract": text_info["abstract"],
                "annotation_text": text_info["annotation_text"],
                "annotation_text_sha256": text_info["annotation_text_sha256"],
                "offset_indexing": "unicode_codepoint_half_open",
                "text_sha256": text_info["text_sha256"],
                "taxonomy_version": reader.taxonomy.get("version"),
                "taxonomy_leaves": taxonomy_leaves,
                "taxonomy_parents": taxonomy_parents,
                "annotation_rules": reader.taxonomy["annotation"],
                "entity_types": ["Method", "Task", "Dataset"],
                "entity_definitions": _ENTITY_DEFINITIONS,
                "annotation_status": "not_run",
                "gold_entities": None,
                "gold_topics": None,
                "evaluation_status": "NOT_STARTED",
            }
            _assert_no_forbidden_keys(pkt)
            _assert_blind_reference_packet(pkt)
            rows.append(pkt)
        return rows

    main_blind = _build_blind_paper_packets(samples["paper_reference"]["items"], is_pilot=False)
    pilot_blind = _build_blind_paper_packets(samples["pilot"]["paper_reference"]["items"], is_pilot=True)
    _write_private_jsonl(local_output_dir / "packets" / "paper_reference" / "blind_reference_packets.jsonl", main_blind)
    _write_private_jsonl(local_output_dir / "packets" / "pilot" / "paper_reference" / "blind_reference_packets.jsonl", pilot_blind)

    # Separate deterministic presentation order independent of prediction-derived strata
    pres_seed = int(protocol.get("sampling", {}).get("presentation_seed", 20261213))
    main_pres = sorted(
        main_blind,
        key=lambda r: hashlib.sha256(f"{pres_seed}|main|{r['paper_id']}".encode("utf-8")).hexdigest(),
    )
    pilot_pres = sorted(
        pilot_blind,
        key=lambda r: hashlib.sha256(f"{pres_seed}|pilot|{r['paper_id']}".encode("utf-8")).hexdigest(),
    )
    _write_private_jsonl(local_output_dir / "packets" / "paper_reference" / "blind_reference_presentation_order.jsonl", main_pres)
    _write_private_jsonl(local_output_dir / "packets" / "pilot" / "paper_reference" / "blind_reference_presentation_order.jsonl", pilot_pres)

    # Separate stage-separated prediction comparator inputs (NEVER given to reference annotators)
    all_paper_items = samples["paper_reference"]["items"] + samples["pilot"]["paper_reference"]["items"]
    all_paper_ids = {r["unit_id"] for r in all_paper_items}
    graph_topics: dict[str, list[str]] = defaultdict(list)
    graph_entities: dict[str, list[dict[str, str]]] = defaultdict(list)
    for e in enriched_graph["edges"]:
        if e["source_id"] in all_paper_ids:
            if e["relation"] == "HAS_TOPIC":
                graph_topics[e["source_id"]].append(e["target_id"])
            elif e["relation"] in {"USES_METHOD", "USES_DATASET", "ADDRESSES_TASK"}:
                tgt = nodes_by_id[e["target_id"]]
                graph_entities[e["source_id"]].append(
                    {"entity_id": e["target_id"], "type": tgt["label"], "name": tgt["name"], "relation": e["relation"]}
                )

    relex_by_id: dict[str, dict[str, Any]] = {}
    if cand.get("mentions_relex_path") and (repo_root / cand["mentions_relex_path"]).is_file():
        with (repo_root / cand["mentions_relex_path"]).open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    rec = json.loads(line)
                    if rec["id"] in all_paper_ids:
                        relex_by_id[rec["id"]] = rec

    slm_verified_by_id: dict[str, dict[str, Any]] = {}
    if cand.get("slm_verified_path") and (repo_root / cand["slm_verified_path"]).is_file():
        with (repo_root / cand["slm_verified_path"]).open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    rec = json.loads(line)
                    if rec["id"] in all_paper_ids:
                        slm_verified_by_id[rec["id"]] = rec

    slm_only_by_id: dict[str, dict[str, Any]] = {}
    if cand.get("slm_only_test_path") and (repo_root / cand["slm_only_test_path"]).is_file():
        with (repo_root / cand["slm_only_test_path"]).open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    rec = json.loads(line)
                    if rec["id"] in all_paper_ids:
                        slm_only_by_id[rec["id"]] = rec

    label_norm_map = {"method": "Method", "task": "Task", "dataset": "Dataset"}
    entity_threshold = float(cand.get("candidate_entity_threshold", 0.4))

    def _build_comparator_rows(blind_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        c_rows: list[dict[str, Any]] = []
        for pkt in blind_rows:
            pid = pkt["paper_id"]
            ann_text = pkt["annotation_text"]
            ann_sha = pkt["annotation_text_sha256"]
            trec = reader.texts.get(pid, {})
            tprov = reader.text_prov.get(pid, {})
            hist_sha = tprov.get("historical_text_sha256")
            cand_sha = tprov.get("candidate_text_sha256")
            text_matches = bool(trec.get("text") == ann_text) and (hist_sha is None or hist_sha == ann_sha)

            raw_enc_mentions: list[dict[str, Any]] = []
            raw_enc_status = "missing_artifact"
            if pid in relex_by_id:
                if not text_matches:
                    raw_enc_status = "incompatible_text_snapshot"
                else:
                    raw_enc_status = "compatible_exact_offsets"
                    for ent in relex_by_id[pid].get("entities", []):
                        s, e_idx = int(ent["start"]), int(ent["end"])
                        etype = label_norm_map.get(str(ent["label"]).lower(), ent["label"])
                        if not (0 <= s < e_idx <= len(ann_text)) or ann_text[s:e_idx] != ent["text"]:
                            raw_enc_status = "offset_mismatch"
                            break
                        raw_enc_mentions.append({"start": s, "end": e_idx, "type": etype, "text": ent["text"]})

            slm_ver_mentions: list[dict[str, Any]] = []
            slm_ver_status = "missing_artifact"
            extracted_rels: list[dict[str, Any]] = []
            if pid in slm_verified_by_id and pid in relex_by_id:
                if not text_matches:
                    slm_ver_status = "incompatible_text_snapshot"
                else:
                    merged = merge_entities(relex_by_id[pid], ann_text, threshold=entity_threshold)
                    by_cand_id = {c["id"]: c for c in merged}
                    slm_ver_status = "compatible_exact_offsets"
                    for ent in slm_verified_by_id[pid].get("entities", []):
                        cand_obj = by_cand_id.get(ent["id"])
                        if cand_obj is None:
                            slm_ver_status = "candidate_id_mismatch"
                            break
                        for m in cand_obj["mentions"]:
                            s, e_idx = int(m["start"]), int(m["end"])
                            if not (0 <= s < e_idx <= len(ann_text)) or ann_text[s:e_idx] != m["surface"]:
                                slm_ver_status = "offset_mismatch"
                                break
                            slm_ver_mentions.append({
                                "start": s,
                                "end": e_idx,
                                "type": ent["type"],
                                "text": m["surface"],
                                "retyped_from": ent.get("retyped_from"),
                            })
                    extracted_rels = list(slm_verified_by_id[pid].get("relations", []))

            slm_only_rec = slm_only_by_id.get(pid)
            slm_only_info = {
                "compatibility_status": "concept_level_only_no_offsets" if slm_only_rec is not None else "missing_paper",
                "entities": list(slm_only_rec.get("entities", [])) if slm_only_rec else None,
                "relations": list(slm_only_rec.get("relations", [])) if slm_only_rec else None,
            }

            c_rows.append({
                "paper_id": pid,
                "annotation_text_sha256": ann_sha,
                "historical_text_sha256": hist_sha,
                "candidate_text_sha256": cand_sha,
                "text_scope": pkt["text_scope"],
                "raw_encoder_mentions": {
                    "status": raw_enc_status,
                    "annotation_text_sha256": ann_sha,
                    "mentions": raw_enc_mentions,
                },
                "slm_verified_mentions": {
                    "status": slm_ver_status,
                    "annotation_text_sha256": ann_sha,
                    "mentions": slm_ver_mentions,
                },
                "graph_admitted_entities": {
                    "representation": "concept_level_graph_admission",
                    "entities": sorted(graph_entities[pid], key=lambda x: (x["type"], x["name"])),
                },
                "extracted_relations": extracted_rels,
                "graph_topics": {
                    "status": "compatible_exact_snapshot" if text_matches else "incompatible_text_snapshot",
                    "annotation_text_sha256": ann_sha,
                    "topics": sorted(graph_topics[pid]),
                },
                "slm_only_test": slm_only_info,
            })
        return c_rows

    _write_private_jsonl(
        local_output_dir / "packets" / "paper_reference" / "prediction_comparator_inputs.jsonl",
        _build_comparator_rows(main_blind),
    )
    _write_private_jsonl(
        local_output_dir / "packets" / "pilot" / "paper_reference" / "prediction_comparator_inputs.jsonl",
        _build_comparator_rows(pilot_blind),
    )

    # Empty future verdict / annotation directories
    for d in (
        local_output_dir / "verdicts" / "reviewer_a",
        local_output_dir / "verdicts" / "reviewer_b",
        local_output_dir / "verdicts" / "adjudication",
        local_output_dir / "verdicts" / "human_subset",
        local_output_dir / "paper_annotations",
    ):
        d.mkdir(parents=True, exist_ok=True)
        os.chmod(d, 0o700)

    con.close()
    _chmod_tree_private(local_output_dir)

    availability_summary["paper_reference"] = {
        "sample_n": len(main_blind),
        "title_and_approved_abstract": sum(1 for r in main_blind if r["text_scope"] == "title_and_approved_abstract"),
        "official_title_only": sum(1 for r in main_blind if r["text_scope"] == "official_title_only"),
        "quarantined_title_only": sum(1 for r in main_blind if r["paper_id"] in reader.quarantine),
        "independent_source_todo": "Optional full-PDF extraction study is out of Phase 5.2 scope; title+approved_abstract is the declared frame.",
    }
    pilot_availability_summary["paper_reference"] = {
        "sample_n": len(pilot_blind),
        "title_and_approved_abstract": sum(1 for r in pilot_blind if r["text_scope"] == "title_and_approved_abstract"),
        "official_title_only": sum(1 for r in pilot_blind if r["text_scope"] == "official_title_only"),
        "quarantined_title_only": sum(1 for r in pilot_blind if r["paper_id"] in reader.quarantine),
    }

    return {
        "source_availability_version": "phase5-source-availability-v3",
        "acquisition_receipt": evidence_builder.acquisition_receipt if evidence_builder else None,
        "base_graph_sector_counts": evidence_builder.base_graph_sector_counts if evidence_builder else None,
        "source_file_hashes": evidence_builder.source_file_hashes if evidence_builder else None,
        "main_tasks": availability_summary,
        "pilot_tasks": pilot_availability_summary,
        "tasks": availability_summary,
    }
