"""Synthetic checks for candidate settings and absence of production fallback."""
from pathlib import Path
import sys

import pytest

APP_DIR = Path(__file__).resolve().parents[2]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from backend.config import load_settings  # noqa: E402
from scientific_network.quality import phase4_bundle  # noqa: E402


def test_candidate_profile_ignores_legacy_env_and_requires_loopback(monkeypatch, tmp_path):
    monkeypatch.setenv("EXPLORER_CANDIDATE_BUNDLE", str(tmp_path / "manifest.json"))
    monkeypatch.setenv("EXPLORER_CANDIDATE_PASSWORD", "synthetic-test-password")
    monkeypatch.setenv("EXPLORER_ANALYSIS_V2_DIR", "/historical")
    monkeypatch.setenv("EXPLORER_LLM_BASE_URL", "https://example.invalid")
    monkeypatch.setenv("EXPLORER_PRODUCTION", "false")
    monkeypatch.setenv("EXPLORER_NEO4J_URI", "bolt://example.invalid:17690")
    with pytest.raises(ValueError, match="loopback"):
        load_settings()
    monkeypatch.delenv("EXPLORER_NEO4J_URI")
    monkeypatch.setenv("EXPLORER_PRODUCTION", "true")
    with pytest.raises(ValueError, match="local mode"):
        load_settings()
    monkeypatch.delenv("EXPLORER_PRODUCTION")
    with pytest.raises(FileNotFoundError):
        load_settings()
    paths = {key: tmp_path / key for key in ("source", "analysis", "rag", "explorer", "graph", "rag_config")}
    monkeypatch.setattr(phase4_bundle, "read_bundle", lambda *_: {"paths": paths, "status": "candidate-staging"})
    settings = load_settings()
    assert settings.analysis_v2_dir == paths["analysis"] and settings.neo4j_uri == phase4_bundle.BOLT_URI
    assert settings.ledger_sqlite_path == paths["source"] / "ledger.sqlite"
    assert settings.llm_base_url is None and not settings.production
