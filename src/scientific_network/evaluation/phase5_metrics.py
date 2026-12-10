"""Deterministic metric engine, verdict validator, and uncertainty estimators for Phase 5."""

from __future__ import annotations

import math
import random
import re
from collections import Counter, defaultdict
from typing import Any

from scientific_network.evaluation.edge_audit import cohens_kappa
from scientific_network.evaluation.precision import precision_interval

ALLOWED_VERDICTS = ("CORRECT", "INCORRECT", "UNVERIFIABLE")
NON_VERDICT_STATES = ("MISSING", "INVALID", "NOT_RUN")


def _safe_div(num: float, den: float) -> float | None:
    return (num / den) if den > 0 else None


def validate_verdict_records(
    packets: list[dict[str, Any]],
    verdicts: list[dict[str, Any]],
    *,
    require_complete: bool = True,
) -> dict[str, Any]:
    """Validate reviewer verdict records against frozen packets and evidence references."""
    packets_by_id = {p["unit_id"]: p for p in packets}
    if len(packets_by_id) != len(packets):
        raise ValueError("Duplicate packet unit_id")
    verdicts_by_id: dict[str, dict[str, Any]] = {}
    errors: list[dict[str, str]] = []
    invalid_ids: set[str] = set()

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

        # Validate evidence_refs against packet supplied evidence
        pkt = packets_by_id[uid]
        supplied_ev = {ev["evidence_id"] for ev in pkt.get("evidence", [])}
        refs = rec.get("evidence_refs", [])
        if not isinstance(refs, list) or any(not isinstance(ref, str) for ref in refs):
            errors.append({"unit_id": uid, "error": "evidence_refs_not_list"})
            invalid_ids.add(uid)
            continue
        bad_refs = [r for r in refs if r not in supplied_ev]
        if bad_refs:
            errors.append({"unit_id": uid, "error": f"fabricated_evidence_refs:{bad_refs}"})
            invalid_ids.add(uid)
            continue

        if v in {"CORRECT", "INCORRECT"} and not refs:
            errors.append({"unit_id": uid, "error": "missing_evidence_refs_for_decided_verdict"})
            invalid_ids.add(uid)
            continue

        if pkt.get("task") == "organization_sector" and pkt.get("claim", {}).get("stated_sector") == "unknown" and v != "UNVERIFIABLE":
            errors.append({"unit_id": uid, "error": "unknown_sector_is_abstention"})
            invalid_ids.add(uid)
        if any(not isinstance(rec.get(k), str) or not rec[k].strip() for k in ("reason_code", "justification")):
            errors.append({"unit_id": uid, "error": "missing_reason_code_or_justification"})
            invalid_ids.add(uid)

        meta = rec.get("reviewer_metadata") or {}
        required_meta = ("reviewer_id", "model_family", "model_id", "provider", "run_id", "timestamp")
        if not isinstance(meta, dict) or any(not isinstance(meta.get(k), str) or not meta[k].strip() for k in required_meta):
            errors.append({"unit_id": uid, "error": "incomplete_reviewer_metadata"})
            invalid_ids.add(uid)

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


def _stratified_srs_ratio_ci(rows, numerator, denominator):
    """Approximate design-based ratio CI for stratified SRS without replacement.

    Conditional on fixed reviewer labels. A singleton noncensus stratum does not
    identify its within-stratum variance, so withhold rather than invent a CI.
    """
    if not rows:
        return None
    groups = defaultdict(list)
    for row in rows:
        groups[row["stratum"]].append(row)
    num = sum(float(row["design_weight"]) * numerator(row) for row in rows)
    den = sum(float(row["design_weight"]) * denominator(row) for row in rows)
    if not den:
        return None
    estimate = num / den
    variance = 0.0
    for group in groups.values():
        pop = group[0]["stratum_population_n"]
        n = group[0]["stratum_sample_n"]
        if not isinstance(pop, int) or not isinstance(n, int) or n < 1 or n > pop or len(group) != n:
            raise ValueError("Incomplete or invalid stratum design")
        if any(row["stratum_population_n"] != pop or row["stratum_sample_n"] != n
               or not math.isclose(row["design_weight"], pop / n, rel_tol=1e-10) for row in group):
            raise ValueError("Inconsistent stratum population, allocation or weight")
        if n == pop:
            continue
        if n == 1:
            return None
        residual = [numerator(row) - estimate * denominator(row) for row in group]
        mean = sum(residual) / n
        sample_var = sum((value - mean) ** 2 for value in residual) / (n - 1)
        variance += pop * pop * (1.0 - n / pop) * sample_var / n
    half_width = 1.959963984540054 * math.sqrt(variance) / den
    return [max(0.0, estimate - half_width), min(1.0, estimate + half_width)]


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
) -> dict[str, Any]:
    """Score a single claim task with state conservation, bounds, and design-appropriate intervals."""
    val = validate_verdict_records(packets, verdicts, require_complete=not allow_incomplete)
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
    has_design = bool(eval_rows) and all(r["stratum_population_n"] is not None and
                                       r["stratum_sample_n"] is not None for r in eval_rows)
    n_strata = len({r["stratum"] for r in eval_rows})
    if not val["is_complete"]:
        ci_method = "unavailable_incomplete"
        decided_ci = verified_ci = None
    elif is_census:
        ci_method = "census_zero_sampling_variance"
        decided_ci = [unweighted_decided_prec, unweighted_decided_prec] if unweighted_decided_prec is not None else None
        verified_ci = [unweighted_verified_frac, unweighted_verified_frac] if unweighted_verified_frac is not None else None
    elif has_design and (n_strata > 1 or not equal_weights):
        ci_method = "stratified_srswor_ratio_linearization_95"
        decided_ci = _stratified_srs_ratio_ci(
            eval_rows, lambda r: int(r["verdict"] == "CORRECT"),
            lambda r: int(r["verdict"] != "UNVERIFIABLE"))
        verified_ci = _stratified_srs_ratio_ci(
            eval_rows, lambda r: int(r["verdict"] == "CORRECT"), lambda r: 1)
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
) -> dict[str, Any]:
    """Score accepted author position correctness; leave cluster recall/merge-split not_measured without reference."""
    res = score_claim_task(
        "author_identity_assignment",
        packets,
        verdicts,
        allow_incomplete=allow_incomplete,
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
