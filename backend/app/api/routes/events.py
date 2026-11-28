from __future__ import annotations

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.api.dependencies import get_session
from app.api.schemas import PaginatedResponseMeta, ResponseMeta
from app.events.repository import get_event, list_events
from app.events.schemas import EventEnvelope, EventListEnvelope


router = APIRouter(prefix="/events", tags=["disaster events"])


@router.get("", response_model=EventListEnvelope)
def list_disaster_events(
    request: Request,
    hazard: str | None = Query(default=None, max_length=64),
    bbox: str | None = Query(default=None, max_length=200),
    provider_id: str | None = Query(default=None, max_length=64),
    country: str | None = Query(default=None, max_length=100),
    severity: str | None = Query(default=None, max_length=64),
    occurred_from: datetime | None = Query(default=None),
    occurred_to: datetime | None = Query(default=None),
    verification_status: str | None = Query(default=None, max_length=40),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=100_000),
    session: Session = Depends(get_session),
) -> EventListEnvelope:
    """List canonical disaster events with bounded pagination.

    Events come only from registered providers. Citizen incidents are not
    exposed here and are never converted into events. An empty page means no
    event has been ingested yet; it is not an error and not a "safe" signal.
    """

    data, total = list_events(
        session,
        hazard=hazard,
        bbox=bbox,
        provider_id=provider_id,
        country=country,
        severity=severity,
        occurred_from=occurred_from,
        occurred_to=occurred_to,
        verification_status=verification_status,
        limit=limit,
        offset=offset,
    )
    return EventListEnvelope(
        data=data,
        meta=PaginatedResponseMeta(
            request_id=request.state.request_id,
            limit=limit,
            offset=offset,
            count=len(data),
            total=total,
        ),
    )


@router.get("/{event_id}", response_model=EventEnvelope)
def get_disaster_event(
    event_id: UUID,
    request: Request,
    session: Session = Depends(get_session),
) -> EventEnvelope:
    return EventEnvelope(
        data=get_event(session, event_id),
        meta=ResponseMeta(request_id=request.state.request_id),
    )
