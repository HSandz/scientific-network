"""Offline guards against a stale or failing API reaching the user unnoticed."""

import json
from pathlib import Path
import shutil
import subprocess
import sys

from fastapi.testclient import TestClient
import pytest

APP_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = APP_DIR.parents[1]
for entry in (APP_DIR, Path(__file__).resolve().parent):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from backend.build_info import API_BUILD, compute_api_build  # noqa: E402
from backend.config import (  # noqa: E402
    EXPECTED_ENRICHED_EDGES_BY_RELATION,
    EXPECTED_ENRICHED_NODES_BY_LABEL,
    load_settings,
)
from backend.main import SERVER_ERROR_DETAIL, create_app  # noqa: E402
from backend.models.schemas import ConnectedEntityGroup, NodeLabelEnum, RelationEnum  # noqa: E402
from backend.repositories.artifact_store import ArtifactStore  # noqa: E402

from test_unit import FakeNeo4jRepository  # noqa: E402

ENRICHED_MANIFEST = REPO_ROOT / "reports" / "enrichment-v3" / "graph-summary.json"


def make_client() -> TestClient:
    cfg = load_settings()
    store = ArtifactStore(
        summary_path=cfg.summary_artifact_path,
        analysis_path=cfg.analysis_artifact_path,
        network_views_path=cfg.network_views_path,
        audit_results_path=cfg.audit_results_path,
        graph_artifact_path=cfg.graph_artifact_path,
    )
    app = create_app(cfg, repo=FakeNeo4jRepository(), store=store, background_warmup=False)
    return TestClient(app, raise_server_exceptions=False)


def test_enums_cover_every_label_and_predicate_in_the_enriched_manifest():
    counts = json.loads(ENRICHED_MANIFEST.read_text())["counts"]
    labels, relations = set(), set()
    for layer in ("v4_layer", "enrichment_layer"):
        labels |= set(counts[layer]["nodes_by_label"])
        relations |= set(counts[layer]["edges_by_relation"])
    assert labels <= {item.value for item in NodeLabelEnum}
    assert relations <= {item.value for item in RelationEnum}
    # The inventory the health check enforces must name the same sets.
    assert labels == set(EXPECTED_ENRICHED_NODES_BY_LABEL)
    assert relations == set(EXPECTED_ENRICHED_EDGES_BY_RELATION)


@pytest.mark.parametrize("failure", ["constructor", "response_model"])
def test_response_model_failure_is_a_500_without_internal_text(failure, caplog):
    client = make_client()
    service = client.app.state.explorer_service

    if failure == "constructor":
        def broken(*_args, **_kwargs):
            return ConnectedEntityGroup(
                relation="NOT_A_PREDICATE", direction="out",
                evidence_kind="observed", total_count=1, items=[],
            )
    else:
        def broken(*_args, **_kwargs):
            return {"unexpected_field": "NOT_A_PREDICATE"}

    service.get_node_detail = broken
    res = client.get("/api/nodes/researcher:openalex:A5017743551")

    assert res.status_code == 500
    assert res.json() == {"detail": SERVER_ERROR_DETAIL}
    assert "NOT_A_PREDICATE" not in res.text
    assert "Response model validation failed" in caplog.text


def test_plain_value_errors_stay_bad_requests():
    client = make_client()

    def reject(*_args, **_kwargs):
        raise ValueError("Unknown label")

    client.app.state.explorer_service.get_node_detail = reject
    res = client.get("/api/nodes/researcher:openalex:A5017743551")
    assert res.status_code == 400
    assert res.json() == {"detail": "Unknown label"}


def test_health_reports_the_running_api_build():
    assert len(API_BUILD) == 12
    assert make_client().get("/api/health").json()["api_build"] == API_BUILD


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_frontend_computes_the_same_api_build():
    script = APP_DIR / "frontend" / "scripts" / "api-build.mjs"
    out = subprocess.run(["node", str(script)], check=True, capture_output=True, text=True).stdout
    assert out == compute_api_build()
