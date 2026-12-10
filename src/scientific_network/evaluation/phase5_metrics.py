"""Deterministic metric engine, verdict validator, and uncertainty estimators for Phase 5."""

from __future__ import annotations

import hashlib
import math
import random
import re
from collections import Counter, defaultdict
from typing import Any

from scientific_network.evaluation.edge_audit import cohens_kappa
from scientific_network.evaluation.precision import precision_interval

ALLOWED_VERDICTS = ("CORRECT", "INCORRECT", "UNVERIFIABLE")
NON_VERDICT_STATES = ("MISSING", "INVALID", "NOT_RUN")
ALLOWED_ENTITY_PRED_STATUSES = ("compatible_exact_offsets",)
ALLOWED_TOPIC_PRED_STATUSES = ("compatible_exact_snapshot", "compatible")
FACTUAL_CORRECTNESS_TASKS = frozenset({
    "author_identity_assignment",
    "affiliation_observation",
    "cites",
    "organization_sector",
})
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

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

_BATCH_UNIFORM_FIELDS = (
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
)


def _is_valid_sha256(val: Any) -> bool:
    return isinstance(val, str) and bool(_SHA256_RE.match(val))


def _is_usable_evidence_item(ev: Any) -> bool:
    """True only when evidence has accessible/usable flags, concrete content, and recorded lineage."""
    if not isinstance(ev, dict):
        return False
    if ev.get("has_accessible_content") is not True or ev.get("task_evidence_usable") is not True:
        return False

    excerpt = ev.get("excerpt")
    has_excerpt = isinstance(excerpt, str) and bool(excerpt.strip())

    lit = ev.get("literal_surface")
    has_lit = isinstance(lit, dict) and bool(
        lit.get("spans") or lit.get("raw_surface_parts") or lit.get("canonical_surface")
    )

    wd = ev.get("wikidata")
    has_wd = isinstance(wd, dict) and len(wd) > 0

    wp = ev.get("wikipedia")
    has_wp = isinstance(wp, dict) and len(wp) > 0

    if not (has_excerpt or has_lit or has_wd or has_wp):
        return False

    lit_sha = lit.get("text_sha256") if isinstance(lit, dict) else None
    has_lineage = any(
        isinstance(v, str) and bool(v.strip())
        for v in (
            ev.get("source_file_sha256"),
            ev.get("raw_response_sha256"),
            ev.get("canonical_excerpt_sha256"),
            ev.get("text_sha256"),
            lit_sha,
            ev.get("source_locator"),
            ev.get("canonical_url"),
            ev.get("source_url"),
            ev.get("source"),
        )
    )
    return has_lineage


def _is_factual_evidence_eligible(
    ev: dict[str, Any],
    *,
    pkt: dict[str, Any] | None = None,
) -> bool:
    """True only when an evidence item is usable and eligible for full factual correctness."""
    if not _is_usable_evidence_item(ev):
        return False
    if "eligible_for_factual_correctness" in ev:
        eligible = ev.get("eligible_for_factual_correctness") is True
    else:
        eligible = (
            ev.get("evidence_level") == "independent_corroboration"
            and ev.get("construction_source_overlap") is False
        )
    if not eligible:
        return False
    if pkt is not None and pkt.get("task") == "affiliation_observation" and (pkt.get("claim") or {}).get("organization_id"):
        dim = pkt.get("affiliation_evidence_dimensions") or {}
        if ev.get("org_identity_alias_country_corroborated") is not True and dim.get("org_identity_alias_country_corroborated") is not True:
            return False
    return True


def _validate_verdict_evidence_refs(
    pkt: dict[str, Any],
    verdict: str,
    refs: Any,
    *,
    strict: bool = True,
) -> list[str]:
    """Validate evidence_refs against packet evidence, usability, content, lineage, and factual eligibility."""
    supplied = pkt.get("evidence", [])
    if not isinstance(supplied, list):
        return ["invalid_packet_evidence_list"]
    supplied_by_id: dict[str, dict[str, Any]] = {}
    for ev in supplied:
        eid = ev.get("evidence_id") if isinstance(ev, dict) else None
        if not isinstance(eid, str) or not eid:
            return ["invalid_packet_evidence_id"]
        if eid in supplied_by_id:
            return ["duplicate_packet_evidence_id"]
        supplied_by_id[eid] = ev

    if not isinstance(refs, list) or any(not isinstance(ref, str) for ref in refs):
        return ["evidence_refs_not_list"]
    if len(refs) != len(set(refs)):
        return ["duplicate_evidence_refs"]
    bad_refs = [r for r in refs if r not in supplied_by_id]
    if bad_refs:
        return [f"fabricated_evidence_refs:{bad_refs}"]

    if verdict in {"CORRECT", "INCORRECT"}:
        if not refs:
            return ["missing_evidence_refs_for_decided_verdict"]
        if strict:
            usable_refs = [r for r in refs if _is_usable_evidence_item(supplied_by_id[r])]
        else:
            usable_refs = [r for r in refs if supplied_by_id[r].get("has_accessible_content", True)]
        if not usable_refs:
            return ["locator_only_or_unavailable_evidence_refs"]
        if strict and pkt.get("task") in FACTUAL_CORRECTNESS_TASKS:
            if not any(_is_factual_evidence_eligible(supplied_by_id[r], pkt=pkt) for r in usable_refs):
                return ["insufficient_independent_evidence_for_factual_verdict"]
    return []


def _safe_div(num: float, den: float) -> float | None:
    return (num / den) if den > 0 else None


def validate_verdict_records(
    packets: list[dict[str, Any]],
    verdicts: list[dict[str, Any]],
    *,
    require_complete: bool = True,
    strict: bool = True,
    expected_prompt_sha256: str | None = None,
    expected_config_sha256: str | None = None,
    expected_sample_manifest_sha256: str | None = None,
    expected_evidence_manifest_sha256: str | None = None,
    run_binding: Any | None = None,
    reviewer_role: str = "a",
) -> dict[str, Any]:
    """Validate reviewer verdict records against frozen packets, evidence content/lineage, and provenance."""
    packets_by_id = {p["unit_id"]: p for p in packets}
    if len(packets_by_id) != len(packets):
        raise ValueError("Duplicate packet unit_id")
    verdicts_by_id: dict[str, dict[str, Any]] = {}
    errors: list[dict[str, str]] = []
    invalid_ids: set[str] = set()
    batch_values: dict[str, set[str]] = {k: set() for k in _BATCH_UNIFORM_FIELDS}

    expected_map: dict[str, str | None] = {
        "prompt_sha256": expected_prompt_sha256,
        "config_sha256": expected_config_sha256,
        "sample_manifest_sha256": expected_sample_manifest_sha256,
        "evidence_manifest_sha256": expected_evidence_manifest_sha256,
    }
    if run_binding is not None:
        rb_prompt = getattr(run_binding, "prompt_b_sha256", None) if reviewer_role == "b" else getattr(run_binding, "prompt_a_sha256", None)
        rb_map = {
            "prompt_sha256": rb_prompt,
            "config_sha256": getattr(run_binding, "config_sha256", None),
            "sample_manifest_sha256": getattr(run_binding, "sample_manifest_sha256", None),
            "evidence_manifest_sha256": getattr(run_binding, "evidence_manifest_sha256", None),
        }
        for k, rb_val in rb_map.items():
            if expected_map[k] is not None and rb_val is not None and expected_map[k] != rb_val:
                errors.append({"unit_id": "*", "error": f"conflicting_expected_{k}"})
            if rb_val is not None:
                expected_map[k] = rb_val

    for rec in verdicts:
        uid = rec.get("unit_id")
        if uid not in packets_by_id:
            errors.append({"unit_id": str(uid), "error": "unknown_unit_id"})
            continue
        if uid in verdicts_by_id:
            errors.append({"unit_id": uid, "error": "duplicate_unit_id"})
            invalid_ids.add(uid)
            continue

        verdicts_by_id[uid] = rec
        v = rec.get("verdict")
        if v not in ALLOWED_VERDICTS:
            errors.append({"unit_id": uid, "error": f"invalid_verdict:{v}"})
            invalid_ids.add(uid)
            continue

        pkt = packets_by_id[uid]
        ref_errors = _validate_verdict_evidence_refs(pkt, v, rec.get("evidence_refs", []), strict=strict)
        if ref_errors:
            for err in ref_errors:
                errors.append({"unit_id": uid, "error": err})
            invalid_ids.add(uid)
            continue

        if pkt.get("task") == "organization_sector" and pkt.get("claim", {}).get("stated_sector") == "unknown" and v != "UNVERIFIABLE":
            errors.append({"unit_id": uid, "error": "unknown_sector_is_abstention"})
            invalid_ids.add(uid)
        if any(not isinstance(rec.get(k), str) or not rec[k].strip() for k in ("reason_code", "justification")):
            errors.append({"unit_id": uid, "error": "missing_reason_code_or_justification"})
            invalid_ids.add(uid)

        meta = rec.get("reviewer_metadata")
        if strict:
            rec_meta_ok = True
            if not isinstance(meta, dict):
                errors.append({"unit_id": uid, "error": "incomplete_reviewer_metadata"})
                invalid_ids.add(uid)
                rec_meta_ok = False
            else:
                for field in _PROVENANCE_FIELDS:
                    val = meta.get(field)
                    if not isinstance(val, str) or not val.strip():
                        errors.append({"unit_id": uid, "error": f"missing_provenance_field:{field}"})
                        rec_meta_ok = False
                for hfield in _HASH_PROVENANCE_FIELDS:
                    hval = meta.get(hfield)
                    if isinstance(hval, str) and hval.strip() and not _is_valid_sha256(hval):
                        errors.append({"unit_id": uid, "error": f"invalid_sha256_format:{hfield}"})
                        rec_meta_ok = False
                    exp = expected_map[hfield]
                    if exp is not None and hval != exp:
                        errors.append({"unit_id": uid, "error": f"{hfield}_mismatch"})
                        rec_meta_ok = False
                for bfield in _BATCH_UNIFORM_FIELDS:
                    bval = meta.get(bfield)
                    if isinstance(bval, str) and bval.strip():
                        batch_values[bfield].add(bval)
            if not rec_meta_ok:
                invalid_ids.add(uid)
        else:
            required_meta = ("reviewer_id", "model_family", "model_id", "provider", "run_id", "timestamp")
            if not isinstance(meta, dict) or any(not isinstance(meta.get(k), str) or not meta[k].strip() for k in required_meta):
                errors.append({"unit_id": uid, "error": "incomplete_reviewer_metadata"})
                invalid_ids.add(uid)

    if strict:
        for bfield, vals in batch_values.items():
            if len(vals) > 1:
                errors.append({"unit_id": "*", "error": f"mixed_{bfield}_in_batch:{sorted(vals)}"})

    missing_ids = [uid for uid in packets_by_id if uid not in verdicts_by_id]
    is_complete = (len(missing_ids) == 0) and (len(invalid_ids) == 0) and (len(errors) == 0)
    if require_complete and not is_complete:
        status = "incomplete"
    else:
        status = "valid" if is_complete else "partial_or_invalid"

    return {
        "status": status,
        "is_complete": is_complete,
        "planned_n": len(packets),
        "received_n": len(verdicts),
        "missing_n": len(missing_ids),
        "invalid_n": len(invalid_ids),
        "missing_ids": sorted(missing_ids),
        "invalid_ids": sorted(invalid_ids),
        "errors": errors,
        "valid_verdicts": {
            uid: rec for uid, rec in verdicts_by_id.items() if uid not in invalid_ids
        },
    }


def _stratified_cluster_bootstrap_ci(
    rows: list[dict[str, Any]],
    value_fn: Any,
    *,
    seed: int = 20261212,
    replicates: int = 2000,
    confidence: float = 0.95,
) -> list[float] | None:
    """Deterministic stratified cluster-aware bootstrap percentile interval."""
    if not rows:
        return None
    by_stratum: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    for r in rows:
        stratum = str(r.get("stratum", "all"))
        cluster = str(r.get("cluster_id") or r.get("paper_id") or r["unit_id"])
        by_stratum[stratum][cluster].append(r)

    rng = random.Random(seed)
    estimates: list[float] = []
    strata_keys = sorted(by_stratum)
    cluster_keys_by_stratum = {s: sorted(by_stratum[s]) for s in strata_keys}

    for _ in range(replicates):
        num = 0.0
        den = 0.0
        for s in strata_keys:
            ckeys = cluster_keys_by_stratum[s]
            m_s = len(ckeys)
            sampled_clusters = [ckeys[rng.randrange(m_s)] for _ in range(m_s)]
            for c in sampled_clusters:
                for item in by_stratum[s][c]:
                    y = value_fn(item)
                    if y is None:
                        continue
                    w = float(item.get("design_weight") or 1.0)
                    num += w * y
                    den += w
        if den > 0:
            estimates.append(num / den)

    if not estimates:
        return None
    estimates.sort()
    alpha = (1.0 - confidence) / 2.0
    lo_idx = max(0, min(len(estimates) - 1, int(math.floor(alpha * (len(estimates) - 1)))))
    hi_idx = max(0, min(len(estimates) - 1, int(math.ceil((1.0 - alpha) * (len(estimates) - 1)))))
    return [estimates[lo_idx], estimates[hi_idx]]


def _stratified_srswor_ratio_estimate(
    rows: list[dict[str, Any]],
    numerator: Any,
    denominator: Any,
    *,
    allow_single_stratum_without_design: bool = False,
) -> dict[str, Any]:
    """Design-based ratio estimator and Taylor linearization 95% CI for stratified SRSWOR.

    Conditional on fixed reference/reviewer labels. A singleton noncensus stratum
    (n_h == 1 < N_h) does not identify within-stratum variance, so the CI is
    explicitly withheld rather than invented via post-hoc stratum merging.
    """
    if not rows:
        return {"estimate": None, "se": None, "ci_95": None, "ci_withheld_reason": "empty_sample", "singleton_noncensus_strata": []}

    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[str(row["stratum"])].append(row)

    num = sum(float(row["design_weight"]) * float(numerator(row)) for row in rows)
    den = sum(float(row["design_weight"]) * float(denominator(row)) for row in rows)
    if den <= 0:
        return {"estimate": None, "se": None, "ci_95": None, "ci_withheld_reason": "zero_denominator", "singleton_noncensus_strata": []}

    estimate = num / den
    variance = 0.0
    singleton_noncensus: list[str] = []

    for stratum, group in sorted(groups.items()):
        pop = group[0].get("stratum_population_n")
        n = group[0].get("stratum_sample_n")
        if not isinstance(pop, int) or not isinstance(n, int) or n < 1 or n > pop or len(group) != n:
            if allow_single_stratum_without_design:
                return {"estimate": estimate, "se": None, "ci_95": None, "ci_withheld_reason": "missing_design_metadata", "singleton_noncensus_strata": []}
            raise ValueError(f"Incomplete or invalid stratum design for {stratum}: N={pop}, n={n}, len={len(group)}")
        if any(
            row.get("stratum_population_n") != pop
            or row.get("stratum_sample_n") != n
            or not math.isclose(float(row["design_weight"]), pop / n, rel_tol=1e-10)
            for row in group
        ):
            raise ValueError(f"Inconsistent stratum population, allocation or weight in {stratum}")
        if n == pop:
            continue
        if n == 1:
            singleton_noncensus.append(stratum)
            continue
        residual = [float(numerator(row)) - estimate * float(denominator(row)) for row in group]
        mean = sum(residual) / n
        sample_var = sum((value - mean) ** 2 for value in residual) / (n - 1)
        variance += pop * pop * (1.0 - n / pop) * sample_var / n

    if singleton_noncensus:
        return {
            "estimate": estimate,
            "se": None,
            "ci_95": None,
            "ci_withheld_reason": "singleton_noncensus_stratum",
            "singleton_noncensus_strata": singleton_noncensus,
        }

    se = math.sqrt(max(0.0, variance)) / den
    half_width = 1.959963984540054 * se
    return {
        "estimate": estimate,
        "se": se,
        "ci_95": [max(0.0, estimate - half_width), min(1.0, estimate + half_width)],
        "ci_withheld_reason": None,
        "singleton_noncensus_strata": [],
    }


def _stratified_srs_ratio_ci(rows, numerator, denominator):
    """Backwards-compatible wrapper returning only the 95% CI list or None."""
    return _stratified_srswor_ratio_estimate(rows, numerator, denominator)["ci_95"]


def score_claim_task(
    task: str,
    packets: list[dict[str, Any]],
    verdicts: list[dict[str, Any]],
    *,
    is_census: bool = False,
    population_n: int | None = None,
    bootstrap_seed: int = 20261212,
    bootstrap_replicates: int = 2000,
    allow_incomplete: bool = False,
    strict: bool = True,
) -> dict[str, Any]:
    """Score a single claim task with state conservation, bounds, and design-appropriate intervals."""
    val = validate_verdict_records(packets, verdicts, require_complete=not allow_incomplete, strict=strict)
    n_planned = len(packets)
    valid_map = val["valid_verdicts"]

    counts = Counter()
    abstention_unknown_sector = 0
    def is_unknown_sector(pkt):
        return task == "organization_sector" and pkt.get("claim", {}).get("stated_sector") == "unknown"

    planned_scorable = [pkt for pkt in packets if not is_unknown_sector(pkt)]
    def weight(pkt):
        w = float(pkt.get("design_weight", 1.0))
        if not math.isfinite(w) or w <= 0:
            raise ValueError("Invalid design weight")
        return w

    planned_weight = sum(weight(pkt) for pkt in planned_scorable)
    eval_rows: list[dict[str, Any]] = []

    for pkt in packets:
        uid = pkt["unit_id"]
        if uid in val["invalid_ids"]:
            counts["invalid"] += 1
            continue
        if uid not in valid_map:
            counts["missing"] += 1
            continue
        rec = valid_map[uid]
        v = rec["verdict"]
        counts[v] += 1
        if is_unknown_sector(pkt):
            if v != "UNVERIFIABLE":
                raise ValueError("Unknown sector must be an abstention")
            abstention_unknown_sector += 1
            continue
        eval_rows.append(
            {
                "unit_id": uid,
                "stratum": pkt.get("stratum", "all"),
                "paper_id": pkt.get("paper_context", {}).get("paper_id")
                or pkt.get("claim", {}).get("paper_id"),
                "design_weight": weight(pkt),
                "stratum_population_n": pkt.get("stratum_population_n"),
                "stratum_sample_n": pkt.get("stratum_sample_n"),
                "verdict": v,
            }
        )

    c_cnt = counts["CORRECT"]
    i_cnt = counts["INCORRECT"]
    u_cnt = counts["UNVERIFIABLE"]
    miss_cnt = counts["missing"]
    inv_cnt = counts["invalid"]
    not_run_cnt = counts["NOT_RUN"]
    n_eval = c_cnt + i_cnt + u_cnt

    assert c_cnt + i_cnt + u_cnt + miss_cnt + inv_cnt + not_run_cnt == n_planned

    if not val["is_complete"] and not allow_incomplete:
        return {
            "task": task,
            "status": "incomplete",
            "publishable": False,
            "population_n": population_n,
            "n_planned": n_planned,
            "n_evaluated": n_eval,
            "counts": {
                "correct": c_cnt,
                "incorrect": i_cnt,
                "unverifiable": u_cnt,
                "missing": miss_cnt,
                "invalid": inv_cnt,
                "not_run": not_run_cnt,
            },
            "validation_errors": val["errors"],
            "decided_precision": None,
            "verified_correct_fraction": None,
            "unverifiable_rate": None,
            "correctness_bounds": None,
            "note": "Scoring withheld because verdict set is incomplete or invalid.",
        }

    # Weighted vs unweighted
    weights = [float(r["design_weight"]) for r in eval_rows]
    equal_weights = len(set(round(w, 9) for w in weights)) <= 1
    clusters = [r["paper_id"] for r in eval_rows if r["paper_id"] is not None]
    has_clustering = len(clusters) != len(set(clusters))

    decided_rows = [r for r in eval_rows if r["verdict"] in {"CORRECT", "INCORRECT"}]
    decided_w_num = sum(r["design_weight"] for r in decided_rows if r["verdict"] == "CORRECT")
    decided_w_den = sum(r["design_weight"] for r in decided_rows)
    eval_w_den = sum(r["design_weight"] for r in eval_rows)

    unweighted_decided_prec = _safe_div(c_cnt, c_cnt + i_cnt)
    scorable_eval_n = len(eval_rows)
    scorable_u = u_cnt - abstention_unknown_sector
    unweighted_verified_frac = _safe_div(c_cnt, scorable_eval_n)
    unweighted_unverif_rate = _safe_div(scorable_u, scorable_eval_n)
    weighted_unverif = sum(r["design_weight"] for r in eval_rows if r["verdict"] == "UNVERIFIABLE")
    weighted_unverif_rate = _safe_div(weighted_unverif, eval_w_den)

    weighted_decided_prec = _safe_div(decided_w_num, decided_w_den)
    weighted_verified_frac = _safe_div(decided_w_num, eval_w_den)

    # Population inference only when a complete design is supplied.
    has_design = bool(eval_rows) and all(
        r["stratum_population_n"] is not None and r["stratum_sample_n"] is not None
        for r in eval_rows
    )
    n_strata = len({r["stratum"] for r in eval_rows})
    ci_withheld_reason: str | None = None
    singleton_noncensus_strata: list[str] = []

    if not val["is_complete"]:
        ci_method = "unavailable_incomplete"
        decided_ci = verified_ci = None
        ci_withheld_reason = "incomplete_verdicts"
    elif is_census:
        ci_method = "census_zero_sampling_variance"
        decided_ci = [unweighted_decided_prec, unweighted_decided_prec] if unweighted_decided_prec is not None else None
        verified_ci = [unweighted_verified_frac, unweighted_verified_frac] if unweighted_verified_frac is not None else None
    elif has_design:
        ci_method = "stratified_srswor_ratio_linearization_95"
        dec_est = _stratified_srswor_ratio_estimate(
            eval_rows,
            lambda r: int(r["verdict"] == "CORRECT"),
            lambda r: int(r["verdict"] != "UNVERIFIABLE"),
        )
        ver_est = _stratified_srswor_ratio_estimate(
            eval_rows,
            lambda r: int(r["verdict"] == "CORRECT"),
            lambda r: 1,
        )
        decided_ci = dec_est["ci_95"]
        verified_ci = ver_est["ci_95"]
        ci_withheld_reason = dec_est["ci_withheld_reason"] or ver_est["ci_withheld_reason"]
        singleton_noncensus_strata = sorted(set(dec_est["singleton_noncensus_strata"]) | set(ver_est["singleton_noncensus_strata"]))
    elif equal_weights and n_strata == 1 and not has_clustering:
        ci_method = "wilson_95_srs"
        decided_ci = (
            [precision_interval(c_cnt, c_cnt + i_cnt)["wilson_lower"], precision_interval(c_cnt, c_cnt + i_cnt)["wilson_upper"]]
            if (c_cnt + i_cnt) > 0
            else None
        )
        verified_ci = (
            [precision_interval(c_cnt, scorable_eval_n)["wilson_lower"], precision_interval(c_cnt, scorable_eval_n)["wilson_upper"]]
            if scorable_eval_n > 0
            else None
        )
    else:
        ci_method = "stratified_cluster_bootstrap_95_diagnostic_only"
        decided_ci = _stratified_cluster_bootstrap_ci(
            eval_rows,
            lambda r: 1.0 if r["verdict"] == "CORRECT" else (0.0 if r["verdict"] == "INCORRECT" else None),
            seed=bootstrap_seed,
            replicates=bootstrap_replicates,
        )
        verified_ci = _stratified_cluster_bootstrap_ci(
            eval_rows,
            lambda r: 1.0 if r["verdict"] == "CORRECT" else 0.0,
            seed=bootstrap_seed,
            replicates=bootstrap_replicates,
        )

    bounds_eval = ([_safe_div(decided_w_num, eval_w_den),
                    _safe_div(decided_w_num + weighted_unverif, eval_w_den)] if eval_w_den > 0 else None)
    missing_weight = max(0.0, planned_weight - eval_w_den)
    bounds_planned = ([_safe_div(decided_w_num, planned_weight),
                       _safe_div(decided_w_num + weighted_unverif + missing_weight, planned_weight)]
                      if planned_weight > 0 else None)

    return {
        "task": task,
        "status": "scored" if val["is_complete"] else "partial_diagnostic",
        "publishable": val["is_complete"],
        "population_n": population_n,
        "is_census": is_census,
        "n_planned": n_planned,
        "n_evaluated": n_eval,
        "counts": {
            "correct": c_cnt,
            "incorrect": i_cnt,
            "unverifiable": u_cnt,
            "missing": miss_cnt,
            "invalid": inv_cnt,
            "not_run": not_run_cnt,
            "unknown_sector_abstentions": abstention_unknown_sector,
        },
        "decided_precision": weighted_decided_prec if not equal_weights else unweighted_decided_prec,
        "unweighted_decided_precision": unweighted_decided_prec,
        "decided_precision_ci_95": decided_ci,
        "verified_correct_fraction": weighted_verified_frac if not equal_weights else unweighted_verified_frac,
        "unweighted_verified_correct_fraction": unweighted_verified_frac,
        "verified_correct_ci_95": verified_ci,
        "unverifiable_rate": weighted_unverif_rate,
        "unweighted_unverifiable_rate": unweighted_unverif_rate,
        "n_scorable_planned": len(planned_scorable),
        "n_scorable_evaluated": scorable_eval_n,
        "metric_scope": "known_sector_only" if task == "organization_sector" else "declared_claim_frame",
        "correctness_bounds_evaluated": bounds_eval,
        "correctness_bounds_planned": bounds_planned,
        "ci_method": ci_method,
        "ci_withheld_reason": ci_withheld_reason,
        "singleton_noncensus_strata": singleton_noncensus_strata,
        "uncertainty_note": ("Intervals conditional on supplied reviewer judgments; exclude evaluator error and shared-source error. "
                             "Linearized intervals are approximate; unavailable for noncensus singleton strata. "
                             "Bootstrap without complete design metadata is diagnostic only."),
    }


def compute_reviewer_agreement(
    verdicts_a: list[dict[str, Any]],
    verdicts_b: list[dict[str, Any]],
    adjudications: list[dict[str, Any]] | None = None,
    human_validation: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Compute 3-label Cohen's kappa, label distributions, conditional decided agreement, and human status."""
    map_a = {r["unit_id"]: r["verdict"] for r in verdicts_a if r.get("verdict") in ALLOWED_VERDICTS}
    map_b = {r["unit_id"]: r["verdict"] for r in verdicts_b if r.get("verdict") in ALLOWED_VERDICTS}
    common = sorted(set(map_a) & set(map_b))

    pairs = [(map_a[uid], map_b[uid]) for uid in common]
    raw_agree = _safe_div(sum(1 for a, b in pairs if a == b), len(pairs))
    kappa = cohens_kappa(pairs)

    dist_a = Counter(map_a[uid] for uid in common)
    dist_b = Counter(map_b[uid] for uid in common)

    decided_pairs = [(a, b) for a, b in pairs if a in {"CORRECT", "INCORRECT"} and b in {"CORRECT", "INCORRECT"}]
    decided_agree = _safe_div(sum(1 for a, b in decided_pairs if a == b), len(decided_pairs))

    human_summary: dict[str, Any] = {"status": "not_performed", "n": 0, "agreement": None}
    if human_validation:
        adj_map = {r["unit_id"]: r["verdict"] for r in (adjudications or []) if r.get("verdict") in ALLOWED_VERDICTS}
        h_map = {r["unit_id"]: r["verdict"] for r in human_validation if r.get("verdict") in ALLOWED_VERDICTS}
        h_common = sorted(set(h_map) & set(adj_map))
        h_agree = _safe_div(sum(1 for u in h_common if h_map[u] == adj_map[u]), len(h_common))
        human_summary = {"status": "performed", "n": len(h_common), "agreement": h_agree}

    return {
        "paired_n": len(common),
        "raw_agreement": raw_agree,
        "cohens_kappa_3label": kappa,
        "kappa_status": "defined" if kappa is not None else "degenerate_zero_variance",
        "reviewer_a_distribution": {lbl: dist_a.get(lbl, 0) for lbl in ALLOWED_VERDICTS},
        "reviewer_b_distribution": {lbl: dist_b.get(lbl, 0) for lbl in ALLOWED_VERDICTS},
        "conditional_decided_n": len(decided_pairs),
        "conditional_decided_agreement": decided_agree,
        "adjudicated_n": len(adjudications or []),
        "human_validation": human_summary,
    }


def _normalize_span(text: str, alias_map: dict[str, str] | None = None) -> str:
    norm = re.sub(r"\s+", " ", text.strip().lower())
    if alias_map and norm in alias_map:
        return alias_map[norm]
    return norm


def _prf(tp: int, fp: int, fn: int) -> dict[str, Any]:
    p = _safe_div(tp, tp + fp)
    r = _safe_div(tp, tp + fn)
    f1 = _safe_div(2 * tp, 2 * tp + fp + fn)
    return {"tp": tp, "fp": fp, "fn": fn, "precision": p, "recall": r, "f1": f1}


def score_entity_mentions(
    gold_by_paper: dict[str, list[dict[str, str]]],
    pred_by_paper: dict[str, list[dict[str, str]]],
    *,
    mode: str = "normalized",
    alias_map: dict[str, str] | None = None,
    graph_admitted_by_paper: dict[str, list[dict[str, str]]] | None = None,
) -> dict[str, Any]:
    """Score entity mention extraction (exact or normalized one-to-one) separately from graph admission."""
    types = ("Method", "Task", "Dataset")
    counts = {t: Counter() for t in types}
    papers = sorted(set(gold_by_paper) | set(pred_by_paper))

    def _key(item: dict[str, str]) -> tuple[str, str]:
        span = item["span"] if mode == "exact" else _normalize_span(item["span"], alias_map)
        return (item["type"], span)

    for pid in papers:
        gold_unique = {_key(m) for m in gold_by_paper.get(pid, [])}
        pred_unique = {_key(m) for m in pred_by_paper.get(pid, [])}
        for t in types:
            g_t = {k for k in gold_unique if k[0] == t}
            p_t = {k for k in pred_unique if k[0] == t}
            tp = len(g_t & p_t)
            fp = len(p_t - g_t)
            fn = len(g_t - p_t)
            counts[t]["tp"] += tp
            counts[t]["fp"] += fp
            counts[t]["fn"] += fn

    per_type = {t: _prf(counts[t]["tp"], counts[t]["fp"], counts[t]["fn"]) for t in types}
    micro = _prf(
        sum(counts[t]["tp"] for t in types),
        sum(counts[t]["fp"] for t in types),
        sum(counts[t]["fn"] for t in types),
    )
    macro_p = [per_type[t]["precision"] for t in types if per_type[t]["precision"] is not None]
    macro_r = [per_type[t]["recall"] for t in types if per_type[t]["recall"] is not None]
    macro_f = [per_type[t]["f1"] for t in types if per_type[t]["f1"] is not None]

    admission_cov = None
    if graph_admitted_by_paper is not None:
        total_gold = 0
        admitted_gold = 0
        for pid in papers:
            g_set = {_key(m) for m in gold_by_paper.get(pid, [])}
            a_set = {_key(m) for m in graph_admitted_by_paper.get(pid, [])}
            total_gold += len(g_set)
            admitted_gold += len(g_set & a_set)
        admission_cov = {
            "gold_mentions": total_gold,
            "graph_admitted_matches": admitted_gold,
            "paper_level_graph_admission_coverage": _safe_div(admitted_gold, total_gold),
            "note": "Separate from mention extraction F1; reflects >=3-paper graph admission threshold.",
        }

    return {
        "mode": mode,
        "metric_unit": "unique_surface_type_per_paper",
        "estimand_scope": "unweighted_sample_descriptive_only",
        "paper_count": len(papers),
        "per_type": per_type,
        "micro": micro,
        "macro": {
            "precision": _safe_div(sum(macro_p), len(macro_p)),
            "recall": _safe_div(sum(macro_r), len(macro_r)),
            "f1": _safe_div(sum(macro_f), len(macro_f)),
        },
        "graph_admission_separation": admission_cov,
        "global_kg_recall": "not_measurable_from_abstract_sample_alone",
    }


def score_multilabel_topics(
    gold_by_paper: dict[str, set[str] | None],
    pred_by_paper: dict[str, set[str]],
    taxonomy_ids: list[str],
) -> dict[str, Any]:
    """Score multi-label 20-topic classification with explicit unreviewable and empty-gold handling."""
    if len(set(taxonomy_ids)) != len(taxonomy_ids):
        raise ValueError("Duplicate taxonomy ID")
    allowed = set(taxonomy_ids)
    if set(pred_by_paper) - set(gold_by_paper):
        raise ValueError("Prediction paper missing from reference frame")
    if any(set(labels or ()) - allowed for labels in [*gold_by_paper.values(), *pred_by_paper.values()]):
        raise ValueError("Unknown topic ID")
    per_topic_counts = {tid: Counter() for tid in taxonomy_ids}
    reviewed_papers = 0
    unreviewable_papers = 0
    empty_gold_papers = 0
    empty_pred_papers = 0

    for pid in sorted(gold_by_paper):
        gold = gold_by_paper[pid]
        if gold is None:
            unreviewable_papers += 1
            continue
        reviewed_papers += 1
        pred = pred_by_paper.get(pid, set())
        if not gold:
            empty_gold_papers += 1
        if not pred:
            empty_pred_papers += 1
        for tid in taxonomy_ids:
            in_g = tid in gold
            in_p = tid in pred
            if in_g and in_p:
                per_topic_counts[tid]["tp"] += 1
            elif in_p and not in_g:
                per_topic_counts[tid]["fp"] += 1
            elif in_g and not in_p:
                per_topic_counts[tid]["fn"] += 1

    per_topic = {
        tid: _prf(per_topic_counts[tid]["tp"], per_topic_counts[tid]["fp"], per_topic_counts[tid]["fn"])
        for tid in taxonomy_ids
    }
    micro = _prf(
        sum(per_topic_counts[t]["tp"] for t in taxonomy_ids),
        sum(per_topic_counts[t]["fp"] for t in taxonomy_ids),
        sum(per_topic_counts[t]["fn"] for t in taxonomy_ids),
    )
    macro_f = [per_topic[t]["f1"] for t in taxonomy_ids if per_topic[t]["f1"] is not None]

    return {
        "taxonomy_size": len(taxonomy_ids),
        "estimand_scope": "unweighted_sample_descriptive_only",
        "reviewed_papers": reviewed_papers,
        "unreviewable_papers": unreviewable_papers,
        "empty_gold_papers": empty_gold_papers,
        "empty_pred_papers": empty_pred_papers,
        "prediction_coverage": _safe_div(reviewed_papers - empty_pred_papers, reviewed_papers),
        "micro": micro,
        "macro_f1": _safe_div(sum(macro_f), len(macro_f)),
        "per_topic": per_topic,
    }


def score_author_identity_positions(
    packets: list[dict[str, Any]],
    verdicts: list[dict[str, Any]],
    *,
    independent_cluster_reference: dict[str, Any] | None = None,
    allow_incomplete: bool = False,
    strict: bool = True,
) -> dict[str, Any]:
    """Score accepted author position correctness; leave cluster recall/merge-split not_measured without reference."""
    res = score_claim_task(
        "author_identity_assignment",
        packets,
        verdicts,
        allow_incomplete=allow_incomplete,
        strict=strict,
    )
    res["global_identity_recall"] = "not_measured"
    res["cluster_merge_split_error"] = "not_measured"
    if independent_cluster_reference is not None:
        res["cluster_reference_note"] = "Reference supplied; cluster scoring not implemented."
    return res


def score_paired_comparison(
    baseline_rows: list[dict[str, Any]],
    candidate_rows: list[dict[str, Any]],
    *,
    bootstrap_seed: int = 20261212,
    bootstrap_replicates: int = 2000,
) -> dict[str, Any]:
    """Paired comparison on common unit IDs with McNemar counts and paired bootstrap CI."""
    base_map = {r["unit_id"]: r for r in baseline_rows if r.get("verdict") in {"CORRECT", "INCORRECT"}}
    cand_map = {r["unit_id"]: r for r in candidate_rows if r.get("verdict") in {"CORRECT", "INCORRECT"}}
    common = sorted(set(base_map) & set(cand_map))
    if not common:
        return {"common_n": 0, "paired_diff": None, "paired_ci_95": None}

    n10 = sum(1 for u in common if cand_map[u]["verdict"] == "CORRECT" and base_map[u]["verdict"] == "INCORRECT")
    n01 = sum(1 for u in common if cand_map[u]["verdict"] == "INCORRECT" and base_map[u]["verdict"] == "CORRECT")
    diffs = [
        (1.0 if cand_map[u]["verdict"] == "CORRECT" else 0.0)
        - (1.0 if base_map[u]["verdict"] == "CORRECT" else 0.0)
        for u in common
    ]
    mean_diff = sum(diffs) / len(diffs)

    rng = random.Random(bootstrap_seed)
    boot: list[float] = []
    n = len(diffs)
    for _ in range(bootstrap_replicates):
        s = sum(diffs[rng.randrange(n)] for _ in range(n)) / n
        boot.append(s)
    boot.sort()
    lo = boot[int(0.025 * (len(boot) - 1))]
    hi = boot[int(0.975 * (len(boot) - 1))]
    mcnemar_chi2 = (max(0, abs(n10 - n01) - 1) ** 2 / (n10 + n01)) if (n10 + n01) > 0 else 0.0

    return {
        "common_n": n,
        "candidate_only_correct": n10,
        "baseline_only_correct": n01,
        "paired_diff": mean_diff,
        "paired_ci_95": [lo, hi],
        "mcnemar_chi2_cc": mcnemar_chi2,
    }


# ---------------------------------------------------------------------------
# Phase 5.2: Occurrence-level entity scoring & design-weighted paper metrics
# ---------------------------------------------------------------------------

ALLOWED_ENTITY_TYPES = ("Method", "Task", "Dataset")
ALLOWED_ANNOTATION_STATUSES = ("complete", "partial", "unverifiable", "not_run")


def _validate_paper_mentions(
    mentions_by_paper: dict[str, list[dict[str, Any]]],
    texts_by_paper: dict[str, str],
    *,
    role: str,
    text_hashes_by_paper: dict[str, str] | None = None,
    expected_text_hashes_by_paper: dict[str, str] | None = None,
    require_text_hashes: bool = True,
) -> dict[str, list[tuple[str, int, int, str]]]:
    """Validate occurrence-level mentions (bounds, exact literal substring, type, no duplicates, text hashes)."""
    validated: dict[str, list[tuple[str, int, int, str]]] = {}
    for pid, items in mentions_by_paper.items():
        if pid not in texts_by_paper:
            raise ValueError(f"{role}: unknown paper_id {pid!r} not in text frame")
        text = texts_by_paper[pid]
        actual_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if require_text_hashes:
            if not text_hashes_by_paper or pid not in text_hashes_by_paper:
                raise ValueError(f"{role}: missing annotation_text_sha256 for {pid}")
        if text_hashes_by_paper is not None and pid in text_hashes_by_paper:
            supplied = text_hashes_by_paper[pid]
            if not _is_valid_sha256(supplied) or supplied != actual_hash:
                raise ValueError(f"{role}: annotation_text_sha256 mismatch for {pid}")
        if expected_text_hashes_by_paper is not None and pid in expected_text_hashes_by_paper:
            if actual_hash != expected_text_hashes_by_paper[pid]:
                raise ValueError(f"{role}: annotation_text does not match frozen manifest hash for {pid}")
        seen: set[tuple[str, int, int]] = set()
        out_list: list[tuple[str, int, int, str]] = []
        for m in items:
            etype = m.get("type")
            if etype not in ALLOWED_ENTITY_TYPES:
                raise ValueError(f"{role}: invalid entity type {etype!r} in {pid}")
            start = m.get("start")
            end = m.get("end")
            span_text = m.get("text")
            if not isinstance(start, int) or isinstance(start, bool) or not isinstance(end, int) or isinstance(end, bool) or start < 0 or end <= start or end > len(text):
                raise ValueError(f"{role}: invalid span bounds ({start}, {end}) for {pid} (len={len(text)})")
            if not isinstance(span_text, str) or text[start:end] != span_text:
                raise ValueError(
                    f"{role}: substring mismatch in {pid} at [{start}:{end}]: expected {text[start:end]!r}, got {span_text!r}"
                )
            key = (etype, start, end)
            if key in seen:
                raise ValueError(f"{role}: duplicate occurrence {key} in {pid}")
            seen.add(key)
            out_list.append((etype, start, end, span_text))
        validated[pid] = out_list
    return validated


def _span_iou(a_start: int, a_end: int, b_start: int, b_end: int) -> float:
    inter = max(0, min(a_end, b_end) - max(a_start, b_start))
    if inter == 0:
        return 0.0
    union = max(a_end, b_end) - min(a_start, b_start)
    return inter / union if union > 0 else 0.0


def _paper_occurrence_counts(
    gold_items: list[tuple[str, int, int, str]],
    pred_items: list[tuple[str, int, int, str]],
    *,
    mode: str,
    alias_map: dict[str, str] | None = None,
    relaxed_iou_threshold: float = 0.5,
) -> dict[str, dict[str, int]]:
    """Compute per-type TP/FP/FN for one paper under exact or one-to-one relaxed/normalized matching."""
    out: dict[str, dict[str, int]] = {}
    for t in ALLOWED_ENTITY_TYPES:
        g_t = [x for x in gold_items if x[0] == t]
        p_t = [x for x in pred_items if x[0] == t]
        if mode == "occurrence_exact":
            g_keys = {(x[1], x[2]) for x in g_t}
            p_keys = {(x[1], x[2]) for x in p_t}
            tp = len(g_keys & p_keys)
            fp = len(p_keys - g_keys)
            fn = len(g_keys - p_keys)
        elif mode == "occurrence_relaxed":
            # Deterministic greedy one-to-one matching by highest IoU (or normalized alias overlap)
            pairs: list[tuple[float, int, int]] = []
            for gi, gx in enumerate(g_t):
                g_norm = _normalize_span(gx[3], alias_map)
                for pi, px in enumerate(p_t):
                    iou = _span_iou(gx[1], gx[2], px[1], px[2])
                    p_norm = _normalize_span(px[3], alias_map)
                    if iou >= relaxed_iou_threshold:
                        pairs.append((iou + 1.0, gi, pi))
                    elif g_norm == p_norm and iou > 0.0:
                        pairs.append((0.5 + iou, gi, pi))
            pairs.sort(key=lambda r: (-r[0], r[1], r[2]))
            used_g: set[int] = set()
            used_p: set[int] = set()
            for _, gi, pi in pairs:
                if gi not in used_g and pi not in used_p:
                    used_g.add(gi)
                    used_p.add(pi)
            tp = len(used_g)
            fp = len(p_t) - tp
            fn = len(g_t) - tp
        else:
            raise ValueError(f"Unsupported occurrence scoring mode: {mode!r}")
        out[t] = {"tp": tp, "fp": fp, "fn": fn}
    return out


def score_occurrence_entity_mentions(
    gold_by_paper: dict[str, list[dict[str, Any]]],
    pred_by_paper: dict[str, list[dict[str, Any]]],
    texts_by_paper: dict[str, str],
    *,
    alias_map: dict[str, str] | None = None,
    relaxed_iou_threshold: float = 0.5,
    text_hashes_by_paper: dict[str, str] | None = None,
    expected_text_hashes_by_paper: dict[str, str] | None = None,
    require_text_hashes: bool = False,
    allow_missing_predictions: bool = False,
) -> dict[str, Any]:
    """Score exact occurrence-level mention extraction (primary) and relaxed one-to-one matching (secondary)."""
    if set(pred_by_paper) - set(gold_by_paper):
        raise ValueError("Prediction paper missing from reference frame")
    missing_preds = sorted(set(gold_by_paper) - set(pred_by_paper))
    if missing_preds and not allow_missing_predictions:
        raise ValueError(f"Missing prediction papers in occurrence scoring: {missing_preds}")
    g_val = _validate_paper_mentions(
        gold_by_paper,
        texts_by_paper,
        role="gold",
        text_hashes_by_paper=text_hashes_by_paper,
        expected_text_hashes_by_paper=expected_text_hashes_by_paper,
        require_text_hashes=require_text_hashes,
    )
    p_val = _validate_paper_mentions(
        pred_by_paper,
        texts_by_paper,
        role="pred",
        text_hashes_by_paper=text_hashes_by_paper,
        expected_text_hashes_by_paper=expected_text_hashes_by_paper,
        require_text_hashes=require_text_hashes,
    )

    papers = sorted(g_val)
    results: dict[str, Any] = {}
    for mode in ("occurrence_exact", "occurrence_relaxed"):
        counts = {t: Counter() for t in ALLOWED_ENTITY_TYPES}
        for pid in papers:
            pc = _paper_occurrence_counts(
                g_val[pid],
                p_val.get(pid, []),
                mode=mode,
                alias_map=alias_map,
                relaxed_iou_threshold=relaxed_iou_threshold,
            )
            for t in ALLOWED_ENTITY_TYPES:
                counts[t]["tp"] += pc[t]["tp"]
                counts[t]["fp"] += pc[t]["fp"]
                counts[t]["fn"] += pc[t]["fn"]

        per_type = {t: _prf(counts[t]["tp"], counts[t]["fp"], counts[t]["fn"]) for t in ALLOWED_ENTITY_TYPES}
        micro = _prf(
            sum(counts[t]["tp"] for t in ALLOWED_ENTITY_TYPES),
            sum(counts[t]["fp"] for t in ALLOWED_ENTITY_TYPES),
            sum(counts[t]["fn"] for t in ALLOWED_ENTITY_TYPES),
        )
        macro_p = [per_type[t]["precision"] for t in ALLOWED_ENTITY_TYPES if per_type[t]["precision"] is not None]
        macro_r = [per_type[t]["recall"] for t in ALLOWED_ENTITY_TYPES if per_type[t]["recall"] is not None]
        macro_f = [per_type[t]["f1"] for t in ALLOWED_ENTITY_TYPES if per_type[t]["f1"] is not None]
        results[mode] = {
            "per_type": per_type,
            "micro": micro,
            "macro": {
                "precision": _safe_div(sum(macro_p), len(macro_p)),
                "recall": _safe_div(sum(macro_r), len(macro_r)),
                "f1": _safe_div(sum(macro_f), len(macro_f)),
                "defined_types": len(macro_f),
                "undefined_types": [t for t in ALLOWED_ENTITY_TYPES if per_type[t]["f1"] is None],
            },
        }

    return {
        "metric_unit": "character_offset_occurrence",
        "offset_indexing": "unicode_codepoint_half_open",
        "estimand_scope": "unweighted_sample_descriptive_only",
        "paper_count": len(papers),
        "exact_occurrence": results["occurrence_exact"],
        "relaxed_one_to_one": results["occurrence_relaxed"],
        "relaxed_iou_threshold": relaxed_iou_threshold,
        "global_kg_recall": "not_measurable_from_abstract_sample_alone",
    }


def validate_paper_sample_design(design_rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Validate stratified paper sampling frame, uniqueness, weights, and stratum allocations."""
    if not design_rows:
        raise ValueError("Paper sample design cannot be empty")
    by_paper: dict[str, dict[str, Any]] = {}
    by_stratum: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for row in design_rows:
        pid = row.get("paper_id") or row.get("unit_id")
        if not pid or not isinstance(pid, str):
            raise ValueError("Missing paper_id in design row")
        if pid in by_paper:
            raise ValueError(f"Duplicate paper_id in sample design: {pid}")
        stratum = row.get("stratum")
        if not stratum or not isinstance(stratum, str):
            raise ValueError(f"Missing stratum for {pid}")
        w = row.get("design_weight")
        pi = row.get("inclusion_probability")
        pop = row.get("stratum_population_n")
        n = row.get("stratum_sample_n")
        if not isinstance(pop, int) or not isinstance(n, int) or n < 1 or n > pop:
            raise ValueError(f"Invalid stratum counts for {pid}: N={pop}, n={n}")
        if not isinstance(w, (int, float)) or not math.isfinite(float(w)) or float(w) <= 0:
            raise ValueError(f"Invalid design_weight for {pid}: {w}")
        expected_w = pop / n
        if not math.isclose(float(w), expected_w, rel_tol=1e-10):
            raise ValueError(f"Design weight mismatch for {pid}: {w} != {expected_w}")
        if pi is not None and not math.isclose(float(pi), n / pop, rel_tol=1e-10):
            raise ValueError(f"Inclusion probability mismatch for {pid}: {pi} != {n / pop}")
        norm_row = dict(row)
        norm_row["paper_id"] = pid
        norm_row["design_weight"] = float(w)
        by_paper[pid] = norm_row
        by_stratum[stratum].append(norm_row)

    for stratum, group in by_stratum.items():
        pop = group[0]["stratum_population_n"]
        n = group[0]["stratum_sample_n"]
        if len(group) != n:
            raise ValueError(f"Stratum {stratum} sample count mismatch: len={len(group)} != n_h={n}")
        if any(r["stratum_population_n"] != pop or r["stratum_sample_n"] != n for r in group):
            raise ValueError(f"Inconsistent stratum metadata within {stratum}")

    return by_paper


def _weighted_prf_with_linearized_ci(
    rows: list[dict[str, Any]],
    tp_key: str = "tp",
    fp_key: str = "fp",
    fn_key: str = "fn",
) -> dict[str, Any]:
    """Compute design-weighted P/R/F1 via ratio-of-totals and stratified SRSWOR linearization."""
    p_est = _stratified_srswor_ratio_estimate(rows, lambda r: r[tp_key], lambda r: r[tp_key] + r[fp_key])
    r_est = _stratified_srswor_ratio_estimate(rows, lambda r: r[tp_key], lambda r: r[tp_key] + r[fn_key])
    f1_est = _stratified_srswor_ratio_estimate(
        rows, lambda r: 2.0 * r[tp_key], lambda r: 2.0 * r[tp_key] + r[fp_key] + r[fn_key]
    )

    uw_tp = sum(r[tp_key] for r in rows)
    uw_fp = sum(r[fp_key] for r in rows)
    uw_fn = sum(r[fn_key] for r in rows)
    return {
        "weighted": {
            "precision": p_est["estimate"],
            "precision_ci_95": p_est["ci_95"],
            "precision_ci_withheld_reason": p_est["ci_withheld_reason"],
            "recall": r_est["estimate"],
            "recall_ci_95": r_est["ci_95"],
            "recall_ci_withheld_reason": r_est["ci_withheld_reason"],
            "f1": f1_est["estimate"],
            "f1_ci_95": f1_est["ci_95"],
            "f1_ci_withheld_reason": f1_est["ci_withheld_reason"],
            "singleton_noncensus_strata": sorted(
                set(p_est["singleton_noncensus_strata"])
                | set(r_est["singleton_noncensus_strata"])
                | set(f1_est["singleton_noncensus_strata"])
            ),
        },
        "unweighted_sample_descriptive": _prf(uw_tp, uw_fp, uw_fn),
    }


def score_weighted_paper_entities(
    design_rows: list[dict[str, Any]],
    gold_records: dict[str, dict[str, Any]],
    pred_records: dict[str, dict[str, Any]],
    texts_by_paper: dict[str, str],
    *,
    mode: str = "occurrence_exact",
    alias_map: dict[str, str] | None = None,
    relaxed_iou_threshold: float = 0.5,
    allow_incomplete: bool = False,
    strict: bool = True,
    expected_text_hashes_by_paper: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Design-weighted paper-level entity mention P/R/F1 and uncertainty for stratified probability sample."""
    design_by_pid = validate_paper_sample_design(design_rows)
    frame_ids = set(design_by_pid)
    if set(gold_records) - frame_ids:
        raise ValueError("Gold reference contains paper_id outside frozen sample frame")
    if set(pred_records) - frame_ids:
        raise ValueError("Prediction records contain paper_id outside frozen sample frame")

    status_counts: Counter[str] = Counter()
    complete_gold_mentions: dict[str, list[dict[str, Any]]] = {}
    complete_pred_mentions: dict[str, list[dict[str, Any]]] = {}
    gold_text_hashes: dict[str, str] = {}
    pred_text_hashes: dict[str, str] = {}
    missing_pred_n = 0
    incompatible_pred_n = 0
    invalid_gold_hash_n = 0
    empty_gold_n = 0
    empty_pred_n = 0

    for pid in sorted(frame_ids):
        if pid not in texts_by_paper:
            raise ValueError(f"Missing text for sampled paper {pid}")
        actual_text_sha = hashlib.sha256(texts_by_paper[pid].encode("utf-8")).hexdigest()
        if expected_text_hashes_by_paper is not None:
            if pid not in expected_text_hashes_by_paper or actual_text_sha != expected_text_hashes_by_paper[pid]:
                raise ValueError(f"Paper text does not match frozen expected SHA-256 for {pid}")

        g_rec = gold_records.get(pid)
        p_rec = pred_records.get(pid)
        g_status = (g_rec or {}).get("annotation_status", "not_run")
        if g_status not in ALLOWED_ANNOTATION_STATUSES:
            raise ValueError(f"Invalid annotation_status {g_status!r} for {pid}")
        status_counts[g_status] += 1

        g_hash = (g_rec or {}).get("annotation_text_sha256")
        if strict and g_rec is not None:
            if not _is_valid_sha256(g_hash) or g_hash != actual_text_sha:
                invalid_gold_hash_n += 1
        if g_hash:
            gold_text_hashes[pid] = g_hash

        if p_rec is None:
            p_bad = True
            missing_pred_n += 1
        else:
            p_status = p_rec.get("status")
            p_mentions = p_rec.get("mentions")
            p_hash = p_rec.get("annotation_text_sha256")
            if strict:
                p_status_ok = p_status in ALLOWED_ENTITY_PRED_STATUSES
                p_hash_ok = _is_valid_sha256(p_hash) and p_hash == actual_text_sha
            else:
                p_status_ok = p_status not in {"missing", "missing_artifact", "incompatible_text_snapshot", "offset_mismatch", "candidate_id_mismatch"}
                p_hash_ok = (p_hash is None) or (p_hash == actual_text_sha)
            p_bad = (not p_status_ok) or (not p_hash_ok) or (not isinstance(p_mentions, list))
            if p_bad:
                incompatible_pred_n += 1
            elif p_hash:
                pred_text_hashes[pid] = p_hash

        if g_status == "complete":
            g_ents = g_rec.get("entities")
            if not isinstance(g_ents, list):
                raise ValueError(f"Complete annotation for {pid} has non-list entities")
            if len(g_ents) == 0:
                empty_gold_n += 1
            if not p_bad:
                p_ents = p_rec["mentions"]
                if len(p_ents) == 0:
                    empty_pred_n += 1
                complete_gold_mentions[pid] = g_ents
                complete_pred_mentions[pid] = p_ents

    is_complete = (
        status_counts["complete"] == len(frame_ids)
        and missing_pred_n == 0
        and incompatible_pred_n == 0
        and invalid_gold_hash_n == 0
    )
    diagnostics = {
        "planned_papers": len(frame_ids),
        "annotation_status_counts": dict(sorted(status_counts.items())),
        "missing_predictions": missing_pred_n,
        "incompatible_predictions": incompatible_pred_n,
        "missing_or_incompatible_predictions": missing_pred_n + incompatible_pred_n,
        "invalid_gold_text_hashes": invalid_gold_hash_n,
        "empty_complete_gold_papers": empty_gold_n,
        "empty_pred_papers": empty_pred_n,
    }

    if not is_complete and not allow_incomplete:
        return {
            "status": "incomplete",
            "publishable": False,
            "metric_unit": mode,
            "diagnostics": diagnostics,
            "complete_case_validity_conditions": (
                "Complete-case estimates are only valid under MCAR within strata or if non-complete papers "
                "are explicitly modeled; withheld until all sampled papers have complete references and compatible predictions."
            ),
            "micro": None,
            "per_type": None,
            "macro": None,
        }

    g_val = _validate_paper_mentions(
        complete_gold_mentions,
        texts_by_paper,
        role="gold",
        text_hashes_by_paper=gold_text_hashes,
        expected_text_hashes_by_paper=expected_text_hashes_by_paper,
        require_text_hashes=strict,
    )
    p_val = _validate_paper_mentions(
        complete_pred_mentions,
        texts_by_paper,
        role="pred",
        text_hashes_by_paper=pred_text_hashes,
        expected_text_hashes_by_paper=expected_text_hashes_by_paper,
        require_text_hashes=strict,
    )

    eval_pids = sorted(complete_gold_mentions)
    if not eval_pids:
        return {
            "status": "incomplete",
            "publishable": False,
            "metric_unit": mode,
            "diagnostics": diagnostics,
            "micro": None,
            "per_type": None,
            "macro": None,
        }

    micro_rows: list[dict[str, Any]] = []
    type_rows: dict[str, list[dict[str, Any]]] = {t: [] for t in ALLOWED_ENTITY_TYPES}
    scope_rows: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for pid in eval_pids:
        drow = design_by_pid[pid]
        pc = _paper_occurrence_counts(
            g_val[pid], p_val[pid], mode=mode, alias_map=alias_map, relaxed_iou_threshold=relaxed_iou_threshold
        )
        tot_tp = sum(pc[t]["tp"] for t in ALLOWED_ENTITY_TYPES)
        tot_fp = sum(pc[t]["fp"] for t in ALLOWED_ENTITY_TYPES)
        tot_fn = sum(pc[t]["fn"] for t in ALLOWED_ENTITY_TYPES)
        base = {
            "paper_id": pid,
            "stratum": drow["stratum"],
            "stratum_population_n": drow["stratum_population_n"],
            "stratum_sample_n": drow["stratum_sample_n"],
            "design_weight": drow["design_weight"],
        }
        mrow = {**base, "tp": tot_tp, "fp": tot_fp, "fn": tot_fn}
        micro_rows.append(mrow)
        scope = gold_records[pid].get("text_scope", "unknown")
        scope_rows[scope].append(mrow)
        for t in ALLOWED_ENTITY_TYPES:
            type_rows[t].append({**base, **pc[t]})

    # If allow_incomplete=True with partial papers, stratum_sample_n in _stratified_srswor_ratio_estimate
    # would fail unless we only compute point estimates when incomplete.
    if not is_complete:
        w_tp = sum(r["design_weight"] * r["tp"] for r in micro_rows)
        w_fp = sum(r["design_weight"] * r["fp"] for r in micro_rows)
        w_fn = sum(r["design_weight"] * r["fn"] for r in micro_rows)
        return {
            "status": "partial_diagnostic_only",
            "publishable": False,
            "metric_unit": mode,
            "diagnostics": diagnostics,
            "complete_case_validity_conditions": "Diagnostic complete-case subset only; missing papers not ignorable without justification.",
            "micro": {
                "weighted_point_estimate_only": {
                    "precision": _safe_div(w_tp, w_tp + w_fp),
                    "recall": _safe_div(w_tp, w_tp + w_fn),
                    "f1": _safe_div(2.0 * w_tp, 2.0 * w_tp + w_fp + w_fn),
                },
                "unweighted_sample_descriptive": _prf(sum(r["tp"] for r in micro_rows), sum(r["fp"] for r in micro_rows), sum(r["fn"] for r in micro_rows)),
            },
        }

    micro_res = _weighted_prf_with_linearized_ci(micro_rows)
    per_type_res = {t: _weighted_prf_with_linearized_ci(type_rows[t]) for t in ALLOWED_ENTITY_TYPES}

    macro_p = [per_type_res[t]["weighted"]["precision"] for t in ALLOWED_ENTITY_TYPES if per_type_res[t]["weighted"]["precision"] is not None]
    macro_r = [per_type_res[t]["weighted"]["recall"] for t in ALLOWED_ENTITY_TYPES if per_type_res[t]["weighted"]["recall"] is not None]
    macro_f = [per_type_res[t]["weighted"]["f1"] for t in ALLOWED_ENTITY_TYPES if per_type_res[t]["weighted"]["f1"] is not None]
    undef_f = [t for t in ALLOWED_ENTITY_TYPES if per_type_res[t]["weighted"]["f1"] is None]

    subgroups = {}
    for scope, srows in sorted(scope_rows.items()):
        w_tp = sum(r["design_weight"] * r["tp"] for r in srows)
        w_fp = sum(r["design_weight"] * r["fp"] for r in srows)
        w_fn = sum(r["design_weight"] * r["fn"] for r in srows)
        subgroups[scope] = {
            "paper_count": len(srows),
            "weighted": {
                "precision": _safe_div(w_tp, w_tp + w_fp),
                "recall": _safe_div(w_tp, w_tp + w_fn),
                "f1": _safe_div(2.0 * w_tp, 2.0 * w_tp + w_fp + w_fn),
            },
            "unweighted_sample_descriptive": _prf(sum(r["tp"] for r in srows), sum(r["fp"] for r in srows), sum(r["fn"] for r in srows)),
        }

    return {
        "status": "scored",
        "publishable": True,
        "metric_unit": mode,
        "offset_indexing": "unicode_codepoint_half_open",
        "estimand_scope": "corpus_paper_frame_title_and_approved_abstract",
        "diagnostics": diagnostics,
        "micro": micro_res,
        "per_type": per_type_res,
        "macro": {
            "precision_defined_mean": _safe_div(sum(macro_p), len(macro_p)),
            "recall_defined_mean": _safe_div(sum(macro_r), len(macro_r)),
            "f1_defined_mean": _safe_div(sum(macro_f), len(macro_f)),
            "defined_types_count": len(macro_f),
            "undefined_f1_types": undef_f,
        },
        "text_scope_subgroups": subgroups,
        "ci_method": "stratified_srswor_ratio_linearization_95",
        "global_kg_recall": "not_measurable_from_abstract_sample_alone",
        "uncertainty_note": (
            "Design-based intervals condition on fixed reference annotations; exclude annotator error. "
            "Singleton noncensus strata withhold CIs rather than merging strata post hoc."
        ),
    }


def score_weighted_paper_topics(
    design_rows: list[dict[str, Any]],
    gold_records: dict[str, dict[str, Any]],
    pred_records: dict[str, dict[str, Any]],
    taxonomy_leaf_ids: list[str],
    *,
    allow_incomplete: bool = False,
    strict: bool = True,
    texts_by_paper: dict[str, str] | None = None,
    expected_text_hashes_by_paper: dict[str, str] | None = None,
    expected_text_hashes_manifest_sha256: str | None = None,
) -> dict[str, Any]:
    """Design-weighted multi-label 16-leaf topic P/R/F1, coverage, and uncertainty."""
    if len(set(taxonomy_leaf_ids)) != len(taxonomy_leaf_ids):
        raise ValueError("Duplicate taxonomy leaf ID")
    allowed = set(taxonomy_leaf_ids)
    design_by_pid = validate_paper_sample_design(design_rows)
    frame_ids = set(design_by_pid)
    if set(gold_records) - frame_ids:
        raise ValueError("Gold topic reference contains paper_id outside frozen sample frame")
    if set(pred_records) - frame_ids:
        raise ValueError("Topic predictions contain paper_id outside frozen sample frame")

    if strict:
        if texts_by_paper is None and expected_text_hashes_by_paper is None:
            raise ValueError(
                "Strict topic scoring requires texts_by_paper and/or manifest-bound "
                "expected_text_hashes_by_paper for every sampled paper"
            )
        if texts_by_paper is None and expected_text_hashes_by_paper is not None:
            if not _is_valid_sha256(expected_text_hashes_manifest_sha256):
                raise ValueError(
                    "Strict topic scoring with expected_text_hashes_by_paper alone requires "
                    "a valid expected_text_hashes_manifest_sha256 binding"
                )

    status_counts: Counter[str] = Counter()
    complete_pids: list[str] = []
    missing_pred_n = 0
    incompatible_pred_n = 0
    invalid_gold_hash_n = 0
    empty_gold_n = 0
    empty_pred_n = 0

    for pid in sorted(frame_ids):
        expected_sha: str | None = None
        if texts_by_paper is not None:
            if pid not in texts_by_paper or not isinstance(texts_by_paper[pid], str):
                raise ValueError(f"Missing text for sampled paper {pid}")
            expected_sha = hashlib.sha256(texts_by_paper[pid].encode("utf-8")).hexdigest()
        if expected_text_hashes_by_paper is not None:
            if pid not in expected_text_hashes_by_paper:
                raise ValueError(f"Missing expected hash for sampled paper {pid}")
            exp_val = expected_text_hashes_by_paper[pid]
            if not _is_valid_sha256(exp_val):
                raise ValueError(f"Invalid expected text SHA-256 for sampled paper {pid}")
            if expected_sha is not None and expected_sha != exp_val:
                raise ValueError(f"Paper text does not match frozen expected SHA-256 for {pid}")
            expected_sha = exp_val

        g_rec = gold_records.get(pid)
        p_rec = pred_records.get(pid)
        g_status = (g_rec or {}).get("annotation_status", "not_run")
        if g_status not in ALLOWED_ANNOTATION_STATUSES:
            raise ValueError(f"Invalid annotation_status {g_status!r} for {pid}")
        status_counts[g_status] += 1

        if strict and g_rec is not None:
            g_hash = g_rec.get("annotation_text_sha256")
            if not _is_valid_sha256(g_hash) or expected_sha is None or g_hash != expected_sha:
                invalid_gold_hash_n += 1

        if p_rec is None:
            p_bad = True
            missing_pred_n += 1
        else:
            p_status = p_rec.get("status")
            p_topics_raw = p_rec.get("topics")
            p_hash = p_rec.get("annotation_text_sha256")
            if strict:
                p_status_ok = p_status in ALLOWED_TOPIC_PRED_STATUSES
                p_hash_ok = expected_sha is not None and _is_valid_sha256(p_hash) and p_hash == expected_sha
            else:
                p_status_ok = p_status not in {"missing", "missing_artifact", "incompatible_text_snapshot"}
                p_hash_ok = True
            p_bad = (not p_status_ok) or (not p_hash_ok) or (not isinstance(p_topics_raw, list))
            if p_bad:
                incompatible_pred_n += 1

        if g_status == "complete":
            g_topics = g_rec.get("topics")
            if not isinstance(g_topics, list):
                raise ValueError(f"Complete topic annotation for {pid} has non-list topics")
            if len(set(g_topics)) != len(g_topics):
                raise ValueError(f"Duplicate gold topic IDs in {pid}")
            if set(g_topics) - allowed:
                raise ValueError(f"Non-leaf or unknown gold topic ID in {pid}: {sorted(set(g_topics) - allowed)}")
            if len(g_topics) == 0:
                empty_gold_n += 1
            if not p_bad:
                p_topics = p_rec["topics"]
                if len(set(p_topics)) != len(p_topics):
                    raise ValueError(f"Duplicate pred topic IDs in {pid}")
                if set(p_topics) - allowed:
                    raise ValueError(f"Non-leaf or unknown pred topic ID in {pid}: {sorted(set(p_topics) - allowed)}")
                if len(p_topics) == 0:
                    empty_pred_n += 1
                complete_pids.append(pid)

    is_complete = (
        status_counts["complete"] == len(frame_ids)
        and missing_pred_n == 0
        and incompatible_pred_n == 0
        and invalid_gold_hash_n == 0
    )
    diagnostics = {
        "planned_papers": len(frame_ids),
        "taxonomy_leaf_count": len(taxonomy_leaf_ids),
        "annotation_status_counts": dict(sorted(status_counts.items())),
        "missing_predictions": missing_pred_n,
        "incompatible_predictions": incompatible_pred_n,
        "invalid_gold_text_hashes": invalid_gold_hash_n,
        "empty_complete_gold_papers": empty_gold_n,
        "empty_pred_papers": empty_pred_n,
    }

    if not is_complete and not allow_incomplete:
        return {
            "status": "incomplete",
            "publishable": False,
            "diagnostics": diagnostics,
            "complete_case_validity_conditions": (
                "Withheld until all sampled papers have complete 16-leaf references and predictions."
            ),
            "micro": None,
            "per_leaf": None,
            "macro": None,
        }

    if not complete_pids or not is_complete:
        return {
            "status": "partial_diagnostic_only" if complete_pids else "incomplete",
            "publishable": False,
            "diagnostics": diagnostics,
            "micro": None,
        }

    micro_rows: list[dict[str, Any]] = []
    leaf_rows: dict[str, list[dict[str, Any]]] = {tid: [] for tid in taxonomy_leaf_ids}
    cov_rows: list[dict[str, Any]] = []

    for pid in complete_pids:
        drow = design_by_pid[pid]
        g_set = set(gold_records[pid]["topics"])
        p_set = set(pred_records[pid]["topics"])
        base = {
            "paper_id": pid,
            "stratum": drow["stratum"],
            "stratum_population_n": drow["stratum_population_n"],
            "stratum_sample_n": drow["stratum_sample_n"],
            "design_weight": drow["design_weight"],
        }
        cov_rows.append({**base, "has_pred": int(len(p_set) > 0), "has_gold": int(len(g_set) > 0)})
        tp_sum = len(g_set & p_set)
        fp_sum = len(p_set - g_set)
        fn_sum = len(g_set - p_set)
        micro_rows.append({**base, "tp": tp_sum, "fp": fp_sum, "fn": fn_sum})
        for tid in taxonomy_leaf_ids:
            in_g = tid in g_set
            in_p = tid in p_set
            leaf_rows[tid].append({
                **base,
                "tp": int(in_g and in_p),
                "fp": int(in_p and not in_g),
                "fn": int(in_g and not in_p),
            })

    micro_res = _weighted_prf_with_linearized_ci(micro_rows)
    per_leaf = {tid: _weighted_prf_with_linearized_ci(leaf_rows[tid]) for tid in taxonomy_leaf_ids}

    macro_p = [per_leaf[t]["weighted"]["precision"] for t in taxonomy_leaf_ids if per_leaf[t]["weighted"]["precision"] is not None]
    macro_r = [per_leaf[t]["weighted"]["recall"] for t in taxonomy_leaf_ids if per_leaf[t]["weighted"]["recall"] is not None]
    macro_f = [per_leaf[t]["weighted"]["f1"] for t in taxonomy_leaf_ids if per_leaf[t]["weighted"]["f1"] is not None]
    undef_leaves = [t for t in taxonomy_leaf_ids if per_leaf[t]["weighted"]["f1"] is None]

    pred_cov_est = _stratified_srswor_ratio_estimate(cov_rows, lambda r: r["has_pred"], lambda r: 1)
    gold_cov_est = _stratified_srswor_ratio_estimate(cov_rows, lambda r: r["has_gold"], lambda r: 1)

    return {
        "status": "scored",
        "publishable": True,
        "estimand_scope": "corpus_paper_frame_16_assignable_leaves",
        "diagnostics": diagnostics,
        "prediction_coverage": {
            "weighted": pred_cov_est["estimate"],
            "weighted_ci_95": pred_cov_est["ci_95"],
            "ci_withheld_reason": pred_cov_est["ci_withheld_reason"],
            "unweighted": _safe_div(len(complete_pids) - empty_pred_n, len(complete_pids)),
        },
        "gold_nonempty_rate": {
            "weighted": gold_cov_est["estimate"],
            "unweighted": _safe_div(len(complete_pids) - empty_gold_n, len(complete_pids)),
        },
        "micro": micro_res,
        "per_leaf": per_leaf,
        "macro": {
            "precision_defined_mean": _safe_div(sum(macro_p), len(macro_p)),
            "recall_defined_mean": _safe_div(sum(macro_r), len(macro_r)),
            "f1_defined_mean": _safe_div(sum(macro_f), len(macro_f)),
            "defined_leaves_count": len(macro_f),
            "undefined_f1_leaves": undef_leaves,
        },
        "ci_method": "stratified_srswor_ratio_linearization_95",
        "uncertainty_note": (
            "Design-based intervals condition on fixed reference topic labels; exclude annotator error. "
            "Singleton noncensus strata withhold CIs rather than merging strata post hoc."
        ),
    }
