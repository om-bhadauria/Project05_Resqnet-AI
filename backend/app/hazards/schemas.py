from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from app.api.schemas import ResponseMeta


class HazardDefinitionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    label: str
    description: str
    legacy_incident_categories: list[str]


class HazardTaxonomyResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: str
    hazards: list[HazardDefinitionResponse]
    legacy_incident_category_mapping: dict[str, str]


class HazardTaxonomyEnvelope(BaseModel):
    data: HazardTaxonomyResponse
    meta: ResponseMeta
