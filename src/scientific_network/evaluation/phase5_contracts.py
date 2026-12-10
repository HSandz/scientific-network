"""Machine-readable contract validators for Phase 5 future evaluation artifacts (PREPARATION ONLY)."""

from __future__ import annotations

from typing import Any

from scientific_network.evaluation.phase5_metrics import (
    ALLOWED_ANNOTATION_STATUSES,
    ALLOWED_ENTITY_TYPES,
    ALLOWED_VERDICTS,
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


def validate_verdict_provenance(
    verdicts: list[dict[str, Any]],
    *,
    expected_sample_manifest_sha256: str | None = None,
    expected_evidence_manifest_sha256: str | None = None,
) -> dict[str, Any]:
    """Validate full provenance binding on reviewer verdict records."""
    errors: list[dict[str, str]] = []
    run_ids: set[str] = set()
    session_ids: set[str] = set()
    model_families: set[str] = set()

    for rec in verdicts:
        uid = str(rec.get("unit_id"))
        meta = rec.get("reviewer_metadata")
        if not isinstance(meta, dict):
            errors.append({"unit_id": uid, "error": "missing_reviewer_metadata"})
            continue
        for field in _PROVENANCE_FIELDS:
            val = meta.get(field)
            if not isinstance(val, str) or not val.strip():
                errors.append({"unit_id": uid, "error": f"missing_provenance_field:{field}"})
        if expected_sample_manifest_sha256 and meta.get("sample_manifest_sha256") != expected_sample_manifest_sha256:
            errors.append({"unit_id": uid, "error": "sample_manifest_sha256_mismatch"})
        if expected_evidence_manifest_sha256 and meta.get("evidence_manifest_sha256") != expected_evidence_manifest_sha256:
            errors.append({"unit_id": uid, "error": "evidence_manifest_sha256_mismatch"})
        if isinstance(meta.get("run_id"), str) and meta["run_id"].strip():
            run_ids.add(meta["run_id"])
        if isinstance(meta.get("session_id"), str) and meta["session_id"].strip():
            session_ids.add(meta["session_id"])
        if isinstance(meta.get("model_family"), str) and meta["model_family"].strip():
            model_families.add(meta["model_family"])

    return {
        "valid": len(errors) == 0,
        "record_count": len(verdicts),
        "run_ids": sorted(run_ids),
        "session_ids": sorted(session_ids),
        "model_families": sorted(model_families),
        "errors": errors,
    }


def validate_reviewer_independence(
    verdicts_a: list[dict[str, Any]],
    verdicts_b: list[dict[str, Any]],
) -> dict[str, Any]:
    """Verify A/B reviewer session isolation and classify model-family independence."""
    prov_a = validate_verdict_provenance(verdicts_a)
    prov_b = validate_verdict_provenance(verdicts_b)
    errors: list[dict[str, str]] = list(prov_a["errors"]) + list(prov_b["errors"])

    shared_runs = set(prov_a["run_ids"]) & set(prov_b["run_ids"])
    shared_sessions = set(prov_a["session_ids"]) & set(prov_b["session_ids"])
    shared_families = set(prov_a["model_families"]) & set(prov_b["model_families"])

    if shared_runs:
        errors.append({"unit_id": "*", "error": f"shared_run_id:{sorted(shared_runs)}"})
    if shared_sessions:
        errors.append({"unit_id": "*", "error": f"shared_session_id:{sorted(shared_sessions)}"})

    if errors:
        classification = "invalid_non_independent"
    elif not shared_families:
        classification = "distinct_model_families_independent_sessions"
    else:
        classification = "same_model_family_separate_sessions"

    return {
        "valid": len(errors) == 0,
        "independence_classification": classification,
        "reviewer_a_families": prov_a["model_families"],
        "reviewer_b_families": prov_b["model_families"],
        "shared_run_ids": sorted(shared_runs),
        "shared_session_ids": sorted(shared_sessions),
        "errors": errors,
    }


def validate_adjudication_records(
    packets: list[dict[str, Any]],
    verdicts_a: list[dict[str, Any]],
    verdicts_b: list[dict[str, Any]],
    adjudications: list[dict[str, Any]],
) -> dict[str, Any]:
    """Validate adjudication only for documented A/B disagreements (including UNVERIFIABLE)."""
    packets_by_id = {p["unit_id"]: p for p in packets}
    val_a = validate_verdict_records(packets, verdicts_a, require_complete=True)
    val_b = validate_verdict_records(packets, verdicts_b, require_complete=True)
    errors: list[dict[str, str]] = []

    if not val_a["is_complete"] or not val_b["is_complete"]:
        return {
            "valid": False,
            "is_complete": False,
            "disagreement_n": None,
            "errors": [{"unit_id": "*", "error": "incomplete_or_invalid_reviewer_verdicts"}],
        }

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

        supplied_by_id = {ev["evidence_id"]: ev for ev in packets_by_id[uid].get("evidence", [])}
        refs = rec.get("evidence_refs", [])
        if not isinstance(refs, list) or any(r not in supplied_by_id for r in refs):
            errors.append({"unit_id": uid, "error": "invalid_or_fabricated_evidence_refs"})
        elif v in {"CORRECT", "INCORRECT"}:
            if not refs or not any(supplied_by_id[r].get("has_accessible_content", True) for r in refs):
                errors.append({"unit_id": uid, "error": "missing_accessible_evidence_refs"})

        if not isinstance(rec.get("justification"), str) or not rec["justification"].strip():
            errors.append({"unit_id": uid, "error": "missing_justification"})

        adj_meta = rec.get("adjudicator_metadata")
        if not isinstance(adj_meta, dict) or any(
            not isinstance(adj_meta.get(k), str) or not adj_meta[k].strip()
            for k in ("adjudicator_id", "role", "run_id", "timestamp")
        ):
            errors.append({"unit_id": uid, "error": "incomplete_adjudicator_metadata"})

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
) -> dict[str, Any]:
    """Validate occurrence-level entity & 16-leaf topic reference annotations against blind packets."""
    pkts_by_id = {p["paper_id"]: p for p in blind_packets}
    leaf_set = set(taxonomy_leaf_ids)
    parent_set = set(taxonomy_parent_ids)
    seen: set[str] = set()
    errors: list[dict[str, str]] = []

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

        if rec.get("annotation_text_sha256") != pkt["annotation_text_sha256"]:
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

        if status != "complete":
            continue

        ann_text = pkt["annotation_text"]
        ents = rec.get("entities")
        if not isinstance(ents, list):
            errors.append({"paper_id": pid, "error": "complete_annotation_missing_entities_list"})
        else:
            seen_occ: set[tuple[str, int, int]] = set()
            for m in ents:
                etype = m.get("type")
                s = m.get("start")
                e = m.get("end")
                txt = m.get("text")
                if etype not in ALLOWED_ENTITY_TYPES:
                    errors.append({"paper_id": pid, "error": f"invalid_entity_type:{etype}"})
                elif not isinstance(s, int) or not isinstance(e, int) or s < 0 or e <= s or e > len(ann_text):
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
                            if not isinstance(s, int) or not isinstance(e, int) or s < 0 or e <= s or e > len(ann_text):
                                errors.append({"paper_id": pid, "error": f"invalid_topic_support_span:{tid}"})

    missing = sorted(set(pkts_by_id) - seen)
    return {
        "valid": len(errors) == 0 and len(missing) == 0,
        "planned_n": len(pkts_by_id),
        "received_n": len(seen),
        "missing_papers": missing,
        "errors": errors,
    }


def validate_human_subset(
    packets: list[dict[str, Any]],
    human_verdicts: list[dict[str, Any]],
) -> dict[str, Any]:
    """Validate future human validation subset records (optional subset of main units)."""
    packets_by_id = {p["unit_id"]: p for p in packets}
    seen: set[str] = set()
    errors: list[dict[str, str]] = []

    for rec in human_verdicts:
        uid = rec.get("unit_id")
        if uid not in packets_by_id:
            errors.append({"unit_id": str(uid), "error": "unknown_unit_id"})
            continue
        if uid in seen:
            errors.append({"unit_id": uid, "error": "duplicate_unit_id"})
            continue
        seen.add(uid)
        v = rec.get("verdict")
        if v not in ALLOWED_VERDICTS:
            errors.append({"unit_id": uid, "error": f"invalid_verdict:{v}"})
            continue
        supplied_by_id = {ev["evidence_id"]: ev for ev in packets_by_id[uid].get("evidence", [])}
        refs = rec.get("evidence_refs", [])
        if not isinstance(refs, list) or any(r not in supplied_by_id for r in refs):
            errors.append({"unit_id": uid, "error": "invalid_or_fabricated_evidence_refs"})
        elif v in {"CORRECT", "INCORRECT"}:
            if not refs or not any(supplied_by_id[r].get("has_accessible_content", True) for r in refs):
                errors.append({"unit_id": uid, "error": "missing_accessible_evidence_refs"})
        meta = rec.get("annotator_metadata")
        if not isinstance(meta, dict) or meta.get("annotator_role") != "human" or not meta.get("annotator_id"):
            errors.append({"unit_id": uid, "error": "invalid_human_annotator_metadata"})

    return {
        "valid": len(errors) == 0,
        "received_n": len(seen),
        "errors": errors,
    }
