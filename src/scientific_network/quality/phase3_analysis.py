"""Compare final-exam projections and sector/country mixing offline."""
import argparse
from collections import Counter, defaultdict
from datetime import date
import json
from math import fsum
from pathlib import Path
import random
from types import SimpleNamespace


from scientific_network.analysis import fx_cli
from scientific_network.analysis.analyze import _spearman
from scientific_network.analysis.fx_data import cumulative_pairs
from scientific_network.collect.storage import read_config, write_bytes, write_json
from scientific_network.quality.phase1 import require
from scientific_network.quality.phase3 import BASE, ENRICHED, load, verify
from scientific_network.quality.phase3_base import write_graph
from scientific_network.quality.provenance import execution_receipt, sha256_file

FX_CONFIG = Path("configs/analysis-final-exam-v3.yaml")


def structure(graph):
    degree = graph.degree(mode="all")
    components = graph.connected_components(mode="weak").sizes()
    size, edges = graph.vcount(), graph.ecount()
    pairs = size * (size - 1)
    density = edges * (1 if graph.is_directed() else 2) / pairs if pairs else 0.0
    result = {
        "nodes": size, "edges": edges, "directed": graph.is_directed(),
        "density": density, "isolates": degree.count(0),
        "weak_component_sizes": dict(sorted(Counter(components).items())),
        "largest_weak_component": max(components, default=0), "weak_components": len(components),
        "degree_distribution": dict(sorted(Counter(degree).items())),
    }
    if graph.is_directed():
        strong = graph.connected_components(mode="strong").sizes()
        result.update({"strong_components": len(strong), "largest_strong_component": max(strong, default=0),
                       "in_degree_distribution": dict(sorted(Counter(graph.degree(mode="in")).items())),
                       "out_degree_distribution": dict(sorted(Counter(graph.degree(mode="out")).items()))})
    else:
        lcc = graph.connected_components().giant()
        result.update({"average_local_clustering_lcc": lcc.transitivity_avglocal_undirected(mode="zero"),
                       "transitivity_lcc": lcc.transitivity_undirected(),
                       "exact_unweighted_paths_lcc": fx_cli.smallworld.exact_paths(lcc) if lcc.ecount() else None})
    return result


def organization_mixing(edges, organizations, property_name):
    categories = defaultdict(list)
    support = Counter()
    for e in edges:
        a, b = (organizations[e[side]]["properties"].get(property_name) or "unknown"
                for side in ("source_id", "target_id"))
        pair = tuple(sorted((a, b)))
        categories[pair].append(e["properties"]["fractional_weight"])
        support[pair] += e["properties"]["support_count"]
    rows = [{"pair": list(pair), "edges": len(weights), "fractional_weight": fsum(weights),
             "pair_papers": support[pair]} for pair, weights in sorted(categories.items())]
    denominator = {"edges": len(edges), "fractional_weight": fsum(row["fractional_weight"] for row in rows),
                   "pair_papers": sum(support.values())}
    both_known = {key: fsum(row[key] for row in rows if "unknown" not in row["pair"]) for key in denominator}
    for row in rows:
        row["share"] = {k: row[k] / v if v else None for k, v in denominator.items()}
    return {"denominators": denominator, "both_known": both_known,
            "unknown_endpoint_share": {k: 1 - both_known[k] / v if v else None for k, v in denominator.items()},
            "categories": rows}


def organization_snapshot(path):
    graph = load(path)
    orgs = {n["id"]: n for n in graph["nodes"] if n["label"] == "Organization"}
    edges = [e for e in graph["edges"] if e["relation"] == "COLLABORATED_WITH"]
    observations = Counter(o["organization_id"] for o in graph["affiliation_observations"])
    return orgs, edges, observations


def mixing_comparison(frozen, candidate):
    old_orgs, old_edges, old_affiliations = organization_snapshot(frozen)
    new_orgs, new_edges, new_affiliations = organization_snapshot(candidate)
    require(old_orgs.keys() == new_orgs.keys(), "fixed organization population differs")
    return {
        "definitions": {
            "edge_denominator": "One unordered organization pair per accepted collaboration edge.",
            "support_denominator": "One observation per distinct organization pair and supporting core paper.",
            "weight_denominator": "Sum of the per-paper 1/q contributions over all edges, where q is the paper's eligible organization pair count.",
            "sector_scope": "Organization snapshot metadata. Country is organization geography. Unknown is included in the totals.",
            "fixed_comparison": "Frozen v4 edge inventory, evidence counts and fractional weights with candidate organization properties."
        },
        "organization_population": len(old_orgs),
        "sector_counts": {
            "frozen": dict(sorted(Counter(n["properties"]["sector"] for n in old_orgs.values()).items())),
            "candidate": dict(sorted(Counter(n["properties"]["sector"] for n in new_orgs.values()).items())),
        },
        "affiliation_triples_by_sector": {
            scenario: dict(sorted({sector: sum(count for org, count in aff.items() if orgs[org]["properties"]["sector"] == sector)
                                   for sector in sorted({n["properties"]["sector"] for n in orgs.values()})}.items()))
            for scenario, orgs, aff in (("frozen", old_orgs, old_affiliations), ("fixed", new_orgs, old_affiliations),
                                        ("candidate", new_orgs, new_affiliations))
        },
        "scenario": {scenario: {prop: organization_mixing(edges, orgs, prop) for prop in ("sector", "country_code")}
                     for scenario, orgs, edges in (("frozen", old_orgs, old_edges), ("fixed", new_orgs, old_edges),
                                                   ("candidate", new_orgs, new_edges))}
    }


def rank_stability(before, after, k):
    old, new = set(before), set(after)
    common = sorted(old & new)

    def top(scores, ids):
        return set(sorted(ids, key=lambda i: (-scores[i], i))[:k])

    old_top, new_top = top(before, old), top(after, new)
    correlation = _spearman({i: before[i] for i in common}, {i: after[i] for i in common})
    return {"common_nodes": len(common), "frozen_only": len(old - new), "candidate_only": len(new - old),
            "frozen_nodes": len(old), "candidate_nodes": len(new),
            "top_k": k, "top_k_overlap": len(old_top & new_top),
            "common_population_top_k_overlap": len(top(before, common) & top(after, common)),
            "top_k_exits": sorted(old_top - new_top), "top_k_entries": sorted(new_top - old_top),
            "spearman_on_common_with_average_ties": correlation}


def final_exam(graph_path, output, binding):
    output.mkdir()
    config = read_config(FX_CONFIG)
    config["input"] = {"graph_sha256": binding["sha256"], "graph_version": binding["version"],
                       "graph": str(graph_path),
                       "v4_analysis_for_sanity_check": config["input"]["v4_analysis_for_sanity_check"]}
    config_path = output / "analysis-config.json"
    write_bytes(config_path, (json.dumps(config, default=date.isoformat, indent=2) + "\n").encode())
    args = SimpleNamespace(config=config_path, output=output, graph=graph_path, v4_analysis=None)
    ctx = fx_cli.Context(args)
    result = {"graph_sha256": ctx.inputs.graph_sha256, "graph_version": ctx.inputs.graph_version,
              "structure": {name: structure(graph) for name, graph in ctx.inputs.networks.items()}}
    random.seed(ctx.seed)
    for stage in (fx_cli.stage_ranking, fx_cli.stage_communities, fx_cli.stage_cores, fx_cli.stage_trends):
        result[stage.__name__] = fx_cli._timed(ctx, stage.__name__, stage)
        fx_cli._write_metadata(ctx)
    result["cumulative_edges_by_year"] = {
        name: {year: len(pairs) for year, pairs in sorted(cumulative_pairs(ctx.inputs, name).items())}
        for name in ("N1", "N2")}
    scores = {}
    for name in ctx.inputs.networks:
        table = ctx.scores(name)
        require(set(table["id"]) == set(ctx.inputs.networks[name].vs["id"]), f"foreign score row in {name}")
        scores[name] = {metric: {node: round(float(value), 12)
                                 for node, value in zip(table["id"], table[metric]) if value == value}
                        for metric in ("degree", "strength", "pagerank", "betweenness", "eigenvector")
                        if not table[metric].isna().all()}
    write_json(output / "structural-summary.json", result)
    return result, scores


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--enriched", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    require(not args.output.exists(), "analysis output already exists")
    graph_files = {}
    for root in (args.base, args.enriched):
        files = load(root / "input-manifest.json")["output_sha256"]
        graph_files.update({str(root / n): h for n, h in files.items()})
    for path in (BASE, ENRICHED):
        graph_files[str(path)] = load(path.parent / "summary.json")["graph_sha256"]
    verify(graph_files)
    runtime = execution_receipt(__spec__.name, configs=(FX_CONFIG,))
    args.output.mkdir()
    baseline_info, candidate_info = (load(path.parent / "summary.json") for path in
                                    (ENRICHED, args.enriched / "graph.json"))
    baseline, old_scores = final_exam(ENRICHED, args.output / "frozen",
                                     {"version": baseline_info["graph_version"], "sha256": graph_files[str(ENRICHED)]})
    candidate_path = args.enriched / "graph.json"
    candidate, new_scores = final_exam(candidate_path, args.output / "candidate",
                                       {"version": candidate_info["graph_version"], "sha256": graph_files[str(candidate_path)]})
    ranks = {network: {metric: rank_stability(old_scores[network][metric], new_scores[network][metric], 20)
                       for metric in old_scores[network].keys() & new_scores[network].keys()}
             for network in old_scores}
    comparison = {
        "frozen": baseline, "candidate": candidate, "rank_stability": ranks,
        "rank_comparison_rule": "Scores rounded to 12 decimal places for comparison; ties in top-k use stable internal ID.",
        "organization_mixing": mixing_comparison(BASE, args.base / "graph.json"),
        "stages_omitted": {"smallworld": "Historical stage took 1734.9 seconds per run; rewired/null paths and tail fits omitted. Exact real path lengths, density, components and clustering are in the structure block.",
                           "report": "The consolidated Phase 3 comparison is in the workstream report."},
        "semantic_correctness": "not_measured"
    }
    write_graph(args.output / "comparison.json", comparison)
    verify({**graph_files, **runtime["configs_sha256"], **runtime["source_modules_sha256"],
            "uv.lock": runtime["dependency_lock_sha256"]})
    write_json(args.output / "input-manifest.json", {"inputs": graph_files, "execution": runtime,
        "output_sha256": {str(p.relative_to(args.output)): sha256_file(p)
                          for p in sorted(args.output.rglob("*")) if p.is_file()}})


if __name__ == "__main__":
    main()
