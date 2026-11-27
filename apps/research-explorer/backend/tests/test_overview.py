"""The subject overview: selection rules offline, and the endpoint on the enriched database."""

from pathlib import Path
import sys

APP_DIR = Path(__file__).resolve().parents[2]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from backend.services.overview import select_overview  # noqa: E402

from .test_enriched_node_detail import enriched  # noqa: E402,F401  (fixture; skips without 7690)


def method(i, papers):
    return {"id": f"method:{i}", "name": f"m{i}", "papers": papers}


def subject(m, key, label, shared):
    return {"method": f"method:{m}", "id": f"{label.lower()}:{key}", "name": key, "label": label, "shared": shared}


def test_quotas_thresholds_and_largest_component():
    methods = [method(1, 30), method(2, 20), method(3, 10)]
    subjects = [  # strongest first, as the query returns them
        subject(1, "a", "Task", 9),
        subject(1, "b", "Task", 8),
        subject(1, "c", "Task", 7),  # over the two-task quota
        subject(1, "d", "Dataset", 5),
        subject(1, "e", "Dataset", 4),  # over the one-dataset quota
        subject(2, "a", "Task", 2),
        subject(3, "lonely", "Task", 3),
        subject(3, "weak", "Dataset", 1),  # below the shared-paper threshold
    ]
    pairs = [{"a": "method:1", "b": "method:3", "shared": 2}]  # below the method-pair threshold
    nodes, links = select_overview(methods, subjects, pairs)
    ids = {n["id"] for n in nodes}
    assert ids == {"method:1", "method:2", "task:a", "task:b", "dataset:d"}
    assert {(l["source"], l["target"]) for l in links} == {
        ("method:1", "task:a"), ("method:1", "task:b"), ("method:1", "dataset:d"), ("method:2", "task:a")
    }
    assert all(l["shared_papers"] >= 2 for l in links)
    one_task, _ = select_overview(methods, subjects, pairs, tasks_per_method=1)
    assert "task:b" not in {n["id"] for n in one_task}


def test_a_strong_method_pair_joins_two_parts():
    methods = [method(1, 30), method(3, 10)]
    subjects = [subject(1, "a", "Task", 9), subject(3, "z", "Task", 3)]
    nodes, links = select_overview(methods, subjects, [{"a": "method:1", "b": "method:3", "shared": 3}])
    assert len(nodes) == 4 and len(links) == 3


def test_overview_endpoint_is_connected_and_labelled(enriched):  # noqa: F811
    client, repo = enriched
    res = client.get("/api/graph/overview")
    assert res.status_code == 200, res.text[:200]
    body = res.json()
    ids = {n["id"] for n in body["nodes"]}
    assert 20 <= len(ids) <= 60 and all(n["name"] and n["papers"] > 0 for n in body["nodes"])
    reached, todo = {body["nodes"][0]["id"]}, [body["nodes"][0]["id"]]
    while todo:
        at = todo.pop()
        for link in body["links"]:
            for a, b in ((link["source"], link["target"]), (link["target"], link["source"])):
                if a == at and b not in reached:
                    reached.add(b)
                    todo.append(b)
    assert reached == ids
    assert "Not a link stored in the graph" in body["link_meaning"]
    # One link checked against the database directly.
    link = next(l for l in body["links"] if l["target"].startswith("task:"))
    rows = repo.run_read(
        "MATCH (:Method {id: $m})<-[:USES_METHOD]-(p:Paper)-[:ADDRESSES_TASK]->(:Task {id: $t}) RETURN count(DISTINCT p) AS n",
        {"m": link["source"], "t": link["target"]},
    )
    assert rows[0]["n"] == link["shared_papers"]
    assert client.get("/api/graph/overview?methods=99").status_code == 422
