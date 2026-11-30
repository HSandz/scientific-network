"""The part of the graph that shows why a result holds.

Every node carries a ``role``: ``result`` (what was asked for, with its ``rank``, ``value``
and the metric that value measures), ``comparison`` (the entries just after a short
ranking, not part of the result), ``anchor`` (what the question is about), ``connector``
(what links them) or ``evidence`` (representative papers).

Edges come in three kinds and the difference is never hidden:

* ``graph`` edges are stored in the graph, with their direction and relation;
* ``paper_affiliation`` edges say on which of the **shown** papers a researcher listed an
  organization, from the per-paper triples. The stored researcher-level
  ``AFFILIATED_WITH`` edge ("ever listed it") is never drawn beside papers, because it
  would credit an organization with papers on which it was not listed;
* ``computed`` edges are counts made by this query (for example, how many of an
  organization's matching papers are linked to a method). They are not relationships in
  the graph.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Iterable

MAX_RESULT_NODES = 10
MAX_ANCHORS = 4
MAX_LIST_PAPERS = 12
MAX_LEADER_PAPERS = 5
MAX_CONNECTORS = 8
MAX_COMPARED_EVIDENCE = 4
MAX_TREND_EVIDENCE = 4
EVIDENCE_RELATIONS: tuple[str, ...] = (
    "AUTHORED", "USES_METHOD", "ADDRESSES_TASK", "USES_DATASET", "HAS_TOPIC",
    "COLLABORATED_WITH", "COAUTHORED_WITH", "CITES",
)
#: Stored relations whose support count covers the whole corpus, whatever the question asked.
CORPUS_WIDE_RELATIONS = frozenset({"COLLABORATED_WITH", "COAUTHORED_WITH"})
SUBJECT_RELATIONS: tuple[str, ...] = ("HAS_TOPIC", "USES_METHOD", "ADDRESSES_TASK", "USES_DATASET")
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
    metric: str | None = None,
    metric_label: str | None = None,
) -> dict[str, Any]:
    node: dict[str, Any] = {"id": node_id, "label": label, "name": name}
    if value is None:
        metric = metric_label = None
    for key, item in (("role", role), ("rank", rank), ("value", value), ("year", year),
                      ("metric", metric), ("metric_label", metric_label)):
        if item is not None:
            node[key] = item
    return node


def edge_dict(edge: dict[str, Any]) -> dict[str, Any]:
    out = {
        "edge_id": str(edge["edge_id"]),
        "relation": edge["relation"],
        "source": edge["source"],
        "target": edge["target"],
        "support_count": edge.get("support_count"),
        "kind": edge.get("kind") or "graph",
    }
    for key in ("paper_ids", "joint_with", "scope"):
        if edge.get(key):
            out[key] = edge[key]
    return out


def computed_edge(
    source: str, target: str, papers: int, relation: str = COMPUTED_RELATION, joint_with: list[str] | None = None,
) -> dict[str, Any]:
    edge = {
        "edge_id": f"computed:{relation}:{source}:{target}",
        "relation": relation,
        "source": source,
        "target": target,
        "support_count": papers,
        "kind": "computed",
    }
    if joint_with:
        edge["joint_with"] = joint_with
    return edge


def _named_nodes(backend: Any, ids: list[str], role: str) -> list[dict[str, Any]]:
    if not ids:
        return []
    return [
        node_dict(n["id"], n["label"], n["name"], role=role, year=n.get("year"))
        for n in backend.get_nodes_by_ids(ids)
    ]


def _most_frequent(groups: dict[str, list[str]], limit: int) -> list[str]:
    return [k for k, _ in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:limit]]


def _researchers_on(backend: Any, organization_ids: list[str], paper_ids: list[str]) -> list[str]:
    """Who links these organizations to these papers.

    With organizations, only the researchers who listed one of them on one of the papers;
    none when that is not recorded, because the papers' other authors would not be links.
    """
    if organization_ids:
        index = backend.affiliations
        if index is None or not index.has_authorships:
            return []
        return _most_frequent(index.researchers_at(organization_ids, paper_ids), MAX_CONNECTORS)
    return _most_frequent(backend.paper_groups(paper_ids, "researcher"), MAX_CONNECTORS)


def _paper_affiliation_edges(backend: Any, nodes: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Researcher → organization links that hold on the papers in this view."""
    index = backend.affiliations
    if index is None or not index.has_authorships:
        return []
    papers = [i for i, n in nodes.items() if n["label"] == "Paper"]
    if not papers:
        return []
    edges: list[dict[str, Any]] = []
    for organization, node in nodes.items():
        if node["label"] != "Organization":
            continue
        for researcher, listed_on in sorted(index.researchers_at([organization], papers).items()):
            if researcher in nodes:
                edges.append({
                    "edge_id": f"affiliation:{researcher}:{organization}",
                    "relation": "AFFILIATED_WITH",
                    "source": researcher,
                    "target": organization,
                    "support_count": len(listed_on),
                    "kind": "paper_affiliation",
                    "paper_ids": listed_on,
                })
    return edges


def _assemble(
    backend: Any, nodes: list[dict[str, Any]], computed: list[dict[str, Any]], *, filtered: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    unique: dict[str, dict[str, Any]] = {}
    for node in nodes:
        unique.setdefault(node["id"], node)
    stored = [edge_dict(e) for e in backend.induced_edges(list(unique), list(EVIDENCE_RELATIONS))]
    if filtered:
        # The stored count is over all papers; beside a restricted result it would read as restricted.
        for edge in stored:
            if edge["relation"] in CORPUS_WIDE_RELATIONS:
                edge["support_count"] = None
                edge["scope"] = "whole_corpus"
    edges = stored + [edge_dict(e) for e in _paper_affiliation_edges(backend, unique)]
    edges += [edge_dict(e) for e in computed if e["source"] in unique and e["target"] in unique]
    return list(unique.values()), edges


def _evidence_papers(backend: Any, paper_ids: list[str], limit: int) -> list[dict[str, Any]]:
    return [
        node_dict(p["id"], "Paper", p["title"], role="evidence", year=p.get("year"))
        for p in backend.paper_rows(paper_ids, limit=limit)
    ]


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
    anchor_ids = [i for key, values in filters.items() if key.endswith("_id") for i in values[:MAX_ANCHORS]]
    nodes = _named_nodes(backend, anchor_ids, "anchor")
    nodes += [
        node_dict(r["id"], "Paper", r["title"], role="result", rank=position, value=r.get("in_citations"),
                  year=r.get("year"), metric="in_citations", metric_label="Citations inside the corpus")
        for position, r in enumerate(shown, 1)
    ]
    organizations = filters.get("organization_id") or []
    # Organizations reach papers only through researchers; a bare list is joined by its authors.
    if organizations or not anchor_ids:
        nodes += _named_nodes(backend, _researchers_on(backend, organizations, paper_ids), "connector")
    return _assemble(backend, nodes, [], filtered=bool(filters))


def ranked_graph(
    backend: Any,
    rows: list[dict[str, Any]],
    *,
    anchor_ids: Iterable[str] = (),
    value_key: str = "paper_count",
    metric_label: str | None = None,
    papers_by_id: dict[str, Iterable[str]] | None = None,
    compare: bool = False,
    context_rows: list[dict[str, Any]] | None = None,
    filtered: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The leading entities of a ranking, what they are ranked about, and the leader's evidence.

    Rows carry ``id``, ``name`` and ``type``. A computed edge joins a ranked entity to an
    anchor. Its count is **that pair's** number of papers: the entity's complete matching set
    (``papers_by_id``) intersected with the papers linked to that anchor. When the result
    had to satisfy anchors of several kinds at once, each edge names the others
    (``joint_with``), because the count satisfies all of them. Without the paper sets, a
    stored count (``subject_papers``) is used only when there is exactly one anchor.

    The leader (each side, in a comparison) also gets the chain behind its count: papers,
    and for an organization the researchers who listed it on them.
    """
    shown = rows[:MAX_RESULT_NODES]
    if not shown:
        return [], []
    nodes = _named_nodes(backend, list(dict.fromkeys(anchor_ids))[:MAX_ANCHORS], "anchor")
    anchors = [n["id"] for n in nodes]
    kinds = {a: a.split(":", 1)[0] for a in anchors}
    linked = {a: backend.linked_paper_ids(kinds[a], [a]) for a in anchors} if papers_by_id is not None else {}
    computed: list[dict[str, Any]] = []

    def connect(row: dict[str, Any], rid: str) -> None:
        for anchor in anchors:
            if papers_by_id is not None and rid in papers_by_id:
                count = len(set(papers_by_id[rid]) & linked[anchor])
            else:
                count = int(row.get("subject_papers") or 0) if len(anchors) == 1 else 0
            if count:
                joint = [other for other in anchors if kinds[other] != kinds[anchor]]
                computed.append(computed_edge(rid, anchor, count, joint_with=joint or None))

    def add(row: dict[str, Any], role: str, position: int | None) -> None:
        rid = str(row["id"])
        if rid in anchors:
            return
        rank = row.get("rank") or position
        nodes.append(node_dict(
            rid, str(row.get("type") or ""), str(row.get("name") or rid), role=role,
            rank=None if rank is None else int(rank), value=row.get(value_key),
            metric=value_key, metric_label=metric_label,
        ))
        connect(row, rid)

    for position, row in enumerate(shown, 1):
        add(row, "result", position)
    for row in list(context_rows or [])[: max(0, MAX_RESULT_NODES - len(shown))]:
        add(row, "comparison", None)

    # A comparison shows what stands behind each side; a ranking, what stands behind its leader.
    explained = shown[:MAX_COMPARED_EVIDENCE] if compare else shown[:1]
    per_entity = 3 if compare else MAX_LEADER_PAPERS
    for row in explained:
        evidence = list(row.get("paper_ids") or [])[:per_entity]
        if not evidence:
            continue
        nodes += _evidence_papers(backend, evidence, per_entity)
        if row.get("type") == "Organization":
            researchers = _researchers_on(backend, [str(row["id"])], evidence)
            nodes += _named_nodes(backend, researchers[:per_entity + 1], "connector")
    return _assemble(backend, nodes, computed, filtered=filtered)


def subject_graph(
    backend: Any,
    rows: list[dict[str, Any]],
    *,
    value_key: str | None,
    metric_label: str | None,
    papers_by_id: dict[str, list[str]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Subjects (topics, methods, tasks, datasets) with example papers and their stored links."""
    shown = rows[:MAX_RESULT_NODES]
    nodes = [
        node_dict(str(r["id"]), str(r["type"]), str(r["name"]), role="result", rank=r.get("rank"),
                  value=r.get(value_key) if value_key else None, metric=value_key, metric_label=metric_label)
        for r in shown
    ]
    for row in shown[:MAX_TREND_EVIDENCE]:
        nodes += _evidence_papers(backend, papers_by_id.get(str(row["id"]), []), 3)
    if not any(n["label"] == "Paper" for n in nodes):
        return nodes, []
    return _assemble(backend, nodes, [], filtered=True)


def papers_and_subjects_graph(backend: Any, paper_ids: list[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Papers a finding rests on, joined by the stored subjects at least two of them share."""
    papers = _evidence_papers(backend, paper_ids[:MAX_LIST_PAPERS], MAX_LIST_PAPERS)
    if not papers:
        return [], []
    links = backend.neighbors([p["id"] for p in papers], predicates=list(SUBJECT_RELATIONS), direction="outgoing")
    shared: dict[str, list[str]] = defaultdict(list)
    for row in links["rows"]:
        shared[row["neighbor_id"]].append(row["center_id"])
    connectors = _most_frequent({k: v for k, v in shared.items() if len(set(v)) > 1}, MAX_CONNECTORS)
    return _assemble(backend, papers + _named_nodes(backend, connectors, "connector"), [], filtered=True)
