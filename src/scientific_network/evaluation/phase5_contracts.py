"""Machine-readable contract validators for Phase 5 future evaluation artifacts (PREPARATION ONLY)."""

from __future__ import annotations

import hashlib
from typing import Any

from scientific_network.evaluation.phase5_metrics import (
    ALLOWED_ANNOTATION_STATUSES,
    ALLOWED_ENTITY_TYPES,
    ALLOWED_VERDICTS,
    FACTUAL_CORRECTNESS_TASKS,
    _is_factual_evidence_eligible,
    _is_valid_sha256,
    validate_verdict_records,
)

_PROVENANCE_FIELDS = (
    "reviewer_id",
    "model_family",
    "model_id",
    "model_version",
    "provider",
    "run_id",
    "session_id",
    "prompt_sha256",
    "config_sha256",
    "sample_manifest_sha256",
    "evidence_manifest_sha256",
    "timestamp",
)

_HASH_PROVENANCE_FIELDS = (
    "prompt_sha256",
    "config_sha256",
    "sample_manifest_sha256",
    "evidence_manifest_sha256",
)


def validate_verdict_provenance(
    verdicts: list[dict[str, Any]],
    *,
    expected_prompt_sha256: str | None = None,
    expected_config_sha256: str | None = None,
    expected_sample_manifest_sha256: str | None = None,
    expected_evidence_manifest_sha256: str | None = None,
) -> dict[str, Any]:
    """Validate full provenance binding and strict SHA-256 digests on reviewer verdict records."""
    errors: list[dict[str, str]] = []
    seen_units: set[str] = set()
    reviewer_ids: set[str] = set()
    run_ids: set[str] = set()
    session_ids: set[str] = set()
    model_families: set[str] = set()

    expected_map = {
        "prompt_sha256": expected_prompt_sha256,
        "config_sha256": expected_config_sha256,
        "sample_manifest_sha256": expected_sample_manifest_sha256,
        "evidence_manifest_sha256": expected_evidence_manifest_sha256,
    }

    for rec in verdicts:
        uid = str(rec.get("unit_id"))
        if uid in seen_units:
            errors.append({"unit_id": uid, "error": "duplicate_unit_id"})
        else:
            seen_units.add(uid)

        meta = rec.get("reviewer_metadata")
        if not isinstance(meta, dict):
            errors.append({"unit_id": uid, "error": "missing_reviewer_metadata"})
            continue
        for field in _PROVENANCE_FIELDS:
            val = meta.get(field)
            if not isinstance(val, str) or not val.strip():
                errors.append({"unit_id": uid, "error": f"missing_provenance_field:{field}"})
        for hfield in _HASH_PROVENANCE_FIELDS:
            hval = meta.get(hfield)
            if isinstance(hval, str) and hval.strip() and not _is_valid_sha256(hval):
                errors.append({"unit_id": uid, "error": f"invalid_sha256_format:{hfield}"})
            exp = expected_map[hfield]
            if exp and hval != exp:
                errors.append({"unit_id": uid, "error": f"{hfield}_mismatch"})

        for key, bucket in (
            ("reviewer_id", reviewer_ids),
            ("run_id", run_ids),
            ("session_id", session_ids),
            ("model_family", model_families),
        ):
            val = meta.get(key)
            if isinstance(val, str) and val.strip():
                bucket.add(val)

    if len(reviewer_ids) > 1:
        errors.append({"unit_id": "*", "error": f"mixed_reviewer_ids_in_batch:{sorted(reviewer_ids)}"})
    if len(run_ids) > 1:
        errors.append({"unit_id": "*", "error": f"mixed_run_ids_in_batch:{sorted(run_ids)}"})
    if len(session_ids) > 1:
        errors.append({"unit_id": "*", "error": f"mixed_session_ids_in_batch:{sorted(session_ids)}"})

    return {
        "valid": len(errors) == 0,
        "record_count": len(verdicts),
        "reviewer_ids": sorted(reviewer_ids),
        "run_ids": sorted(run_ids),
        "session_ids": sorted(session_ids),
        "model_families": sorted(model_families),
        "errors": errors,
    }


def validate_reviewer_independence(
    verdicts_a: list[dict[str, Any]],
    verdicts_b: list[dict[str, Any]],
    *,
    require_distinct_model_families: bool = True,
    expected_prompt_sha256: str | None = None,
    expected_config_sha256: str | None = None,
    expected_sample_manifest_sha256: str | None = None,
    expected_evidence_manifest_sha256: str | None = None,
) -> dict[str, Any]:
    """Verify A/B reviewer isolation (distinct reviewer_id, run_id, session_id, and model_family)."""
    prov_a = validate_verdict_provenance(
        verdicts_a,
        expected_prompt_sha256=expected_prompt_sha256,
        expected_config_sha256=expected_config_sha256,
        expected_sample_manifest_sha256=expected_sample_manifest_sha256,
        expected_evidence_manifest_sha256=expected_evidence_manifest_sha256,
    )
    prov_b = validate_verdict_provenance(
        verdicts_b,
        expected_prompt_sha256=expected_prompt_sha256,
        expected_config_sha256=expected_config_sha256,
        expected_sample_manifest_sha256=expected_sample_manifest_sha256,
        expected_evidence_manifest_sha256=expected_evidence_manifest_sha256,
    )
    errors: list[dict[str, str]] = list(prov_a["errors"]) + list(prov_b["errors"])

    shared_reviewers = set(prov_a["reviewer_ids"]) & set(prov_b["reviewer_ids"])
    shared_runs = set(prov_a["run_ids"]) & set(prov_b["run_ids"])
    shared_sessions = set(prov_a["session_ids"]) & set(prov_b["session_ids"])
    shared_families = set(prov_a["model_families"]) & set(prov_b["model_families"])

    if shared_reviewers:
        errors.append({"unit_id": "*", "error": f"shared_reviewer_id:{sorted(shared_reviewers)}"})
    if shared_runs:
        errors.append({"unit_id": "*", "error": f"shared_run_id:{sorted(shared_runs)}"})
    if shared_sessions:
        errors.append({"unit_id": "*", "error": f"shared_session_id:{sorted(shared_sessions)}"})
    if shared_families and require_distinct_model_families:
        errors.append({"unit_id": "*", "error": f"same_model_family_not_independent_protocol:{sorted(shared_families)}"})

    if shared_reviewers or shared_runs or shared_sessions or prov_a["errors"] or prov_b["errors"]:
        classification = "invalid_non_independent"
    elif not shared_families:
        classification = "distinct_model_families_independent_sessions"
    else:
        classification = "diagnostic_same_model_family_separate_sessions"

    return {
        "valid": len(errors) == 0,
        "independence_classification": classification,
        "reviewer_a_ids": prov_a["reviewer_ids"],
        "reviewer_b_ids": prov_b["reviewer_ids"],
        "reviewer_a_families": prov_a["model_families"],
        "reviewer_b_families": prov_b["model_families"],
        "shared_reviewer_ids": sorted(shared_reviewers),
        "shared_run_ids": sorted(shared_runs),
        "shared_session_ids": sorted(shared_sessions),
        "shared_model_families": sorted(shared_families),
        "independence_note": "Structural metadata checks enforce session/identity/family isolation and blinding requirements; they do not prove cognitive independence.",
        "errors": errors,
    }


def validate_adjudication_records(
    packets: list[dict[str, Any]],
    verdicts_a: list[dict[str, Any]],
    verdicts_b: list[dict[str, Any]],
    adjudications: list[dict[str, Any]],
    *,
    require_distinct_model_families: bool = True,
    expected_prompt_sha256: str | None = None,
    expected_config_sha256: str | None = None,
    expected_sample_manifest_sha256: str | None = None,
    expected_evidence_manifest_sha256: str | None = None,
) -> dict[str, Any]:
    """Validate adjudication only for documented A/B disagreements (including UNVERIFIABLE) with strict isolation."""
    packets_by_id = {p["unit_id"]: p for p in packets}
    if len(packets_by_id) != len(packets):
        return {
            "valid": False,
            "is_complete": False,
            "disagreement_n": None,
            "errors": [{"unit_id": "*", "error": "duplicate_packet_unit_id"}],
        }
    val_a = validate_verdict_records(packets, verdicts_a, require_complete=True, strict=True)
    val_b = validate_verdict_records(packets, verdicts_b, require_complete=True, strict=True)
    indep = validate_reviewer_independence(
        verdicts_a,
        verdicts_b,
        require_distinct_model_families=require_distinct_model_families,
        expected_prompt_sha256=expected_prompt_sha256,
        expected_config_sha256=expected_config_sha256,
        expected_sample_manifest_sha256=expected_sample_manifest_sha256,
        expected_evidence_manifest_sha256=expected_evidence_manifest_sha256,
    )
    errors: list[dict[str, str]] = []

    if not val_a["is_complete"] or not val_b["is_complete"]:
        return {
            "valid": False,
            "is_complete": False,
            "disagreement_n": None,
            "errors": [{"unit_id": "*", "error": "incomplete_or_invalid_reviewer_verdicts"}],
        }
    if not indep["valid"]:
        return {
            "valid": False,
            "is_complete": False,
            "disagreement_n": None,
            "errors": [{"unit_id": "*", "error": "non_independent_or_invalid_reviewer_provenance"}] + indep["errors"],
        }

    reviewer_ids_ab = set(indep["reviewer_a_ids"]) | set(indep["reviewer_b_ids"])
    run_ids_ab = {
        r.get("reviewer_metadata", {}).get("run_id")
        for r in [*verdicts_a, *verdicts_b]
        if isinstance(r.get("reviewer_metadata"), dict)
    }
    session_ids_ab = {
        r.get("reviewer_metadata", {}).get("session_id")
        for r in [*verdicts_a, *verdicts_b]
        if isinstance(r.get("reviewer_metadata"), dict)
    }
    families_ab = set(indep["reviewer_a_families"]) | set(indep["reviewer_b_families"])

    map_a = val_a["valid_verdicts"]
    map_b = val_b["valid_verdicts"]
    disagreements = {
        uid for uid in packets_by_id if map_a[uid]["verdict"] != map_b[uid]["verdict"]
    }

    seen: set[str] = set()
    for rec in adjudications:
        uid = rec.get("unit_id")
        if uid not in packets_by_id:
            errors.append({"unit_id": str(uid), "error": "unknown_unit_id"})
            continue
        if uid in seen:
            errors.append({"unit_id": uid, "error": "duplicate_adjudication_unit_id"})
            continue
        seen.add(uid)
        if uid not in disagreements:
            errors.append({"unit_id": uid, "error": "adjudication_on_agreed_unit"})
            continue

        if rec.get("reviewer_a_verdict") != map_a[uid]["verdict"]:
            errors.append({"unit_id": uid, "error": "reviewer_a_verdict_mismatch"})
        if rec.get("reviewer_b_verdict") != map_b[uid]["verdict"]:
            errors.append({"unit_id": uid, "error": "reviewer_b_verdict_mismatch"})

        v = rec.get("verdict")
        if v not in ALLOWED_VERDICTS:
            errors.append({"unit_id": uid, "error": f"invalid_adjudication_verdict:{v}"})
            continue

        pkt = packets_by_id[uid]
        supplied_by_id = {ev["evidence_id"]: ev for ev in pkt.get("evidence", [])}
        refs = rec.get("evidence_refs", [])
        if not isinstance(refs, list) or any(not isinstance(r, str) or r not in supplied_by_id for r in refs):
            errors.append({"unit_id": uid, "error": "invalid_or_fabricated_evidence_refs"})
        elif len(refs) != len(set(refs)):
            errors.append({"unit_id": uid, "error": "duplicate_evidence_refs"})
        elif v in {"CORRECT", "INCORRECT"}:
            accessible_refs = [r for r in refs if supplied_by_id[r].get("has_accessible_content") is True]
            if not accessible_refs:
                errors.append({"unit_id": uid, "error": "missing_accessible_evidence_refs"})
            elif pkt.get("task") in FACTUAL_CORRECTNESS_TASKS:
                if not any(_is_factual_evidence_eligible(supplied_by_id[r]) for r in accessible_refs):
                    errors.append({"unit_id": uid, "error": "insufficient_independent_evidence_for_factual_verdict"})

        if not isinstance(rec.get("justification"), str) or not rec["justification"].strip():
            errors.append({"unit_id": uid, "error": "missing_justification"})

        adj_meta = rec.get("adjudicator_metadata")
        req_adj_fields = ("adjudicator_id", "role", "run_id", "session_id", "timestamp")
        if not isinstance(adj_meta, dict) or any(
            not isinstance(adj_meta.get(k), str) or not adj_meta[k].strip()
            for k in req_adj_fields
        ):
            errors.append({"unit_id": uid, "error": "incomplete_adjudicator_metadata"})
        else:
            if adj_meta["adjudicator_id"] in reviewer_ids_ab:
                errors.append({"unit_id": uid, "error": "adjudicator_shares_reviewer_id"})
            if adj_meta["run_id"] in run_ids_ab:
                errors.append({"unit_id": uid, "error": "adjudicator_shares_run_id"})
            if adj_meta["session_id"] in session_ids_ab:
                errors.append({"unit_id": uid, "error": "adjudicator_shares_session_id"})
            if adj_meta["role"] != "human":
                mf = adj_meta.get("model_family")
                if not isinstance(mf, str) or not mf.strip():
                    errors.append({"unit_id": uid, "error": "missing_adjudicator_model_family"})
                elif require_distinct_model_families and mf in families_ab:
                    errors.append({"unit_id": uid, "error": "adjudicator_shares_reviewer_model_family"})

    missing_adj = sorted(disagreements - seen)
    for uid in missing_adj:
        errors.append({"unit_id": uid, "error": "missing_adjudication_for_disagreement"})

    return {
        "valid": len(errors) == 0,
        "is_complete": len(errors) == 0,
        "disagreement_n": len(disagreements),
        "adjudicated_n": len(seen),
        "missing_disagreements": missing_adj,
        "errors": errors,
    }


def validate_paper_reference_annotations(
    blind_packets: list[dict[str, Any]],
    annotations: list[dict[str, Any]],
    taxonomy_leaf_ids: list[str],
    taxonomy_parent_ids: list[str],
    *,
    expected_paper_hashes: dict[str, str] | None = None,
    expected_sample_manifest_sha256: str | None = None,
) -> dict[str, Any]:
    """Validate occurrence-level entity & 16-leaf topic reference annotations against blind packets."""
    pkts_by_id: dict[str, dict[str, Any]] = {}
    errors: list[dict[str, str]] = []
    for p in blind_packets:
        pid = p.get("paper_id")
        if not isinstance(pid, str) or not pid:
            errors.append({"paper_id": str(pid), "error": "missing_blind_packet_paper_id"})
            continue
        if pid in pkts_by_id:
            errors.append({"paper_id": pid, "error": "duplicate_blind_packet_paper_id"})
            continue
        ann_text = p.get("annotation_text")
        if not isinstance(ann_text, str):
            errors.append({"paper_id": pid, "error": "missing_blind_packet_annotation_text"})
            continue
        actual_sha = hashlib.sha256(ann_text.encode("utf-8")).hexdigest()
        if p.get("annotation_text_sha256") != actual_sha:
            errors.append({"paper_id": pid, "error": "blind_packet_annotation_text_sha256_mismatch"})
        if expected_paper_hashes is not None and expected_paper_hashes.get(pid) != actual_sha:
            errors.append({"paper_id": pid, "error": "blind_packet_expected_hash_mismatch"})
        pkts_by_id[pid] = p

    leaf_set = set(taxonomy_leaf_ids)
    parent_set = set(taxonomy_parent_ids)
    seen: set[str] = set()
    complete_n = 0
    empty_entities_n = 0
    empty_topics_n = 0
    non_complete_papers: list[str] = []

    for rec in annotations:
        pid = rec.get("paper_id")
        if pid not in pkts_by_id:
            errors.append({"paper_id": str(pid), "error": "unknown_paper_id"})
            continue
        if pid in seen:
            errors.append({"paper_id": pid, "error": "duplicate_paper_id"})
            continue
        seen.add(pid)
        pkt = pkts_by_id[pid]
        ann_text = pkt["annotation_text"]
        actual_sha = hashlib.sha256(ann_text.encode("utf-8")).hexdigest()

        rec_sha = rec.get("annotation_text_sha256")
        if not _is_valid_sha256(rec_sha) or rec_sha != actual_sha:
            errors.append({"paper_id": pid, "error": "annotation_text_sha256_mismatch"})
            continue

        status = rec.get("annotation_status")
        if status not in ALLOWED_ANNOTATION_STATUSES:
            errors.append({"paper_id": pid, "error": f"invalid_annotation_status:{status}"})
            continue

        prov = rec.get("annotator_provenance")
        if not isinstance(prov, dict) or any(
            not isinstance(prov.get(k), str) or not prov[k].strip()
            for k in ("annotator_id", "run_id", "timestamp")
        ):
            errors.append({"paper_id": pid, "error": "incomplete_annotator_provenance"})
        elif expected_sample_manifest_sha256 and prov.get("sample_manifest_sha256") != expected_sample_manifest_sha256:
            errors.append({"paper_id": pid, "error": "annotator_sample_manifest_sha256_mismatch"})

        if status != "complete":
            non_complete_papers.append(pid)
            continue
        complete_n += 1

        ents = rec.get("entities")
        if not isinstance(ents, list):
            errors.append({"paper_id": pid, "error": "complete_annotation_missing_entities_list"})
        else:
            if len(ents) == 0:
                empty_entities_n += 1
            seen_occ: set[tuple[str, int, int]] = set()
            for m in ents:
                etype = m.get("type")
                s = m.get("start")
                e = m.get("end")
                txt = m.get("text")
                if etype not in ALLOWED_ENTITY_TYPES:
                    errors.append({"paper_id": pid, "error": f"invalid_entity_type:{etype}"})
                elif not isinstance(s, int) or isinstance(s, bool) or not isinstance(e, int) or isinstance(e, bool) or s < 0 or e <= s or e > len(ann_text):
                    errors.append({"paper_id": pid, "error": f"invalid_span_bounds:{s}:{e}"})
                elif ann_text[s:e] != txt:
                    errors.append({"paper_id": pid, "error": f"span_substring_mismatch:{s}:{e}"})
                elif (etype, s, e) in seen_occ:
                    errors.append({"paper_id": pid, "error": f"duplicate_occurrence:{etype}:{s}:{e}"})
                else:
                    seen_occ.add((etype, s, e))

        topics = rec.get("topics")
        if not isinstance(topics, list):
            errors.append({"paper_id": pid, "error": "complete_annotation_missing_topics_list"})
        else:
            if len(topics) == 0:
                empty_topics_n += 1
            if len(set(topics)) != len(topics):
                errors.append({"paper_id": pid, "error": "duplicate_topic_ids"})
            for tid in topics:
                if tid in parent_set:
                    errors.append({"paper_id": pid, "error": f"non_assignable_parent_topic:{tid}"})
                elif tid not in leaf_set:
                    errors.append({"paper_id": pid, "error": f"unknown_topic_id:{tid}"})

            # Support spans required for every assigned topic
            support_spans = rec.get("topic_support_spans", {})
            if topics and not isinstance(support_spans, dict):
                errors.append({"paper_id": pid, "error": "missing_topic_support_spans"})
            elif isinstance(support_spans, dict):
                for tid in topics:
                    spans_for_tid = support_spans.get(tid)
                    if not isinstance(spans_for_tid, list) or not spans_for_tid:
                        errors.append({"paper_id": pid, "error": f"missing_support_span_for_topic:{tid}"})
                    else:
                        for sp in spans_for_tid:
                            s = sp.get("start")
                            e = sp.get("end")
                            if not isinstance(s, int) or isinstance(s, bool) or not isinstance(e, int) or isinstance(e, bool) or s < 0 or e <= s or e > len(ann_text):
                                errors.append({"paper_id": pid, "error": f"invalid_topic_support_span:{tid}"})

    missing = sorted(set(pkts_by_id) - seen)
    is_complete = (len(errors) == 0) and (len(missing) == 0) and (len(non_complete_papers) == 0) and (complete_n == len(pkts_by_id))
    return {
        "valid": len(errors) == 0 and len(missing) == 0,
        "is_complete": is_complete,
        "planned_n": len(pkts_by_id),
        "received_n": len(seen),
        "complete_n": complete_n,
        "complete_empty_entities_n": empty_entities_n,
        "complete_empty_topics_n": empty_topics_n,
        "non_complete_papers": sorted(non_complete_papers),
        "missing_papers": missing,
        "errors": errors,
    }


def validate_human_subset(
    packets: list[dict[str, Any]],
    human_verdicts: list[dict[str, Any]],
    *,
    selected_subset_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Validate future human validation subset records against packets and optional selected subset."""
    packets_by_id = {p["unit_id"]: p for p in packets}
    seen: set[str] = set()
    errors: list[dict[str, str]] = []

    for rec in human_verdicts:
        uid = rec.get("unit_id")
        if uid not in packets_by_id:
            errors.append({"unit_id": str(uid), "error": "unknown_unit_id"})
            continue
        if selected_subset_ids is not None and uid not in selected_subset_ids:
            errors.append({"unit_id": uid, "error": "unit_outside_selected_human_subset"})
            continue
        if uid in seen:
            errors.append({"unit_id": uid, "error": "duplicate_unit_id"})
            continue
        seen.add(uid)
        v = rec.get("verdict")
        if v not in ALLOWED_VERDICTS:
            errors.append({"unit_id": uid, "error": f"invalid_verdict:{v}"})
            continue
        pkt = packets_by_id[uid]
        supplied_by_id = {ev["evidence_id"]: ev for ev in pkt.get("evidence", [])}
        refs = rec.get("evidence_refs", [])
        if not isinstance(refs, list) or any(not isinstance(r, str) or r not in supplied_by_id for r in refs):
            errors.append({"unit_id": uid, "error": "invalid_or_fabricated_evidence_refs"})
        elif len(refs) != len(set(refs)):
            errors.append({"unit_id": uid, "error": "duplicate_evidence_refs"})
        elif v in {"CORRECT", "INCORRECT"}:
            accessible_refs = [r for r in refs if supplied_by_id[r].get("has_accessible_content") is True]
            if not accessible_refs:
                errors.append({"unit_id": uid, "error": "missing_accessible_evidence_refs"})
            elif pkt.get("task") in FACTUAL_CORRECTNESS_TASKS:
                if not any(_is_factual_evidence_eligible(supplied_by_id[r]) for r in accessible_refs):
                    errors.append({"unit_id": uid, "error": "insufficient_independent_evidence_for_factual_verdict"})
        meta = rec.get("annotator_metadata")
        if not isinstance(meta, dict) or meta.get("annotator_role") != "human" or not meta.get("annotator_id"):
            errors.append({"unit_id": uid, "error": "invalid_human_annotator_metadata"})

    missing_selected = sorted(selected_subset_ids - seen) if selected_subset_ids is not None else []
    return {
        "valid": len(errors) == 0,
        "is_complete": len(errors) == 0 and len(missing_selected) == 0,
        "received_n": len(seen),
        "missing_selected_units": missing_selected,
        "errors": errors,
    }
