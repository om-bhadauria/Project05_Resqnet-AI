from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import text

from app.api.schemas import (
    HealthData,
    HealthEnvelope,
    ReadinessChecks,
    ReadinessData,
    ReadinessEnvelope,
    ResponseMeta,
)


router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthEnvelope)
def health_check(request: Request) -> HealthEnvelope:
    settings = getattr(request.app.state, "settings", None)
    if settings is not None and settings.is_production:
        mode = "production"
        storage = "SQLAlchemy database (PostgreSQL)"
    else:
        mode = "local-persistent-demo"
        storage = "SQLAlchemy database (SQLite offline or configured PostgreSQL)"
    return HealthEnvelope(
        data=HealthData(
            status="ok",
            service="resqnet-ai-api",
            mode=mode,
            storage=storage,
        ),
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.get("/health/live")
def liveness_check(request: Request) -> dict[str, str]:
    """Lightweight process liveness probe for orchestrators and load balancers."""
    return {"status": "ok", "service": "resqnet-ai-api"}


@router.get("/health/ready", response_model=ReadinessEnvelope)
def readiness_check(request: Request) -> ReadinessEnvelope:
    """Readiness probe verifying operational database connectivity and storage status."""
    db = getattr(request.app.state, "database", None)
    db_status = "unknown"
    if db is not None:
        try:
            with db.session() as session:
                session.execute(text("SELECT 1"))
                db_status = "connected"
        except Exception as exc:
            db_status = f"unreachable: {exc}"

    storage_service = getattr(request.app.state, "storage_service", None)
    storage_status = "available" if storage_service is not None else "unconfigured"

    is_ready = db_status == "connected"
    if not is_ready:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "status": "not_ready",
                "checks": {"database": db_status, "storage": storage_status},
            },
        )

    return ReadinessEnvelope(
        data=ReadinessData(
            status="ready",
            service="resqnet-ai-api",
            checks=ReadinessChecks(database=db_status, storage=storage_status),
        ),
        meta=ResponseMeta(request_id=request.state.request_id),
    )


