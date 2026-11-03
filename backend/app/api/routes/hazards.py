from __future__ import annotations

from fastapi import APIRouter, Request

from app.api.schemas import ResponseMeta
from app.hazards.schemas import HazardTaxonomyEnvelope, HazardTaxonomyResponse
from app.hazards.taxonomy import taxonomy_payload


router = APIRouter(prefix="/hazards", tags=["hazard taxonomy"])


@router.get("", response_model=HazardTaxonomyEnvelope)
def list_hazards(request: Request) -> HazardTaxonomyEnvelope:
    """Supported hazard identifiers and the legacy incident category mapping.

    The taxonomy is code-defined and versioned. Unknown identifiers are
    rejected by write paths rather than being silently accepted.
    """

    return HazardTaxonomyEnvelope(
        data=HazardTaxonomyResponse.model_validate(taxonomy_payload()),
        meta=ResponseMeta(request_id=request.state.request_id),
    )
