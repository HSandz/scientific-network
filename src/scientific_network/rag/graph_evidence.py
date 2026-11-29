"""The part of the graph that shows why a result holds.

Every node carries a ``role``: ``result`` (what was asked for, with its ``rank`` and
``value``), ``comparison`` (the entries just after a short ranking, not part of the result),
``anchor`` (what the question is about), ``connector`` (what links them) or
``evidence`` (representative papers).

Edges come in two kinds and the difference is never hidden:

* ``graph`` edges are stored in the graph, with their direction and relation;
* ``computed`` edges are counts made by this query (for example, how many of an
  organization's papers use a method). They are not relationships in the graph.
"""

from __future__ import annotations

from typing import Any

MAX_RESULT_NODES = 10
MAX_LIST_PAPERS = 12
MAX_LEADER_PAPERS = 5
MAX_CONNECTORS = 8
MAX_COMPARED_EVIDENCE = 4
EVIDENCE_RELATIONS: tuple[str, ...] = (
    "AUTHORED", "AFFILIATED_WITH", "USES_METHOD", "ADDRESSES_TASK", "USES_DATASET", "HAS_TOPIC",
    "COLLABORATED_WITH", "COAUTHORED_WITH", "CITES",
)
COMPUTED_RELATION = "SHARED_PAPERS"


def node_dict(
    node_id: str,
    label: str,
    name: str,
    *,
    role: str | None = None,
    rank: int | None = None,
    value: float | int | None = None,
    year: Any = None,
) -> dict[str, Any]:
    node: dict[str, Any] = {"id": node_id, "label": label, "name": name}
    for key, item in (("role", role), ("rank", rank), ("value", value), ("year", year)):
        if item is not None:
            node[key] = item
    return node


def edge_dict(edge: dict[str, Any]) -> dict[str, Any]:
    return {
        "edge_id": str(edge["edge_id"]),
        "relation": edge["relation"],
        "source": edge["source"],
        "target": edge["target"],
        "support_count": edge.get("support_count"),
        "kind": edge.get("kind") or "graph",
    }


def computed_edge(source: str, target: str, papers: int, relation: str = COMPUTED_RELATION) -> dict[str, Any]:
    return {
        "edge_id": f"computed:{relation}:{source}:{target}",
        "relation": relation,
        "source": source,
        "target": target,
        "support_count": papers,
        "kind": "computed",
    }


def _named_nodes(backend: Any, ids: list[str], role: str) -> list[dict[str, Any]]:
    return [
        node_dict(n["id"], n["label"], n["name"], role=role, year=n.get("year"))
        for n in backend.get_nodes_by_ids(ids)
    ]


def _most_frequent(groups: dict[str, list[str]], limit: int) -> list[str]:
    return [k for k, _ in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:limit]]


def _researchers_on(backend: Any, organization_ids: list[str], paper_ids: list[str]) -> list[str]:
    """Who links these organizations to these papers; falls back to the papers' authors."""
    index = backend.affiliations
    if organization_ids and index is not None and index.has_authorships:
        return _most_frequent(index.researchers_at(organization_ids, paper_ids), MAX_CONNECTORS)
    return _most_frequent(backend.paper_groups(paper_ids, "researcher"), MAX_CONNECTORS)


def _assemble(backend: Any, nodes: list[dict[str, Any]], computed: list[dict[str, Any]]) -> tuple[list, list]:
    unique: dict[str, dict[str, Any]] = {}
    for node in nodes:
        unique.setdefault(node["id"], node)
    stored = [edge_dict(e) for e in backend.induced_edges(list(unique), list(EVIDENCE_RELATIONS))]
    edges = stored + [e for e in computed if e["source"] in unique and e["target"] in unique]
    return list(unique.values()), edges


def paper_list_graph(
    backend: Any,
    rows: list[dict[str, Any]],
    filters: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The listed papers around whatever the search was about."""
    shown = rows[:MAX_LIST_PAPERS]
    paper_ids = [r["id"] for r in shown]
    if not paper_ids:
        return [], []
    anchor_ids = [i for key, values in filters.items() if key.endswith("_id") for i in values[:4]]
    nodes = _named_nodes(backend, anchor_ids, "anchor")
    nodes += [
        node_dict(r["id"], "Paper", r["title"], role="result", rank=position, value=r.get("in_citations"), year=r.get("year"))
        for position, r in enumerate(shown, 1)
    ]
    organizations = filters.get("organization_id") or []
    # Organizations reach papers only through researchers; a bare list is joined by its authors.
    if organizations or not anchor_ids:
        nodes += _named_nodes(backend, _researchers_on(backend, organizations, paper_ids), "connector")
    return _assemble(backend, nodes, [])


def ranked_graph(
    backend: Any,
    rows: list[dict[str, Any]],
    *,
    anchor_ids: list[str] | None = None,
    value_key: str = "paper_count",
    id_key: str = "group_key",
    name_key: str = "label",
    label: str,
    compare: bool = False,
    context_rows: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The leading entities of a ranking, what they are ranked about, and the leader's evidence.

    A computed edge joins each ranked entity to each anchor, with the number of matching
    papers. The leader (each side, in a comparison) also gets the stored chain behind its
    count: papers, and for an organization the researchers who listed it on them.
    """
    shown = rows[:MAX_RESULT_NODES]
    if not shown:
        return [], []
    nodes = _named_nodes(backend, list(anchor_ids or [])[:4], "anchor")
    anchors = [n["id"] for n in nodes]
    computed: list[dict[str, Any]] = []
    for position, row in enumerate(shown, 1):
        rid = str(row[id_key])
        if rid in anchors:
            continue
        nodes.append(node_dict(
            rid, label, str(row.get(name_key) or rid), role="result",
            rank=int(row.get("rank") or position), value=row.get(value_key),
        ))
        shared = row.get("paper_count", row.get("subject_papers"))
        if shared:
            computed.extend(computed_edge(rid, anchor, int(shared)) for anchor in anchors)

    for row in list(context_rows or [])[: max(0, MAX_RESULT_NODES - len(shown))]:
        rid = str(row[id_key])
        if rid in anchors:
            continue
        nodes.append(node_dict(
            rid, label, str(row.get(name_key) or rid), role="comparison",
            rank=row.get("rank"), value=row.get(value_key),
        ))
        shared = row.get("paper_count", row.get("subject_papers"))
        if shared:
            computed.extend(computed_edge(rid, anchor, int(shared)) for anchor in anchors)

    # A comparison shows what stands behind each side; a ranking, what stands behind its leader.
    explained = shown[:MAX_COMPARED_EVIDENCE] if compare else shown[:1]
    per_entity = 3 if compare else MAX_LEADER_PAPERS
    for row in explained:
        entity_id = str(row[id_key])
        evidence = list(row.get("paper_ids") or [])[:per_entity]
        if not evidence:
            continue
        nodes += [
            node_dict(p["id"], "Paper", p["title"], role="evidence", year=p.get("year"))
            for p in backend.paper_rows(evidence, limit=per_entity)
        ]
        if label == "Organization":
            nodes += _named_nodes(backend, _researchers_on(backend, [entity_id], evidence)[:per_entity + 1], "connector")
    return _assemble(backend, nodes, computed)
