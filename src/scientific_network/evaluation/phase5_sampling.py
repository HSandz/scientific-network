"""Deterministic probability sampling, frame extraction, weights, and overlap/exposure audit."""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

csv.field_size_limit(sys.maxsize)


def hash_rank(seed: int, purpose: str, stratum: str, unit_id: str) -> tuple[str, str]:
    """Deterministic SHA-256 hash rank with unit_id tie-breaker."""
    payload = f"{seed}|{purpose}|{stratum}|{unit_id}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest(), unit_id


def _sha256_json(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def largest_remainder_allocation(
    strata_sizes: dict[str, int],
    target_n: int,
    min_per_stratum: int = 0,
) -> dict[str, int]:
    """Proportional allocation with floor constraints and deterministic largest-remainder tie-breaking."""
    if not strata_sizes:
        return {}
    total_pop = sum(strata_sizes.values())
    if target_n <= 0:
        return {k: 0 for k in sorted(strata_sizes)}
    if target_n >= total_pop:
        return {k: strata_sizes[k] for k in sorted(strata_sizes)}

    alloc = {k: min(strata_sizes[k], min_per_stratum) for k in sorted(strata_sizes)}
    remaining = target_n - sum(alloc.values())
    if remaining < 0:
        raise ValueError(f"min_per_stratum sum ({sum(alloc.values())}) exceeds target_n ({target_n})")
    if remaining == 0:
        return alloc

    eligible = {k: strata_sizes[k] - alloc[k] for k in sorted(strata_sizes) if strata_sizes[k] > alloc[k]}
    eligible_pop = sum(eligible.values())
    if eligible_pop == 0:
        return alloc

    quotas = {k: (remaining * eligible[k]) / eligible_pop for k in eligible}
    floors = {k: min(eligible[k], int(quotas[k])) for k in eligible}
    for k, add in floors.items():
        alloc[k] += add
    leftover = remaining - sum(floors.values())

    if leftover > 0:
        remainders = sorted(
            [k for k in eligible if alloc[k] < strata_sizes[k]],
            key=lambda k: (-(quotas[k] - floors[k]), k),
        )
        for k in remainders[:leftover]:
            alloc[k] += 1

    return alloc


def extract_sampling_frames(
    enriched_graph: dict[str, Any],
    quarantine_ids: set[str],
) -> dict[str, dict[str, Any]]:
    """Extract sorted canonical frames and stratum metadata for all 13 claim tasks and paper_reference."""
    nodes = enriched_graph["nodes"]
    edges = enriched_graph["edges"]
    aff_obs = enriched_graph.get("affiliation_observations", [])

    pub_in = {e["source_id"]: e["target_id"] for e in edges if e["relation"] == "PUBLISHED_IN"}
    has_topic_papers = {e["source_id"] for e in edges if e["relation"] == "HAS_TOPIC"}

    paper_meta: dict[str, dict[str, Any]] = {}
    for n in nodes:
        if n["label"] == "Paper":
            pid = n["id"]
            venue = pub_in[pid].split(":")[-1].upper()
            year = int(n["properties"]["year"])
            paper_meta[pid] = {
                "venue": venue,
                "year": year,
                "venue_year": f"{venue}_{year}",
                "has_topic": pid in has_topic_papers,
                "is_quarantined": pid in quarantine_ids,
            }

    frames: dict[str, dict[str, Any]] = {}

    def _register(task: str, items: list[dict[str, Any]]) -> None:
        items_sorted = sorted(items, key=lambda r: r["unit_id"])
        ids = [r["unit_id"] for r in items_sorted]
        if len(ids) != len(set(ids)):
            raise ValueError(f"Duplicate unit_id detected in frame {task}")
        frames[task] = {
            "task": task,
            "population_n": len(items_sorted),
            "frame_sha256": _sha256_json(ids),
            "items": items_sorted,
            "by_id": {r["unit_id"]: r for r in items_sorted},
        }

    # 1. AUTHORED
    _register(
        "author_identity_assignment",
        [
            {
                "unit_id": e["edge_id"],
                "stratum": paper_meta[e["target_id"]]["venue_year"],
                "paper_id": e["target_id"],
                "paper_ids": [e["target_id"]],
            }
            for e in edges
            if e["relation"] == "AUTHORED"
        ],
    )

    # 2. affiliation_observations
    _register(
        "affiliation_observation",
        [
            {
                "unit_id": a["id"],
                "stratum": paper_meta[a["paper_id"]]["venue_year"],
                "paper_id": a["paper_id"],
                "paper_ids": [a["paper_id"]],
            }
            for a in aff_obs
        ],
    )

    # 3. CITES
    _register(
        "cites",
        [
            {
                "unit_id": e["edge_id"],
                "stratum": paper_meta[e["source_id"]]["venue_year"],
                "paper_id": e["source_id"],
                "paper_ids": [e["source_id"], e["target_id"]],
            }
            for e in edges
            if e["relation"] == "CITES"
        ],
    )

    # 4. organization_sector
    _register(
        "organization_sector",
        [
            {
                "unit_id": n["id"],
                "stratum": "unknown_sector" if n.get("properties", {}).get("sector") == "unknown" else "known_sector",
                "paper_id": None,
                "paper_ids": [],
            }
            for n in nodes
            if n["label"] == "Organization" and n.get("properties", {}).get("source") != "wikidata_parent"
        ],
    )

    # 5. entity_linking
    _register(
        "entity_linking",
        [
            {
                "unit_id": n["id"],
                "stratum": n["label"],
                "paper_id": None,
                "paper_ids": [],
            }
            for n in nodes
            if n["label"] in {"Method", "Task", "Dataset"} and n.get("properties", {}).get("linked") is True
        ],
    )

    # 6-8. paper-entity extracted edges
    for task, pred in (
        ("uses_method", "USES_METHOD"),
        ("uses_dataset", "USES_DATASET"),
        ("addresses_task", "ADDRESSES_TASK"),
    ):
        _register(
            task,
            [
                {
                    "unit_id": e["edge_id"],
                    "stratum": paper_meta[e["source_id"]]["venue_year"],
                    "paper_id": e["source_id"],
                    "paper_ids": [e["source_id"]],
                }
                for e in edges
                if e["relation"] == pred
            ],
        )

    # 9-10. org hierarchy
    for task, pred in (("part_of", "PART_OF"), ("member_of", "MEMBER_OF")):
        _register(
            task,
            [
                {
                    "unit_id": e["edge_id"],
                    "stratum": "all",
                    "paper_id": None,
                    "paper_ids": [],
                }
                for e in edges
                if e["relation"] == pred
            ],
        )

    # 11-13. multi-support concept relations
    for task, pred in (
        ("applied_to", "APPLIED_TO"),
        ("evaluated_on", "EVALUATED_ON"),
        ("related_to", "RELATED_TO"),
    ):
        _register(
            task,
            [
                {
                    "unit_id": e["edge_id"],
                    "stratum": "all",
                    "paper_id": (e.get("properties", {}).get("support_paper_ids") or [None])[0],
                    "paper_ids": list(e.get("properties", {}).get("support_paper_ids") or []),
                }
                for e in edges
                if e["relation"] == pred
            ],
        )

    # 14. Shared paper reference frame (ALL 13,617 official papers)
    _register(
        "paper_reference",
        [
            {
                "unit_id": pid,
                "stratum": f"{meta['venue_year']}__topic_{'1' if meta['has_topic'] else '0'}",
                "venue_year": meta["venue_year"],
                "has_topic": meta["has_topic"],
                "paper_id": pid,
                "paper_ids": [pid],
            }
            for pid, meta in paper_meta.items()
        ],
    )

    return frames


def _draw_stratified(
    items: list[dict[str, Any]],
    allocations: dict[str, int],
    seed: int,
    purpose: str,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    by_stratum: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in items:
        by_stratum[item["stratum"]].append(item)

    selected: list[dict[str, Any]] = []
    stratum_stats: dict[str, dict[str, Any]] = {}

    for stratum in sorted(by_stratum):
        pool = by_stratum[stratum]
        pop_n = len(pool)
        n_h = allocations.get(stratum, 0)
        if n_h > pop_n:
            raise ValueError(f"Stratum {stratum} allocation {n_h} exceeds population {pop_n}")
        ranked = sorted(pool, key=lambda r: hash_rank(seed, purpose, stratum, r["unit_id"]))
        chosen = ranked[:n_h]
        pi_h = (n_h / pop_n) if pop_n > 0 else 0.0
        w_h = (pop_n / n_h) if n_h > 0 else None
        for idx, item in enumerate(chosen, start=1):
            rec = dict(item)
            rec["inclusion_probability"] = pi_h
            rec["design_weight"] = w_h
            rec["stratum_population_n"] = pop_n
            rec["stratum_sample_n"] = n_h
            rec["draw_order"] = idx
            selected.append(rec)
        stratum_stats[stratum] = {
            "population_n": pop_n,
            "sample_n": n_h,
            "inclusion_probability": pi_h,
            "design_weight": w_h,
            "is_census": n_h == pop_n and pop_n > 0,
        }

    return selected, stratum_stats


def _allocate_paper_reference(items: list[dict[str, Any]], spec: dict[str, Any]) -> dict[str, int]:
    vy_sizes = Counter(r["venue_year"] for r in items)
    vy_alloc = largest_remainder_allocation(
        dict(vy_sizes),
        int(spec["target_n"]),
        min_per_stratum=int(spec.get("min_per_venue_year", 0)),
    )
    sub_sizes = Counter(r["stratum"] for r in items)
    alloc: dict[str, int] = {}
    min_no_topic = int(spec.get("min_no_topic_per_venue_year", 1))
    for vy, n_vy in sorted(vy_alloc.items()):
        s_true = f"{vy}__topic_1"
        s_false = f"{vy}__topic_0"
        n_false_pop = sub_sizes.get(s_false, 0)
        n_true_pop = sub_sizes.get(s_true, 0)
        sub_alloc = largest_remainder_allocation(
            {s_true: n_true_pop, s_false: n_false_pop},
            n_vy,
            min_per_stratum=0,
        )
        if n_false_pop > 0 and sub_alloc[s_false] < min_no_topic and n_vy >= min_no_topic:
            diff = min_no_topic - sub_alloc[s_false]
            sub_alloc[s_false] += diff
            sub_alloc[s_true] -= diff
        alloc.update(sub_alloc)
    return alloc


def draw_canonical_samples(
    protocol: dict[str, Any],
    frames: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Draw canonical probability samples (core 527 claims, 100 papers, and separate 30-case residual pilot)."""
    sampling_cfg = protocol["sampling"]
    seed = int(sampling_cfg["seed"])
    pilot_seed = int(sampling_cfg["pilot_seed"])

    claim_results: dict[str, Any] = {}
    pilot_claims: dict[str, Any] = {}

    for task, spec in sampling_cfg["claim_tasks"].items():
        frame = frames[task]
        items = frame["items"]
        pop_n = frame["population_n"]
        target_n = int(spec["target_n"])
        strat_type = spec["stratification"]
        strata_sizes = dict(Counter(r["stratum"] for r in items))

        if strat_type == "census":
            alloc = dict(strata_sizes)
        elif "allocations" in spec:
            alloc = {str(k): min(int(v), strata_sizes.get(str(k), 0)) for k, v in spec["allocations"].items()}
        elif strat_type in {"venue_year", "citing_venue_year"}:
            alloc = largest_remainder_allocation(
                strata_sizes, target_n, min_per_stratum=int(spec.get("min_per_stratum", 0))
            )
        else:
            alloc = {"all": min(target_n, pop_n)}

        selected, stratum_stats = _draw_stratified(items, alloc, seed, f"main:{task}")
        main_ids = {r["unit_id"] for r in selected}
        if len(main_ids) != len(selected):
            raise ValueError(f"Duplicate main sample IDs in {task}")

        claim_results[task] = {
            "task": task,
            "unit": spec["unit"],
            "estimand": spec["estimand"],
            "stratification": strat_type,
            "population_n": pop_n,
            "target_n": target_n,
            "actual_n": len(selected),
            "shortfall": max(0, target_n - len(selected)),
            "is_census": len(selected) == pop_n and pop_n > 0,
            "frame_sha256": frame["frame_sha256"],
            "sample_sha256": _sha256_json([r["unit_id"] for r in selected]),
            "seed": seed,
            "rng_algorithm": sampling_cfg["rng_algorithm"],
            "strata": stratum_stats,
            "items": selected,
        }

        # Residual pilot draw
        pilot_n = int(spec.get("pilot_n", 0))
        residual = [r for r in items if r["unit_id"] not in main_ids]
        if pilot_n > 0 and residual:
            residual_collapsed = [dict(r, stratum="residual_all") for r in residual]
            p_alloc = {"residual_all": min(pilot_n, len(residual_collapsed))}
            p_selected, p_strata = _draw_stratified(residual_collapsed, p_alloc, pilot_seed, f"pilot:{task}")
        else:
            p_selected, p_strata = [], {}

        pilot_claims[task] = {
            "task": task,
            "residual_population_n": len(residual),
            "target_n": pilot_n,
            "actual_n": len(p_selected),
            "seed": pilot_seed,
            "sample_sha256": _sha256_json([r["unit_id"] for r in p_selected]),
            "strata": p_strata,
            "items": p_selected,
        }

    # Shared paper reference sample (100) + residual pilot (8)
    paper_spec = sampling_cfg["paper_reference"]
    p_frame = frames["paper_reference"]
    p_alloc = _allocate_paper_reference(p_frame["items"], paper_spec)
    p_selected, p_strata = _draw_stratified(p_frame["items"], p_alloc, seed, "main:paper_reference")
    main_paper_ids = {r["unit_id"] for r in p_selected}

    paper_result = {
        "task": "paper_reference",
        "unit": paper_spec["unit"],
        "estimand": paper_spec["estimand"],
        "stratification": paper_spec["stratification"],
        "population_n": p_frame["population_n"],
        "target_n": int(paper_spec["target_n"]),
        "actual_n": len(p_selected),
        "shortfall": max(0, int(paper_spec["target_n"]) - len(p_selected)),
        "is_census": False,
        "frame_sha256": p_frame["frame_sha256"],
        "sample_sha256": _sha256_json([r["unit_id"] for r in p_selected]),
        "seed": seed,
        "rng_algorithm": sampling_cfg["rng_algorithm"],
        "strata": p_strata,
        "items": p_selected,
    }

    pilot_paper_n = int(paper_spec.get("pilot_n", 0))
    residual_papers = [dict(r, stratum="residual_all") for r in p_frame["items"] if r["unit_id"] not in main_paper_ids]
    pp_selected, pp_strata = _draw_stratified(
        residual_papers,
        {"residual_all": min(pilot_paper_n, len(residual_papers))},
        pilot_seed,
        "pilot:paper_reference",
    )
    pilot_paper_result = {
        "task": "paper_reference",
        "residual_population_n": len(residual_papers),
        "target_n": pilot_paper_n,
        "actual_n": len(pp_selected),
        "seed": pilot_seed,
        "sample_sha256": _sha256_json([r["unit_id"] for r in pp_selected]),
        "strata": pp_strata,
        "items": pp_selected,
    }

    return {
        "sampling_version": "phase5-sample-v1",
        "targeted_risk_sample": "none",
        "pilot_status": "NOT_RUN",
        "main_claim_total": sum(v["actual_n"] for v in claim_results.values()),
        "main_paper_total": paper_result["actual_n"],
        "pilot_total": sum(v["actual_n"] for v in pilot_claims.values()) + pilot_paper_result["actual_n"],
        "claim_tasks": claim_results,
        "paper_reference": paper_result,
        "pilot": {
            "claim_tasks": pilot_claims,
            "paper_reference": pilot_paper_result,
        },
    }


def _collect_historical_ids(repo_root: Path) -> dict[str, set[str]]:
    """Collect historically audited/split IDs WITHOUT reading verdicts."""
    buckets: dict[str, set[str]] = defaultdict(set)

    for label, rel in (
        ("release_v4_edge_audit", "reports/release-v4/audit/edge-review-sheet.csv"),
        ("release_v3_edge_audit", "reports/release-v3/audit/edge-review-sheet.csv"),
    ):
        p = repo_root / rel
        if p.is_file():
            with p.open("r", encoding="utf-8", newline="") as f:
                for row in csv.DictReader(f):
                    if row.get("edge_id"):
                        buckets[label].add(row["edge_id"])
                    for k in ("source_id", "target_id"):
                        if row.get(k, "").startswith("paper:"):
                            buckets[f"{label}_papers"].add(row[k])

    for ver in ("v1", "v2", "v3"):
        p = repo_root / f"reports/enrichment-{ver}/audit/sample.json"
        if p.is_file():
            data = json.loads(p.read_text(encoding="utf-8"))
            for key, val in data.items():
                if isinstance(val, list):
                    for item in val:
                        if isinstance(item, str):
                            buckets[f"enrichment_{ver}_audit"].add(item)
                        elif isinstance(item, dict):
                            for id_k in ("id", "edge_id", "entity_id", "paper_id"):
                                if item.get(id_k):
                                    buckets[f"enrichment_{ver}_audit"].add(str(item[id_k]))

    for split_file, bname in (
        ("data/manifests/enrichment-splits-v1/development.jsonl", "enrichment_dev_split_papers"),
        ("data/manifests/enrichment-splits-v1/test.jsonl", "enrichment_test_split_papers"),
    ):
        p = repo_root / split_file
        if p.is_file():
            with p.open("r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        row = json.loads(line)
                        if row.get("id"):
                            buckets[bname].add(row["id"])

    return dict(buckets)


def compute_overlap_and_exposure(samples: dict[str, Any], repo_root: Path = Path(".")) -> dict[str, Any]:
    """Compute cross-task overlap, pilot/main disjointness, and historical exposure."""
    main_claim_ids: dict[str, set[str]] = {}
    main_claim_papers: dict[str, set[str]] = {}
    for task, data in samples["claim_tasks"].items():
        main_claim_ids[task] = {r["unit_id"] for r in data["items"]}
        main_claim_papers[task] = {pid for r in data["items"] for pid in r.get("paper_ids", [])}

    main_paper_ids = {r["unit_id"] for r in samples["paper_reference"]["items"]}

    # Pilot vs main exact unit overlap (must be 0)
    pilot_main_unit_overlap = {}
    for task, pdata in samples["pilot"]["claim_tasks"].items():
        overlap = main_claim_ids[task] & {r["unit_id"] for r in pdata["items"]}
        pilot_main_unit_overlap[task] = len(overlap)
    pilot_paper_overlap = len(main_paper_ids & {r["unit_id"] for r in samples["pilot"]["paper_reference"]["items"]})

    # Paper overlap between claim tasks and shared 100-paper sample
    claim_vs_paper_ref = {
        task: len(pids & main_paper_ids) for task, pids in sorted(main_claim_papers.items())
    }

    # Historical exposure
    hist = _collect_historical_ids(repo_root)
    exposure: dict[str, dict[str, int]] = {}
    for hname, hids in sorted(hist.items()):
        exp_entry: dict[str, int] = {"paper_reference": len(main_paper_ids & hids)}
        for task, uids in sorted(main_claim_ids.items()):
            ov = len(uids & hids) + len(main_claim_papers[task] & hids)
            if ov > 0:
                exp_entry[task] = ov
        exposure[hname] = exp_entry

    return {
        "pilot_main_exact_unit_overlap": pilot_main_unit_overlap,
        "pilot_main_paper_overlap": pilot_paper_overlap,
        "all_pilot_main_units_disjoint": all(v == 0 for v in pilot_main_unit_overlap.values()) and pilot_paper_overlap == 0,
        "claim_task_paper_overlap_with_paper_reference": claim_vs_paper_ref,
        "historical_exposure_counts": exposure,
    }
