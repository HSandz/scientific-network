"""Read-only sweep of node detail over the enriched database (default Bolt 7690).

Guards the failure where node detail rejected a label or predicate the graph holds.
"""

from dataclasses import replace
import os
from pathlib import Path
import sys
from urllib.parse import quote

from fastapi.testclient import TestClient
import pytest

APP_DIR = Path(__file__).resolve().parents[2]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from backend.config import (  # noqa: E402
    EXPECTED_ENRICHED_EDGES_BY_RELATION,
    EXPECTED_ENRICHED_NODES_BY_LABEL,
    load_settings,
)
from backend.main import create_app  # noqa: E402
from backend.repositories.neo4j_repo import Neo4jRepository  # noqa: E402

ENRICHED_URI = os.environ.get("EXPLORER_ENRICHED_NEO4J_URI", "bolt://127.0.0.1:7690")


@pytest.fixture(scope="module")
def enriched():
    cfg = replace(load_settings(), neo4j_uri=ENRICHED_URI)
    repo = Neo4jRepository(cfg)
    inv = repo.verify_inventory(use_cache=False)
    if not inv["connected"] or inv.get("graph_mode") != "enriched":
        repo.close()
        pytest.skip(f"Enriched database is not available at {ENRICHED_URI}: {inv['warnings']}")
    app = create_app(cfg, repo=repo, background_warmup=False)
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, repo
    repo.close()


def assert_detail(client: TestClient, node_id: str) -> dict:
    res = client.get(f"/api/nodes/{quote(node_id, safe=':')}")
    assert res.status_code == 200, (node_id, res.status_code, res.text[:200])
    return res.json()


@pytest.mark.parametrize("label", sorted(EXPECTED_ENRICHED_NODES_BY_LABEL))
def test_node_detail_for_every_label(enriched, label):
    client, repo = enriched
    # Labels come from the fixed inventory above, never from input.
    rows = repo.run_read(f"MATCH (n:`{label}`) RETURN n.id AS id ORDER BY n.id LIMIT 1")
    assert rows, label
    assert assert_detail(client, rows[0]["id"])["node"]["label"] == label


@pytest.mark.parametrize("relation", sorted(EXPECTED_ENRICHED_EDGES_BY_RELATION))
def test_node_detail_for_both_ends_of_every_relation(enriched, relation):
    client, repo = enriched
    rows = repo.run_read(
        f"MATCH (a)-[r:`{relation}`]->(b) RETURN a.id AS source, b.id AS target ORDER BY a.id, b.id LIMIT 1"
    )
    assert rows, relation
    for node_id in (rows[0]["source"], rows[0]["target"]):
        detail = assert_detail(client, node_id)
        assert relation in detail["relation_counts"], (node_id, detail["relation_counts"])
