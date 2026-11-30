"""Network core of N1 and N2 (rubric S3 "tìm hạt nhân", D048): k-core decomposition and a normalized rich-club coefficient.

Rules come from the ``cores`` section of ``configs/analysis-final-exam-v3.yaml``. Every function takes an undirected igraph graph; multi-edges
and loops are removed first, so a core number counts distinct neighbours. Nothing here reads Neo4j or writes outside the given output.
"""

from __future__ import annotations

import random
from collections import Counter, defaultdict

import igraph as ig
import numpy as np


def simple(g: ig.Graph) -> ig.Graph:
    """An undirected simple copy (distinct neighbours only); the ``id`` and ``support`` attributes survive (support summed over merged edges)."""
    h = g.copy()
    if h.is_directed():
        h.to_undirected(mode="collapse")
    if h.ecount() and "support" in h.es.attributes():
        h.simplify(multiple=True, loops=True, combine_edges={"support": "sum", "weight": "sum", "distance": "min"})
    else:
        h.simplify(multiple=True, loops=True)
    return h


def strict(g: ig.Graph, min_support: int) -> ig.Graph:
    """The same vertices with only the edges whose distinct-paper support is at least ``min_support`` (repeated collaboration)."""
    h = simple(g)
    if "support" not in h.es.attributes():
        raise ValueError("graph has no edge support attribute")
    h.delete_edges([e.index for e in h.es if int(e["support"]) < min_support])
    return h


def core_profile(g: ig.Graph) -> tuple[list[int], list[dict]]:
    """Core number of every vertex and, for each k from 1 to k_max, the size and connectivity of the k-core (vertices with core number >= k)."""
    coreness = g.coreness()
    k_max = max(coreness, default=0)
    profile = []
    arr = np.asarray(coreness)
    for k in range(1, k_max + 1):
        members = np.flatnonzero(arr >= k).tolist()
        sub = g.induced_subgraph(members)
        comps = sub.connected_components().sizes()
        profile.append({"k": k, "nodes": len(members), "edges": sub.ecount(), "components": len(comps), "largest_component": max(comps, default=0)})
    return coreness, profile


def innermost_core(g: ig.Graph, coreness: list[int], members_by_item: dict[str, list[str]] | None = None) -> dict:
    """The k_max-core split into its connected components.

    ``members_by_item`` maps an item (a paper) to the vertex ids it joins. For each component it gives the largest share of the component's members
    that a single item covers: 1.0 means the component is the clique of one paper, not repeated collaboration (the hyper-authorship artifact).
    """
    k_max = max(coreness, default=0)
    members = [v for v, c in enumerate(coreness) if c == k_max]
    sub = g.induced_subgraph(members)
    ids = g.vs["id"]
    comps = []
    for comp in sub.connected_components():
        vids = [members[i] for i in comp]
        id_set = {ids[v] for v in vids}
        top_share, top_item, items_with_two = None, None, None
        if members_by_item is not None:
            best = 0
            items_with_two = 0
            for item, joined in members_by_item.items():
                n = len(id_set.intersection(joined))
                if n >= 2:
                    items_with_two += 1
                if n > best:
                    best, top_item = n, item
            top_share = best / len(id_set) if id_set else None
        comps.append({"size": len(vids), "edges": g.induced_subgraph(vids).ecount(), "vertices": vids,
                      "largest_single_item_share": top_share, "largest_single_item": top_item, "items_joining_two_or_more": items_with_two})
    comps.sort(key=lambda c: (-c["size"], min(c["vertices"])))
    return {"k_max": k_max, "nodes": len(members), "components": comps}


def rich_club(g: ig.Graph) -> dict[int, dict]:
    """Unnormalized rich-club coefficient phi(k) = 2 E_k / (N_k (N_k - 1)) over the vertices of degree > k, for every k with N_k >= 2."""
    deg = np.asarray(g.degree())
    if g.ecount() == 0:
        return {}
    edges = np.asarray(g.get_edgelist())
    min_deg = np.minimum(deg[edges[:, 0]], deg[edges[:, 1]])
    k_top = int(deg.max())
    # N_k = vertices with degree > k; E_k = edges whose both ends have degree > k, i.e. min degree > k
    deg_counts = np.bincount(deg, minlength=k_top + 2)
    edge_counts = np.bincount(min_deg, minlength=k_top + 2)
    n_gt = deg_counts[::-1].cumsum()[::-1]          # n_gt[k] = vertices with degree >= k
    e_gt = edge_counts[::-1].cumsum()[::-1]
    out = {}
    for k in range(0, k_top):
        n_k = int(n_gt[k + 1])
        if n_k < 2:
            break
        e_k = int(e_gt[k + 1])
        out[k] = {"nodes": n_k, "edges": e_k, "phi": 2 * e_k / (n_k * (n_k - 1))}
    return out


def normalized_rich_club(g: ig.Graph, *, replicates: int, swaps_per_edge: int, seed: int, min_club_size: int) -> dict:
    """phi(k) against degree-preserving rewirings of the same simple graph (seeded). rho(k) = phi(k) / mean phi_rand(k).

    A degree k counts as a rich-club degree when phi(k) exceeds phi_rand(k) in every replicate (one-sided empirical p < 1 / (replicates + 1)).
    Only degrees whose club has at least ``min_club_size`` vertices are reported.
    """
    real = rich_club(g)
    rand: dict[int, list[float]] = defaultdict(list)
    for i in range(replicates):
        random.seed(seed + i)
        r = g.copy()
        r.rewire(n=swaps_per_edge * g.ecount(), allowed_edge_types="simple")
        for k, row in rich_club(r).items():
            rand[k].append(row["phi"])
    rows = []
    for k, row in sorted(real.items()):
        if row["nodes"] < min_club_size:
            continue
        values = rand.get(k, [])
        complete = len(values) == replicates
        mean = float(np.mean(values)) if complete else None
        sd = float(np.std(values, ddof=1)) if complete and replicates > 1 else None
        rows.append({"k": k, "club_nodes": row["nodes"], "club_edges": row["edges"], "phi": row["phi"], "phi_rand_mean": mean, "phi_rand_sd": sd,
                     "phi_rand_max": max(values) if complete else None, "rho": (row["phi"] / mean) if complete and mean else None,
                     "exceeds_every_replicate": bool(complete and row["phi"] > max(values))})
    holding = [r["k"] for r in rows if r["exceeds_every_replicate"]]
    return {"replicates": replicates, "swaps_per_edge": swaps_per_edge, "seed": seed, "min_club_size": min_club_size, "rows": rows,
            "degrees_with_rich_club": holding, "k_range": [min(holding), max(holding)] if holding else None,
            "rich_club_degrees_share": (len(holding) / len(rows)) if rows else None}


def community_nuclei(g: ig.Graph, coreness: list[int], membership: list[int], pagerank: list[float], *, minimum_size: int, top_n: int) -> list[dict]:
    """For each community with at least ``minimum_size`` members: its nucleus, the members with the community's highest core number,
    listed by PageRank (top ``top_n``), plus the community's mean core number."""
    by_comm: dict[int, list[int]] = defaultdict(list)
    for v, c in enumerate(membership):
        by_comm[c].append(v)
    rows = []
    for c, vids in by_comm.items():
        if len(vids) < minimum_size:
            continue
        top_k = max(coreness[v] for v in vids)
        nucleus = sorted((v for v in vids if coreness[v] == top_k), key=lambda v: (-pagerank[v], v))
        rows.append({"community": c, "size": len(vids), "nucleus_k": top_k, "nucleus_size": len(nucleus),
                     "mean_coreness": float(np.mean([coreness[v] for v in vids])), "nucleus_top": nucleus[:top_n]})
    rows.sort(key=lambda r: (-r["size"], r["community"]))
    return rows


def core_community_overlap(coreness: list[int], membership: list[int], k: int) -> dict:
    """How the k-core spreads over the communities: the number of communities it touches and its members per community (largest first)."""
    counts = Counter(membership[v] for v, c in enumerate(coreness) if c >= k)
    total = sum(counts.values())
    top = counts.most_common()
    return {"k": k, "core_nodes": total, "communities_touched": len(counts),
            "largest_community_share": (top[0][1] / total) if total else None,
            "per_community": [{"community": c, "members": n} for c, n in top]}
