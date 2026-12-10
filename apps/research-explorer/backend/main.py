"""FastAPI application entrypoint for the Scientific Network Explorer backend."""

from collections import OrderedDict
from contextlib import asynccontextmanager
import logging
import sys
import time
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import ResponseValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from neo4j.exceptions import DriverError, Neo4jError
from pydantic import ValidationError
import uvicorn

# Ensure package imports work whether launched via `uvicorn backend.main:app --app-dir apps/research-explorer`
# or `python apps/research-explorer/backend/main.py`
APP_DIR = Path(__file__).resolve().parents[1]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from backend.api.navigator_routes import navigator_router  # noqa: E402
from backend.api.routes import router as api_router  # noqa: E402
from backend.config import Settings, load_settings  # noqa: E402
from backend.repositories.artifact_store import ArtifactStore  # noqa: E402
from backend.repositories.neo4j_repo import Neo4jRepository  # noqa: E402
from backend.services.explorer_service import ExplorerService  # noqa: E402
from backend.services.navigator_service import NavigatorService  # noqa: E402


logger = logging.getLogger("scientific_network.explorer")

SERVER_ERROR_DETAIL = "The server could not build this response."

ALLOWED_HTTP_METHODS: frozenset[str] = frozenset({"GET", "POST", "OPTIONS", "HEAD"})
RATE_LIMIT_WINDOW_SECONDS = 60.0
RATE_LIMIT_MAX_REQUESTS = 180


def create_app(
    settings: Settings | None = None,
    *,
    repo: Neo4jRepository | None = None,
    store: ArtifactStore | None = None,
    background_warmup: bool = True,
) -> FastAPI:
    """Create and configure the read-only Research Explorer FastAPI application.

    Public deployments expose read-only scientific data with bounded queries.
    There are no accounts, uploads, or state-mutating routes. CORS is not authentication.
    """
    cfg = settings or load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if getattr(app.state, "explorer_service", None) is None:
            active_repo = repo or Neo4jRepository(cfg)
            if cfg.candidate_bundle:
                inventory = active_repo.verify_inventory(use_cache=False)
                if not inventory["database_verified"]:
                    active_repo.close()
                    raise RuntimeError("Candidate database verification failed. " + " ".join(inventory["warnings"]))
            active_store = store or ArtifactStore(
                summary_path=cfg.summary_artifact_path,
                analysis_path=cfg.analysis_artifact_path,
                network_views_path=cfg.network_views_path,
                audit_results_path=cfg.audit_results_path,
                graph_artifact_path=cfg.graph_artifact_path,
                quality_config_path=cfg.quality_config_path,
                topic_eval_path=cfg.topic_eval_path,
                historical_topic_reuse_path=cfg.historical_topic_reuse_path,
                ledger_sqlite_path=cfg.ledger_sqlite_path,
                candidate=bool(cfg.candidate_bundle),
            )
            if background_warmup:
                active_store.start_background_ledger_warmup()
            app.state.neo4j_repo = active_repo
            app.state.artifact_store = active_store
            app.state.explorer_service = ExplorerService(active_repo, active_store)
            app.state.navigator_service = NavigatorService(cfg, repo=active_repo, store=active_store)
            if background_warmup and repo is None and store is None:
                app.state.navigator_service.warmup()
        yield
        nav_ref = getattr(app.state, "navigator_service", None)
        if nav_ref is not None:
            nav_ref.close()
        active_repo_ref = getattr(app.state, "neo4j_repo", None)
        if active_repo_ref is not None and repo is None:
            active_repo_ref.close()

    app = FastAPI(
        title="Scientific Network Explorer API",
        description=("Read-only local Phase 4 candidate staging API." if cfg.candidate_bundle else
                     "Read-only knowledge graph exploration API over AAAI & IJCAI 2021–2025 (Release v4)."),
        version="1.0.0",
        docs_url=None if cfg.production else "/docs",
        redoc_url=None if cfg.production else "/redoc",
        openapi_url=None if cfg.production else "/openapi.json",
        lifespan=lifespan,
    )

    # Pre-initialize state if custom repo/store passed (e.g. in unit tests)
    if repo is not None and store is not None:
        app.state.neo4j_repo = repo
        app.state.artifact_store = store
        app.state.explorer_service = ExplorerService(repo, store)
        app.state.navigator_service = NavigatorService(cfg, repo=repo, store=store)

    # Strict CORS allowlist (never wildcard '*')
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS", "HEAD"],
        allow_headers=["Content-Type", "Accept"],
    )

    request_log: OrderedDict[str, list[float]] = OrderedDict()
    # A test server may raise or turn off the limit. Production never does, whatever the settings say.
    test_limit = None if cfg.production else cfg.test_rate_limit_max_requests
    if test_limit is not None:
        logger.warning("Rate limit replaced for testing: %s", test_limit or "off")

    @app.middleware("http")
    async def security_and_rate_limit_middleware(request: Request, call_next):
        # 1. Enforce HTTP method allow-list (disable TRACE, PUT, DELETE, PATCH)
        if request.method not in ALLOWED_HTTP_METHODS or (
            request.method == "POST" and request.url.path not in {"/api/paths", "/api/ask"}
        ):
            return JSONResponse(
                status_code=405,
                content={"detail": f"HTTP method {request.method} is not permitted on this read-only API."},
            )

        # 2. Sliding-window rate limiting per client IP
        client_ip = request.client.host if request.client else "127.0.0.1"
        now = time.monotonic()
        # Bound memory even when many distinct public clients visit the service.
        timestamps = request_log.setdefault(client_ip, [])
        request_log.move_to_end(client_ip)
        if len(request_log) > 4096:
            request_log.popitem(last=False)
        cutoff = now - RATE_LIMIT_WINDOW_SECONDS
        while timestamps and timestamps[0] < cutoff:
            timestamps.pop(0)
        limit = RATE_LIMIT_MAX_REQUESTS if test_limit is None else test_limit
        if limit:
            if len(timestamps) >= limit:
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Rate limit exceeded. Please slow down requests."},
                )
            timestamps.append(now)

        if len(request.url.query) > 8192:
            return JSONResponse(status_code=414, content={"detail": "Query string too long."})
        if request.method == "POST":
            # Stream a bounded body before letting Pydantic parse it.
            max_body = 16384 if request.url.path == "/api/ask" else 4096
            body = bytearray()
            async for chunk in request.stream():
                body.extend(chunk)
                if len(body) > max_body:
                    return JSONResponse(status_code=413, content={"detail": "Request body too large."})
            request._body = bytes(body)

        response = await call_next(request)
        if cfg.candidate_bundle:
            response.headers["X-Release-Status"] = cfg.candidate_bundle["status"]
            response.headers["X-Graph-Version"] = cfg.candidate_bundle["graph_version"]
            response.headers["X-Index-Version"] = cfg.candidate_bundle["index_version"]

        # 3. Strict security headers (CSP, anti-clickjacking, nosniff, permissions policy)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; "
            "connect-src 'self'; "
            "object-src 'none'; "
            "frame-ancestors 'none';"
        )
        return response

    # Pydantic's ValidationError subclasses ValueError. Request bodies and query strings are
    # validated by FastAPI (422), so one reaching here means the server failed to build its
    # own response: log the detail and keep it out of the reply.
    @app.exception_handler(ValidationError)
    @app.exception_handler(ResponseValidationError)
    async def handle_response_model_error(request: Request, exc: Exception):
        logger.error("Response model validation failed for %s: %s", request.url.path, exc)
        return JSONResponse(status_code=500, content={"detail": SERVER_ERROR_DETAIL})

    @app.exception_handler(ValueError)
    async def handle_value_error(_request: Request, exc: ValueError):
        return JSONResponse(status_code=400, content={"detail": str(exc)[:240]})

    @app.exception_handler(Neo4jError)
    async def handle_neo4j_error(_request: Request, _exc: Neo4jError):
        # Never expose raw database query internals or credentials to the client
        return JSONResponse(
            status_code=503,
            content={"detail": "Database query error or timeout occurred while reading from Neo4j."},
        )

    @app.exception_handler(DriverError)
    async def handle_driver_error(_request: Request, _exc: DriverError):
        return JSONResponse(
            status_code=503,
            content={"detail": "Neo4j database service is currently unreachable."},
        )

    @app.exception_handler(RuntimeError)
    async def handle_runtime_error(_request: Request, exc: RuntimeError):
        return JSONResponse(
            status_code=503,
            content={"detail": "A required backend service is unavailable."},
        )

    @app.get("/api/live", include_in_schema=False)
    def liveness():
        return {"status": "ok"}

    @app.get("/api/ready", include_in_schema=False)
    def readiness(request: Request):
        active = request.app.state.explorer_service
        # Cheap fresh probe catches a stopped DB; full release inventory is checked
        # once per process and separately by the exhaustive deployment verifier.
        active.repo.run_read("RETURN 1 AS ready")
        inventory = active.repo.verify_inventory()
        artifacts = active.store
        ready = inventory["database_verified"] and artifacts.ledger_available and all((
            artifacts.summary_data, artifacts.analysis_data, artifacts.network_views_data,
            artifacts.audit_results_data, artifacts.quality_config_data,
            artifacts.topic_eval_data, artifacts.historical_topic_reuse_data,
        ))
        return JSONResponse(status_code=200 if ready else 503, content={"status": "ok" if ready else "unavailable"})

    app.include_router(api_router)
    app.include_router(navigator_router)
    return app


app = create_app()


def main() -> None:
    cfg = load_settings()
    uvicorn.run(
        "backend.main:app",
        app_dir=str(APP_DIR),
        host=cfg.host,
        port=cfg.port,
        reload=False,
        log_level="info",
    )


if __name__ == "__main__":
    main()
