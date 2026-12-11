"""Aggregate three independent topic reviews using the frozen paper design."""

from __future__ import annotations

from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

from .edge_audit import cohens_kappa
from .phase5_metrics import _stratified_srswor_ratio_estimate
from .phase5_parallel import atomic_write_private_json, atomic_write_private_text, sha256_file
from .phase5_topic_protocol import MODELS, VERDICTS


def vote(verdicts: list[str], required: int = 2) -> str:
    if len(verdicts) != 3:
        return "PENDING"
    label, count = Counter(verdicts).most_common(1)[0]
    return label if count >= required else "UNRESOLVED"


def agreement(reviews: dict[str, dict[str, str]]) -> dict:
    providers = tuple(MODELS)
    complete = [[r[p] for p in providers] for r in reviews.values() if all(p in r for p in providers)]
    n = len(complete)
    observed = None
    expected = None
    fleiss = None
    if n:
        counts = Counter(label for row in complete for label in row)
        observed = sum(sum(v * (v - 1) for v in Counter(row).values()) for row in complete) / (6 * n)
        expected = sum((counts[label] / (3 * n)) ** 2 for label in VERDICTS)
        if expected < 1:
            fleiss = (observed - expected) / (1 - expected)

    pairs = {}
    for p, q in combinations(providers, 2):
        matched = [(r[p], r[q]) for r in reviews.values() if p in r and q in r]
        kappa = cohens_kappa(matched)
        pairs[f"{p}/{q}"] = {
            "paired_n": len(matched),
            "observed_agreement": sum(a == b for a, b in matched) / len(matched) if matched else None,
            "cohens_kappa": kappa,
            "withheld_reason": None if kappa is not None else
            ("degenerate_marginals" if matched else "no_paired_reviews"),
        }
    unanimous_n = sum(len(set(row)) == 1 for row in complete)
    return {
        "complete_triplets": n, "fleiss_kappa": fleiss, "fleiss_observed_agreement": observed,
        "fleiss_expected_agreement": expected,
        "fleiss_withheld_reason": None if fleiss is not None else
        ("degenerate_marginals" if n else "no_complete_triplets"),
        "pairwise": pairs, "unanimous_n": unanimous_n,
        "unanimity_rate": unanimous_n / n if n else None,
        "reviewers": {
            p: {label: sum(r.get(p) == label for r in reviews.values()) for label in VERDICTS}
            for p in providers
        },
    }


METRICS = {
    "conditional_verified_precision": ("SUPPORTED", "DECIDED"),
    "verification_coverage": ("DECIDED", "TOTAL"),
    "unverifiable_rate": ("UNVERIFIABLE", "TOTAL"),
    "unresolved_rate": ("UNRESOLVED", "TOTAL"),
    "confirmed_support_rate": ("SUPPORTED", "TOTAL"),
}
LABELS = (*VERDICTS, "UNRESOLVED", "PENDING")


def cluster_metrics(design: list[dict], by_paper: dict[str, Counter]) -> dict:
    totals = Counter()
    rows = []
    for paper in design:
        counts = by_paper.get(paper["paper_id"], Counter())
        totals.update(counts)
        # These entire frame strata have zero candidates by definition. Their residuals
        # are known zero even when n_h=1, so they contribute no totals or variance.
        if paper["stratum"].endswith("__topic_0"):
            if sum(counts.values()):
                raise ValueError("candidate assigned to a structural-zero paper stratum")
            continue
        rows.append({
            **paper, **{label: counts[label] for label in LABELS},
            "TOTAL": sum(counts.values()), "DECIDED": counts["SUPPORTED"] + counts["NOT_SUPPORTED"],
        })

    n = sum(totals.values())
    totals["TOTAL"] = n
    totals["DECIDED"] = totals["SUPPORTED"] + totals["NOT_SUPPORTED"]
    weighted, unweighted = {}, {}
    for name, (num, den) in METRICS.items():
        withheld = "incomplete_reviewer_triplets" if totals["PENDING"] else (
            "zero_candidate_assignments" if not n else None
        )
        unweighted[name] = {
            "estimate": totals[num] / totals[den] if not withheld and totals[den] else None,
            "numerator": totals[num], "denominator": totals[den],
            "withheld_reason": withheld or ("zero_denominator" if not totals[den] else None),
        }
        if withheld:
            weighted[name] = {"estimate": None, "se": None, "ci_95": None, "ci_withheld_reason": withheld}
        else:
            estimate = _stratified_srswor_ratio_estimate(rows, lambda r: r[num], lambda r: r[den])
            if estimate["se"] == 0 and any(r["stratum_sample_n"] < r["stratum_population_n"] for r in rows):
                estimate["ci_95"] = None
                estimate["ci_withheld_reason"] = "zero_observed_linearized_variance_in_noncensus_design"
            weighted[name] = estimate
    return {
        "counts": {label: totals[label] for label in (*LABELS, "TOTAL", "DECIDED")},
        "unweighted": unweighted, "weighted": weighted,
    }


def summarize(manifest: dict, reviews: dict[str, dict[str, str]]) -> dict:
    assignments = manifest["assignments"]
    results = {}
    for method, required in (("majority_2_of_3", 2), ("unanimous_3_of_3", 3)):
        all_papers = defaultdict(Counter)
        by_topic = defaultdict(lambda: defaultdict(Counter))
        for aid, assignment in assignments.items():
            pid, topic = assignment["paper_id"], assignment["topic_id"]
            label = vote(list(reviews.get(aid, {}).values()), required)
            all_papers[pid][label] += 1
            by_topic[topic][pid][label] += 1
        design = manifest["paper_design"]
        results[method] = {
            "overall": cluster_metrics(design, all_papers),
            "per_topic": {
                tid: {"name": topic_name, **cluster_metrics(design, by_topic[tid])}
                for tid, topic_name in manifest["topics"].items()
            },
        }
    return {"agreement": agreement(reviews), "sensitivity": results}


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{value:.1%}"


def _markdown(summary: dict) -> str:
    ag = summary["agreement"]
    lines = [
        "# Phase 5 graph topic assignment verification",
        "",
        f"Run `{summary['run_id']}` evaluated the frozen candidate assignments from "
        f"`{summary['graph_version']}` using `{summary['taxonomy_version']}`.",
        f"Accepted reviews **{summary['accepted_reviews']}/{summary['planned_reviews']}**. "
        f"Complete reviewer triplets **{ag['complete_triplets']}/{summary['counts']['assignments']}**.",
        "",
        "Three fresh Low-effort AI reviewer sessions judged each assignment against its frozen title and "
        "approved abstract. Conditional verified precision is supported divided by decidable assignments. "
        "Verification coverage, confirmed support, unverifiable and unresolved rates use all candidate assignments "
        "as their denominator. The unanimous analysis classifies every split complete triplet as unresolved.",
        "",
        "Weighted estimates use paper totals within the frozen strata. Intervals use stratified SRSWOR Taylor "
        "linearization with finite-population correction. Topic-free strata contribute known zero totals "
        "and variance. Intervals condition on reviewer judgments and cover sampling variation.",
        "",
        "Overall and per-topic estimates require complete triplets for every candidate in the reported domain. "
        "While the run is incomplete, agreement uses available paired or complete-triplet judgments and "
        "may reflect completion order. AI judgments and abstract scope limit interpretation.",
        "",
        "Gemini's CLI exposes tools despite its isolation controls. The runner rejects detected tool "
        "invocations or work-directory contamination. GPT's CLI may expose only the configured alias.",
        "",
        "## Outcome sensitivity",
        "",
    ]
    for method, result in summary["sensitivity"].items():
        overall = result["overall"]
        lines.extend([
            f"### {method.replace('_', ' ')}", "",
            "| Supported | Not supported | Unverifiable | Unresolved | Awaiting complete triplet |",
            "| ---: | ---: | ---: | ---: | ---: |",
            "| " + " | ".join(str(overall["counts"][label]) for label in LABELS) + " |", "",
            "| Metric | Unweighted | Weighted | Weighted 95% CI or reason |",
            "| --- | ---: | ---: | --- |",
        ])
        for name in METRICS:
            point, weighted = overall["unweighted"][name], overall["weighted"][name]
            ci = weighted["ci_95"]
            ci_text = f"{_pct(ci[0])} to {_pct(ci[1])}" if ci else weighted["ci_withheld_reason"].replace("_", " ")
            lines.append(f"| {name.replace('_', ' ')} | {_pct(point['estimate'])} | {_pct(weighted['estimate'])} | {ci_text} |")
        lines.extend([
            "", "| Topic | Candidates | Complete | Supported | Weighted verified precision | Weighted coverage |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ])
        for topic in result["per_topic"].values():
            counts = topic["counts"]
            precision = topic["weighted"]["conditional_verified_precision"]["estimate"]
            coverage = topic["weighted"]["verification_coverage"]["estimate"]
            lines.append(f"| {topic['name']} | {counts['TOTAL']} | {counts['TOTAL'] - counts['PENDING']} "
                         f"| {counts['SUPPORTED']} | {_pct(precision)} | {_pct(coverage)} |")
        lines.append("")
    fleiss = ag["fleiss_kappa"]
    fleiss_text = f"{fleiss:.3f}" if fleiss is not None else ag["fleiss_withheld_reason"].replace("_", " ")
    lines.extend([
        "## Reviewer agreement", "",
        f"Fleiss’ κ **{fleiss_text}**. Unanimity **{_pct(ag['unanimity_rate'])}**.",
        "", "| Reviewer | Supported | Not supported | Unverifiable |", "| --- | ---: | ---: | ---: |",
    ])
    for reviewer, counts in ag["reviewers"].items():
        lines.append(f"| {reviewer} | " + " | ".join(str(counts[k]) for k in VERDICTS) + " |")
    lines.extend(["", "| Pair | Paired assignments | Observed agreement | Cohen’s κ |", "| --- | ---: | ---: | ---: |"])
    for pair, result in ag["pairwise"].items():
        kappa = result["cohens_kappa"]
        kappa_text = f"{kappa:.3f}" if kappa is not None else "—"
        lines.append(f"| {pair} | {result['paired_n']} | {_pct(result['observed_agreement'])} | {kappa_text} |")
    lines.extend(["", "The JSON summary contains all per-topic estimates, interval withholding reasons, and denominators.", ""])
    return "\n".join(lines)


def write_report(directory: Path, summary: dict, provenance: dict) -> None:
    report = directory / "topic-verification-report.md"
    metrics = directory / "topic-verification-summary.json"
    atomic_write_private_text(report, _markdown(summary))
    atomic_write_private_json(metrics, summary)
    atomic_write_private_json(directory / "report-manifest.json", {
        **provenance, "output_sha256": {path.name: sha256_file(path) for path in (report, metrics)},
    })
