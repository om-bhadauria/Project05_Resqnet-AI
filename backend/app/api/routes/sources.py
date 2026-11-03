from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.api.dependencies import get_session
from app.api.schemas import PaginatedResponseMeta, ResponseMeta
from app.sources.repository import get_source, list_sources
from app.sources.schemas import SourceEnvelope, SourceListEnvelope


router = APIRouter(prefix="/sources", tags=["data sources"])


@router.get("", response_model=SourceListEnvelope)
def list_data_sources(
    request: Request,
    enabled: bool | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=10_000),
    session: Session = Depends(get_session),
) -> SourceListEnvelope:
    """Registered provider metadata. Credentials are never stored or exposed."""

    data, total = list_sources(
        session,
        enabled=enabled,
        limit=limit,
        offset=offset,
    )
    return SourceListEnvelope(
        data=data,
        meta=PaginatedResponseMeta(
            request_id=request.state.request_id,
            limit=limit,
            offset=offset,
            count=len(data),
            total=total,
        ),
    )


@router.get("/{source_id}", response_model=SourceEnvelope)
def get_data_source(
    source_id: str,
    request: Request,
    session: Session = Depends(get_session),
) -> SourceEnvelope:
    return SourceEnvelope(
        data=get_source(session, source_id),
        meta=ResponseMeta(request_id=request.state.request_id),
    )
