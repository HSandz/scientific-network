"""Read-only REST & SSE endpoints for Research Trend Navigator (M3 spec §6.2-§6.5)."""

from __future__ import annotations

import json
import logging
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, field_validator

from ..services.navigator_service import NavigatorService
from scientific_network.rag import conversation

navigator_router = APIRouter(prefix="/api", tags=["navigator"])
logger = logging.getLogger(__name__)


def get_navigator_service(request: Request) -> NavigatorService:
    return request.app.state.navigator_service


class HistoryEntity(BaseModel):
    id: str = Field(..., min_length=3, max_length=120, pattern=r"^[a-z]+:[A-Za-z0-9_:.\-]+$")
    name: str = Field(..., min_length=1, max_length=120)
    type: str = Field(..., max_length=20)
    rank: int | None = Field(None, ge=1, le=1_000_000)
    value: float | None = None
    #: Shown after a short ranking, not part of the answer.
    next: bool = False


class HistoryFilters(BaseModel):
    venue: Annotated[str, Field(max_length=20)] | Annotated[list[Literal["AAAI", "IJCAI"]], Field(max_length=2)] | None = None
    year_min: int | None = Field(None, ge=1900, le=2100)
    year_max: int | None = Field(None, ge=1900, le=2100)


class HistoryCall(BaseModel):
    """A query an earlier answer ran, so that a follow-up can change one part of it."""

    tool: str = Field(..., min_length=1, max_length=40, pattern=r"^[a-z_]+$")
    args: dict[str, Any] = Field(default_factory=dict)

    @field_validator("args")
    @classmethod
    def _bounded(cls, value: dict[str, Any]) -> dict[str, Any]:
        if len(json.dumps(value, ensure_ascii=False)) > 6000:
            raise ValueError("call arguments are too long")
        return value


class HistoryIntent(BaseModel):
    kind: str = Field("", max_length=40)
    by: str | None = Field(None, max_length=40)
    measure: str | None = Field(None, max_length=40)


ScopeId = Annotated[str, Field(min_length=3, max_length=120, pattern=r"^[a-z]+:[A-Za-z0-9_:.-]+$")]
ScopeIds = Annotated[list[ScopeId], Field(max_length=40)]


class HistoryScope(HistoryFilters):
    sector: list[str] | None = Field(None, max_length=8)
    organization_id: ScopeIds | None = None
    method_id: ScopeIds | None = None
    topic_id: ScopeIds | None = None
    task_id: ScopeIds | None = None
    dataset_id: ScopeIds | None = None
    method_all: ScopeIds | None = None
    topic_all: ScopeIds | None = None
    task_all: ScopeIds | None = None
    dataset_all: ScopeIds | None = None


class HistoryTurn(BaseModel):
    """One earlier successful question and what its result was about: never answers or rows."""

    question: str = Field(..., min_length=1, max_length=conversation.HISTORY_QUESTION_CHARS)
    results: list[Annotated[str, Field(max_length=conversation.HISTORY_NAME_CHARS)]] = Field(
        default_factory=list, max_length=conversation.HISTORY_MAX_RESULTS
    )
    entities: list[HistoryEntity] = Field(default_factory=list, max_length=conversation.HISTORY_MAX_RESULTS)
    subjects: list[HistoryEntity] = Field(default_factory=list, max_length=conversation.HISTORY_MAX_SUBJECTS)
    intent: HistoryIntent | None = None
    scope: HistoryScope | None = None
    metric: str | None = Field(None, max_length=60)
    filters: HistoryFilters = Field(default_factory=HistoryFilters)
    calls: list[HistoryCall] = Field(default_factory=list, max_length=conversation.HISTORY_MAX_CALLS)


class AskRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=1500)
    mode: Literal["auto", "local", "global"] = "auto"
    stream: bool = True
    use_cache: bool = False
    resolved_overrides: dict[
        Annotated[str, Field(max_length=200)], Annotated[str, Field(max_length=120)]
    ] | None = Field(None, max_length=8)
    history: list[HistoryTurn] = Field(default_factory=list, max_length=conversation.HISTORY_MAX_TURNS)
    #: Tokens the browser has counted for this conversation. The server keeps no conversation state.
    tokens_used: int = Field(0, ge=0)


@navigator_router.get("/trends")
def get_trends(
    service: Annotated[NavigatorService, Depends(get_navigator_service)],
    kind: Annotated[Literal["Topic", "Method", "Task", "Dataset"], Query()] = "Method",
    venue: Annotated[Literal["all", "AAAI", "IJCAI"], Query()] = "all",
    period: Annotated[Literal["2021-2025", "2021-2023", "2022-2025", "2023-2025"], Query()] = "2021-2025",
    trend_class: Annotated[str | None, Query(max_length=32)] = None,
    q: Annotated[str, Query(max_length=150)] = "",
    limit: Annotated[int, Query(ge=5, le=200)] = 50,
) -> dict[str, Any]:
    return service.get_trends(kind=kind, venue=venue, period=period, trend_class=trend_class, q=q, limit=limit)


@navigator_router.get("/pulse")
def get_pulse(
    service: Annotated[NavigatorService, Depends(get_navigator_service)],
) -> dict[str, Any]:
    return service.get_pulse()


@navigator_router.get("/subjects")
def list_subjects(
    service: Annotated[NavigatorService, Depends(get_navigator_service)],
    kind: Annotated[Literal["Topic", "Method", "Task", "Dataset"] | None, Query()] = None,
    q: Annotated[str, Query(max_length=150)] = "",
    limit: Annotated[int, Query(ge=1, le=200)] = 40,
) -> dict[str, Any]:
    return service.list_subjects(kind=kind, q=q, limit=limit)


@navigator_router.get("/subjects/{subject_id:path}")
def get_subject_detail(
    subject_id: str,
    service: Annotated[NavigatorService, Depends(get_navigator_service)],
) -> dict[str, Any]:
    detail = service.get_subject_detail(subject_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Subject {subject_id!r} not found.")
    return detail


@navigator_router.get("/groups")
def list_groups(
    service: Annotated[NavigatorService, Depends(get_navigator_service)],
    sector: Annotated[str | None, Query(max_length=40)] = None,
    country: Annotated[str | None, Query(max_length=20)] = None,
    notable_only: bool = False,
    q: Annotated[str, Query(max_length=150)] = "",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0, le=5000)] = 0,
) -> dict[str, Any]:
    return service.list_groups(
        sector=sector,
        country=country,
        notable_only=notable_only,
        q=q,
        limit=limit,
        offset=offset,
    )


@navigator_router.get("/groups/{group_id:path}")
def get_group_detail(
    group_id: str,
    service: Annotated[NavigatorService, Depends(get_navigator_service)],
) -> dict[str, Any]:
    detail = service.get_group_detail(group_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Organization {group_id!r} not found.")
    return detail


@navigator_router.get("/communities")
def list_communities(
    service: Annotated[NavigatorService, Depends(get_navigator_service)],
    source: Annotated[Literal["research_L1", "research_L0", "N1", "N2"], Query()] = "research_L1",
    q: Annotated[str, Query(max_length=150)] = "",
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> dict[str, Any]:
    return service.list_communities(source=source, q=q, limit=limit)


@navigator_router.get("/communities/of/{node_id:path}")
def get_node_cluster(
    node_id: str,
    service: Annotated[NavigatorService, Depends(get_navigator_service)],
) -> dict[str, Any]:
    return service.get_node_cluster(node_id)


@navigator_router.get("/communities/{community_id:path}/members")
def get_community_members(
    community_id: str,
    service: Annotated[NavigatorService, Depends(get_navigator_service)],
    limit: Annotated[int, Query(ge=1, le=200)] = 40,
    offset: Annotated[int, Query(ge=0, le=5000)] = 0,
) -> dict[str, Any]:
    result = service.get_community_members(community_id, limit=limit, offset=offset)
    if result is None:
        raise HTTPException(status_code=404, detail=f"Community {community_id!r} not found.")
    return result


@navigator_router.get("/communities/{community_id:path}")
def get_community_detail(
    community_id: str,
    service: Annotated[NavigatorService, Depends(get_navigator_service)],
) -> dict[str, Any]:
    detail = service.get_community_detail(community_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Community {community_id!r} not found.")
    return detail


@navigator_router.get("/network-science")
def get_network_science(
    service: Annotated[NavigatorService, Depends(get_navigator_service)],
) -> dict[str, Any]:
    return service.get_network_science()


@navigator_router.get("/node360/{node_id:path}")
def get_node360(
    node_id: str,
    service: Annotated[NavigatorService, Depends(get_navigator_service)],
) -> dict[str, Any]:
    detail = service.get_node360(node_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Node {node_id!r} not found.")
    return detail


@navigator_router.get("/papers")
def get_papers(
    service: Annotated[NavigatorService, Depends(get_navigator_service)],
    paper_id: Annotated[list[str] | None, Query(alias="id", max_length=120)] = None,
) -> dict[str, Any]:
    ids = paper_id or []
    if len(ids) > 60:
        raise HTTPException(status_code=422, detail="At most 60 paper ids per request.")
    return service.get_papers(ids)


@navigator_router.get("/about-data")
def get_about_data(
    service: Annotated[NavigatorService, Depends(get_navigator_service)],
) -> dict[str, Any]:
    return service.get_about_data()


@navigator_router.get("/explorer-enriched/schema")
def get_explorer_enriched_schema(
    service: Annotated[NavigatorService, Depends(get_navigator_service)],
) -> dict[str, Any]:
    return service.get_explorer_enriched_schema()


@navigator_router.get("/explorer-enriched/search")
def search_explorer_enriched(
    service: Annotated[NavigatorService, Depends(get_navigator_service)],
    q: Annotated[str, Query(max_length=150)] = "",
    label: Annotated[list[str] | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
) -> dict[str, Any]:
    return service.search_explorer_enriched(q=q, labels=label, limit=limit)


@navigator_router.get("/explorer-enriched/neighbors/{node_id:path}")
def get_explorer_enriched_neighbors(
    node_id: str,
    service: Annotated[NavigatorService, Depends(get_navigator_service)],
    relation: Annotated[list[str] | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=120)] = 40,
) -> dict[str, Any]:
    return service.get_explorer_enriched_neighbors(node_id, relations=relation, limit=limit)


@navigator_router.get("/ask/demos")
def list_ask_demos(
    service: Annotated[NavigatorService, Depends(get_navigator_service)],
) -> dict[str, Any]:
    return service.list_ask_demos()


#: What a reader is told when a request fails; the detail goes to the server log only.
ASK_FAILED = "ask_failed: the question could not be answered because of a server problem. Try again."


@navigator_router.post("/ask", response_model=None)
def post_ask(
    req: AskRequest,
    service: Annotated[NavigatorService, Depends(get_navigator_service)],
):
    if not req.stream:
        try:
            res = service.ask(
                question=req.question,
                mode=req.mode,
                use_cache=req.use_cache,
                resolved_overrides=req.resolved_overrides,
                history=[turn.model_dump(exclude_none=True) for turn in req.history],
                tokens_used=req.tokens_used,
            )
        except Exception:
            logger.exception("Ask request failed")
            return JSONResponse(status_code=500, content={"detail": ASK_FAILED})
        return JSONResponse(content=res)

    def _event_stream():
        try:
            for ev in service.stream_ask_events(
                question=req.question,
                mode=req.mode,
                use_cache=req.use_cache,
                resolved_overrides=req.resolved_overrides,
                history=[turn.model_dump(exclude_none=True) for turn in req.history],
                tokens_used=req.tokens_used,
            ):
                etype = ev.get("event", "message")
                payload = json.dumps(ev.get("data", {}), ensure_ascii=False)
                yield f"event: {etype}\ndata: {payload}\n\n"
        except Exception:
            logger.exception("Ask stream failed")
            yield f"event: error\ndata: {json.dumps({'error': ASK_FAILED})}\n\n"

    return StreamingResponse(
        _event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
