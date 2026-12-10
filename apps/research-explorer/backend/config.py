"""Configuration and environment loading for the Research Explorer backend."""

from dataclasses import dataclass, field
import os
from pathlib import Path

from dotenv import load_dotenv


REPO_ROOT = Path(__file__).resolve().parents[3]
APP_ROOT = Path(__file__).resolve().parents[1]

# Expected release v4 inventory constants (D040 corrected release graph)
EXPECTED_GRAPH_VERSION = "release-d3c788c3114a"
EXPECTED_GRAPH_SHA256 = "6f665a946cec7473889a09e883a3ef88469de867cb1054d6a3b145239ea59c90"
EXPECTED_TOTAL_NODES = 47875
EXPECTED_TOTAL_EDGES = 225731
EXPECTED_FACTUAL_EDGES = 110026

EXPECTED_NODES_BY_LABEL: dict[str, int] = {
    "Researcher": 32189,
    "Paper": 13617,
    "Organization": 2047,
    "Topic": 20,
    "Venue": 2,
}

EXPECTED_EDGES_BY_RELATION: dict[str, int] = {
    "AUTHORED": 50437,
    "AFFILIATED_WITH": 38664,
    "PUBLISHED_IN": 13617,
    "CITES": 7308,
    "HAS_TOPIC": 14222,
    "SUBTOPIC_OF": 16,
    "COAUTHORED_WITH": 80482,
    "COLLABORATED_WITH": 13031,
    "RESEARCHES_TOPIC": 5622,
    "CONTRIBUTES_TO_TOPIC": 2332,
}

# Expected enriched graph v3 inventory constants (D042 final exam, bolt://127.0.0.1:7690)
EXPECTED_ENRICHED_GRAPH_VERSION = "enriched-cb371912e308"
EXPECTED_ENRICHED_TOTAL_NODES = 50144
EXPECTED_ENRICHED_TOTAL_EDGES = 242048

EXPECTED_ENRICHED_NODES_BY_LABEL: dict[str, int] = {
    **EXPECTED_NODES_BY_LABEL,
    "Organization": 2312,  # 2,047 v4 + 265 wikidata_parent
    "Method": 954,
    "Task": 679,
    "Dataset": 371,
}

EXPECTED_ENRICHED_EDGES_BY_RELATION: dict[str, int] = {
    **EXPECTED_EDGES_BY_RELATION,
    "USES_METHOD": 7911,
    "ADDRESSES_TASK": 4591,
    "USES_DATASET": 2733,
    "APPLIED_TO": 167,
    "EVALUATED_ON": 31,
    "PART_OF": 783,
    "MEMBER_OF": 85,
    "RELATED_TO": 16,
}

RAG_INDEX_LABELS: frozenset[str] = frozenset({"RagChunk", "RagEntityDesc", "RagReport"})


def _default_affiliation_index() -> Path:
    """The newest locally built index. v2 adds who listed each organization on each paper."""
    root = REPO_ROOT / "data" / "processed"
    newest = root / "navigator-affiliations-v2" / "index.json.gz"
    return newest if newest.is_file() else root / "navigator-affiliations-v1" / "index.json.gz"


@dataclass(frozen=True)
class Settings:
    neo4j_uri: str
    neo4j_username: str
    neo4j_password: str
    neo4j_database: str
    host: str
    port: int
    cors_origins: tuple[str, ...]
    query_timeout_seconds: float
    max_neighbor_limit: int
    max_search_limit: int
    max_table_page_size: int
    graph_artifact_path: Path
    analysis_artifact_path: Path
    summary_artifact_path: Path
    network_views_path: Path
    audit_results_path: Path
    quality_config_path: Path = REPO_ROOT / "configs" / "quality-agent-release-v2.yaml"
    topic_eval_path: Path = REPO_ROOT / "reports" / "release-v3" / "topic-eval-agent.json"
    historical_topic_reuse_path: Path = REPO_ROOT / "reports" / "release-v4" / "historical-topic-reuse-v2.json"
    ledger_sqlite_path: Path | None = None
    production: bool = False
    analysis_v2_dir: Path = REPO_ROOT / "reports" / "final-exam" / "analysis-v2"
    rag_reports_dir: Path = REPO_ROOT / "reports" / "final-exam" / "rag-v1"
    rag_vectors_sqlite: Path = REPO_ROOT / "data" / "processed" / "rag-v1" / "vectors.sqlite"
    rag_config_path: Path = REPO_ROOT / "configs" / "rag-v1.yaml"
    # Organization -> papers from the per-paper affiliation triples (backend/scripts/build_affiliation_index.py).
    affiliation_index_path: Path = field(default_factory=lambda: _default_affiliation_index())
    enrichment_summary_path: Path = REPO_ROOT / "reports" / "enrichment-v3" / "graph-summary.json"
    enrichment_quality_path: Path = REPO_ROOT / "reports" / "enrichment-v3" / "quality.json"
    cooccurrence_path: Path = REPO_ROOT / "reports" / "enrichment-v1" / "cooccurrence.json"
    qa_eval_results_path: Path = REPO_ROOT / "reports" / "final-exam" / "qa-eval-v1" / "results.json"
    llm_base_url: str | None = None
    llm_model: str | None = None
    llm_provider: str | None = None
    llm_api_key_env: str | None = None
    llm_provider_order: str | None = None
    llm_service_tier: str | None = None
    #: Replaces the per-client request limit for a test server; 0 turns it off. Ignored in production.
    test_rate_limit_max_requests: int | None = None
    candidate_bundle: dict | None = None


def _candidate_settings(manifest: Path) -> Settings:
    from scientific_network.quality.phase4_bundle import API_PORT, BOLT_URI, read_bundle

    if os.environ.get("EXPLORER_PRODUCTION", "").lower() == "true":
        raise ValueError("candidate staging profile requires local mode")
    if os.environ.get("EXPLORER_NEO4J_URI", BOLT_URI) != BOLT_URI:
        raise ValueError("candidate staging profile requires its dedicated loopback Bolt URI")
    password = os.environ.get("EXPLORER_CANDIDATE_PASSWORD")
    if not password:
        raise ValueError("isolated staging credential is required")
    bundle = read_bundle(manifest, REPO_ROOT)
    paths = bundle["paths"]
    source, analysis, index, explorer = (paths[k] for k in ("source", "analysis", "rag", "explorer"))
    unavailable = explorer / "evaluation-unavailable"
    return Settings(
        neo4j_uri=BOLT_URI, neo4j_username="neo4j", neo4j_password=password, neo4j_database="neo4j",
        host="127.0.0.1", port=API_PORT, cors_origins=("http://127.0.0.1:15173",),
        query_timeout_seconds=30.0, max_neighbor_limit=250, max_search_limit=100, max_table_page_size=100,
        graph_artifact_path=paths["graph"], analysis_artifact_path=explorer / "analysis.json",
        summary_artifact_path=explorer / "base-summary.json", network_views_path=explorer / "network-views.json",
        audit_results_path=unavailable, quality_config_path=unavailable, topic_eval_path=unavailable,
        historical_topic_reuse_path=unavailable, enrichment_quality_path=unavailable, qa_eval_results_path=unavailable,
        ledger_sqlite_path=source / "ledger.sqlite", affiliation_index_path=source / "affiliations.json.gz",
        enrichment_summary_path=explorer / "enriched-summary.json", cooccurrence_path=explorer / "cooccurrence.json",
        analysis_v2_dir=analysis, rag_reports_dir=index, rag_vectors_sqlite=index / "vectors.sqlite",
        rag_config_path=paths["rag_config"], candidate_bundle=bundle,
    )


def _test_rate_limit(production: bool) -> int | None:
    raw = os.environ.get("EXPLORER_TEST_RATE_LIMIT_MAX_REQUESTS", "").strip()
    if production or not raw:
        return None
    value = int(raw)
    if value < 0:
        raise ValueError("EXPLORER_TEST_RATE_LIMIT_MAX_REQUESTS must be 0 (off) or a positive number")
    return value


def load_settings() -> Settings:
    """Load configuration from environment variables and ignored local .env files.

    Never hardcodes or logs database passwords.
    Note: The root .env sets NEO4J_URI=bolt://localhost:7687 for the historical pilot DB,
    so we check EXPLORER_NEO4J_URI first and default to bolt://127.0.0.1:7689 for the
    isolated neo4j-five-year release service unless NEO4J_URI explicitly targets port 7689
    or a custom container hostname.
    """
    if manifest := os.environ.get("EXPLORER_CANDIDATE_BUNDLE"):
        return _candidate_settings(Path(manifest))
    app_env = APP_ROOT / ".env"
    root_env = REPO_ROOT / ".env"
    if app_env.exists():
        load_dotenv(app_env, override=False)
    if root_env.exists():
        load_dotenv(root_env, override=False)

    explicit_explorer_uri = os.environ.get("EXPLORER_NEO4J_URI")
    raw_neo4j_uri = os.environ.get("NEO4J_URI", "")
    if explicit_explorer_uri:
        neo4j_uri = explicit_explorer_uri
    elif raw_neo4j_uri and ":7687" not in raw_neo4j_uri and ":7688" not in raw_neo4j_uri:
        neo4j_uri = raw_neo4j_uri
    else:
        neo4j_uri = "bolt://127.0.0.1:7689"

    # Retrieve password from environment without any hardcoded fallback secret.
    neo4j_password = os.environ.get("NEO4J_PASSWORD", "")
    neo4j_username = os.environ.get("NEO4J_USERNAME", "neo4j")
    neo4j_database = os.environ.get("NEO4J_DATABASE", "neo4j")

    # Bind strictly to 127.0.0.1 by default (never 0.0.0.0) per security guidelines.
    host = os.environ.get("EXPLORER_HOST", "127.0.0.1")
    if host == "0.0.0.0":
        host = "127.0.0.1"
    port = int(os.environ.get("EXPLORER_PORT", "8000"))

    raw_cors = os.environ.get(
        "EXPLORER_CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://127.0.0.1:4173",
    )
    cors_origins = tuple(origin.strip() for origin in raw_cors.split(",") if origin.strip() and origin.strip() != "*")

    production = os.environ.get("EXPLORER_PRODUCTION", "").lower() == "true"

    return Settings(
        neo4j_uri=neo4j_uri,
        neo4j_username=neo4j_username,
        neo4j_password=neo4j_password,
        neo4j_database=neo4j_database,
        host=host,
        port=port,
        cors_origins=cors_origins,
        production=production,
        test_rate_limit_max_requests=_test_rate_limit(production),
        ledger_sqlite_path=Path(os.environ["EXPLORER_LEDGER_SQLITE_PATH"]) if os.environ.get("EXPLORER_LEDGER_SQLITE_PATH") else None,
        query_timeout_seconds=float(os.environ.get("EXPLORER_QUERY_TIMEOUT", "15.0")),
        max_neighbor_limit=250,
        max_search_limit=100,
        max_table_page_size=100,
        graph_artifact_path=Path(
            os.environ.get(
                "EXPLORER_GRAPH_PATH",
                str(REPO_ROOT / "data" / "processed" / "release-graph-v4" / "graph.json"),
            )
        ),
        analysis_artifact_path=Path(
            os.environ.get(
                "EXPLORER_ANALYSIS_PATH",
                str(REPO_ROOT / "reports" / "release-v4" / "analysis.json"),
            )
        ),
        summary_artifact_path=Path(
            os.environ.get(
                "EXPLORER_SUMMARY_PATH",
                str(REPO_ROOT / "reports" / "release-v4" / "graph-summary.json"),
            )
        ),
        network_views_path=Path(
            os.environ.get(
                "EXPLORER_NETWORK_VIEWS_PATH",
                str(REPO_ROOT / "reports" / "final-report" / "network-views-v4-v1" / "network-views.json"),
            )
        ),
        audit_results_path=Path(
            os.environ.get(
                "EXPLORER_AUDIT_RESULTS_PATH",
                str(REPO_ROOT / "reports" / "release-v4" / "audit-results-agent-v2.json"),
            )
        ),
        quality_config_path=Path(
            os.environ.get(
                "EXPLORER_QUALITY_CONFIG_PATH",
                str(REPO_ROOT / "configs" / "quality-agent-release-v2.yaml"),
            )
        ),
        topic_eval_path=Path(
            os.environ.get(
                "EXPLORER_TOPIC_EVAL_PATH",
                str(REPO_ROOT / "reports" / "release-v3" / "topic-eval-agent.json"),
            )
        ),
        historical_topic_reuse_path=Path(
            os.environ.get(
                "EXPLORER_TOPIC_REUSE_PATH",
                str(REPO_ROOT / "reports" / "release-v4" / "historical-topic-reuse-v2.json"),
            )
        ),
        affiliation_index_path=Path(
            os.environ.get(
                "EXPLORER_AFFILIATION_INDEX_PATH",
                str(_default_affiliation_index()),
            )
        ),
        analysis_v2_dir=Path(
            os.environ.get(
                "EXPLORER_ANALYSIS_V2_DIR",
                str(REPO_ROOT / "reports" / "final-exam" / "analysis-v2"),
            )
        ),
        rag_reports_dir=Path(
            os.environ.get(
                "EXPLORER_RAG_REPORTS_DIR",
                str(REPO_ROOT / "reports" / "final-exam" / "rag-v1"),
            )
        ),
        rag_vectors_sqlite=Path(
            os.environ.get(
                "EXPLORER_RAG_VECTORS_SQLITE",
                str(REPO_ROOT / "data" / "processed" / "rag-v1" / "vectors.sqlite"),
            )
        ),
        rag_config_path=Path(
            os.environ.get(
                "EXPLORER_RAG_CONFIG_PATH",
                str(REPO_ROOT / "configs" / "rag-v1.yaml"),
            )
        ),
        enrichment_summary_path=Path(
            os.environ.get(
                "EXPLORER_ENRICHMENT_SUMMARY_PATH",
                str(REPO_ROOT / "reports" / "enrichment-v3" / "graph-summary.json"),
            )
        ),
        enrichment_quality_path=Path(
            os.environ.get(
                "EXPLORER_ENRICHMENT_QUALITY_PATH",
                str(REPO_ROOT / "reports" / "enrichment-v3" / "quality.json"),
            )
        ),
        cooccurrence_path=Path(
            os.environ.get(
                "EXPLORER_COOCCURRENCE_PATH",
                str(REPO_ROOT / "reports" / "enrichment-v1" / "cooccurrence.json"),
            )
        ),
        qa_eval_results_path=Path(
            os.environ.get(
                "EXPLORER_QA_EVAL_RESULTS_PATH",
                str(REPO_ROOT / "reports" / "final-exam" / "qa-eval-v1" / "results.json"),
            )
        ),
        llm_base_url=os.environ.get("EXPLORER_LLM_BASE_URL") or None,
        llm_model=os.environ.get("EXPLORER_LLM_MODEL") or None,
        llm_provider=os.environ.get("EXPLORER_LLM_PROVIDER") or None,
        llm_api_key_env=os.environ.get("EXPLORER_LLM_API_KEY_ENV") or None,
        llm_provider_order=os.environ.get("EXPLORER_LLM_PROVIDER_ORDER") or None,
        llm_service_tier=os.environ.get("EXPLORER_LLM_SERVICE_TIER") or None,
    )
