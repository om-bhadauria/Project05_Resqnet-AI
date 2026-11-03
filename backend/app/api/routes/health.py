from fastapi import APIRouter, Request

from app.api.schemas import HealthData, HealthEnvelope, ResponseMeta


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

