from fastapi import APIRouter

from app.api.routes.alerts import router as alerts_router
from app.api.routes.auth import router as auth_router
from app.api.routes.events import router as events_router
from app.api.routes.flood import router as flood_router
from app.api.routes.hazards import router as hazards_router
from app.api.routes.health import router as health_router
from app.api.routes.hospitals import router as hospitals_router
from app.api.routes.incidents import router as incidents_router
from app.api.routes.notifications import router as notifications_router
from app.api.routes.refresh import router as refresh_router
from app.api.routes.rescue_tasks import router as rescue_router
from app.api.routes.resources import router as resources_router
from app.api.routes.risk import router as risk_router
from app.api.routes.routing import router as routing_router
from app.api.routes.satellite import router as satellite_router
from app.api.routes.shelters import router as shelters_router
from app.api.routes.sources import router as sources_router
from app.api.routes.weather import router as weather_router


api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(incidents_router)
api_router.include_router(events_router)
api_router.include_router(hazards_router)
api_router.include_router(hospitals_router)
api_router.include_router(shelters_router)
api_router.include_router(sources_router)
api_router.include_router(refresh_router)
api_router.include_router(rescue_router)
api_router.include_router(resources_router)
api_router.include_router(risk_router)
api_router.include_router(routing_router)
api_router.include_router(flood_router)
api_router.include_router(weather_router)
api_router.include_router(satellite_router)
api_router.include_router(alerts_router)
api_router.include_router(notifications_router)

