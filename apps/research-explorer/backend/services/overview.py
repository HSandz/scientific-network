"""The labelled overview of methods, tasks and datasets shown before any question or search.

Links count the papers that mention both ends. They are a display aggregation, not graph
predicates, and are never written to the graph. The cut-offs below are display thresholds only.
"""

from typing import Any

MAX_METHODS = 12
TASKS_PER_METHOD = 2
DATASETS_PER_METHOD = 1
MIN_SHARED_SUBJECT = 2
MIN_SHARED_METHODS = 3

# All read-only. A "mention" is a paper's extracted USES_METHOD, ADDRESSES_TASK or USES_DATASET edge.
TOP_METHODS_QUERY = """
MATCH (p:Paper)-[:USES_METHOD]->(m:Method)
RETURN m.id AS id, m.name AS name, count(DISTINCT p) AS papers
ORDER BY papers DESC, id LIMIT $limit
"""
SUBJECT_QUERY = """
MATCH (m:Method)<-[:USES_METHOD]-(p:Paper)-[:ADDRESSES_TASK|USES_DATASET]->(x)
WHERE m.id IN $ids AND (x:Task OR x:Dataset)
WITH m.id AS method, x, count(DISTINCT p) AS shared
WHERE shared >= $min_shared
RETURN method, x.id AS id, x.name AS name, CASE WHEN x:Task THEN 'Task' ELSE 'Dataset' END AS label, shared
ORDER BY shared DESC, id
"""
METHOD_PAIR_QUERY = """
MATCH (a:Method)<-[:USES_METHOD]-(p:Paper)-[:USES_METHOD]->(b:Method)
WHERE a.id IN $ids AND b.id IN $ids AND a.id < b.id
WITH a.id AS a, b.id AS b, count(DISTINCT p) AS shared
WHERE shared >= $min_shared
RETURN a, b, shared
ORDER BY shared DESC, a, b
"""
PAPER_COUNT_QUERY = """
MATCH (x:Method|Task|Dataset)<-[:USES_METHOD|ADDRESSES_TASK|USES_DATASET]-(p:Paper)
WHERE x.id IN $ids
RETURN x.id AS id, count(DISTINCT p) AS papers
"""


def select_overview(
    methods: list[dict[str, Any]],
    subjects: list[dict[str, Any]],
    pairs: list[dict[str, Any]],
    *,
    tasks_per_method: int = TASKS_PER_METHOD,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Choose nodes and links, then keep the largest connected component.

    Rows must arrive strongest first. Ties between equally large components go to the one
    holding the method with the most papers.
    """
    nodes: dict[str, dict[str, Any]] = {
        m["id"]: {"id": m["id"], "name": m["name"], "label": "Method", "papers": m["papers"]} for m in methods
    }
    links: list[dict[str, Any]] = []
    quota = {"Task": tasks_per_method, "Dataset": DATASETS_PER_METHOD}
    for method in methods:
        taken = {"Task": 0, "Dataset": 0}
        for row in subjects:
            label = row["label"]
            if row["method"] != method["id"] or row["shared"] < MIN_SHARED_SUBJECT or taken[label] >= quota[label]:
                continue
            taken[label] += 1
            nodes.setdefault(row["id"], {"id": row["id"], "name": row["name"], "label": label, "papers": 0})
            links.append({"source": method["id"], "target": row["id"], "shared_papers": row["shared"]})
    for row in pairs:
        if row["shared"] >= MIN_SHARED_METHODS and row["a"] in nodes and row["b"] in nodes:
            links.append({"source": row["a"], "target": row["b"], "shared_papers": row["shared"]})

    neighbours: dict[str, set[str]] = {node_id: set() for node_id in nodes}
    for link in links:
        neighbours[link["source"]].add(link["target"])
        neighbours[link["target"]].add(link["source"])
    best: set[str] = set()
    seen: set[str] = set()
    for start in nodes:  # methods first, most papers first
        if start in seen:
            continue
        component, todo = {start}, [start]
        while todo:
            for other in neighbours[todo.pop()]:
                if other not in component:
                    component.add(other)
                    todo.append(other)
        seen |= component
        if len(component) > len(best):
            best = component
    return (
        [n for n in nodes.values() if n["id"] in best],
        [link for link in links if link["source"] in best],
    )
