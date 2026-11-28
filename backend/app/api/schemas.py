from __future__ import annotations

from pydantic import BaseModel


class ResponseMeta(BaseModel):
    request_id: str


class PaginatedResponseMeta(ResponseMeta):
    limit: int
    offset: int
    count: int
    total: int


class ErrorDetail(BaseModel):
    field: str | None = None
    reason: str


class ErrorBody(BaseModel):
    code: str
    message: str
    details: list[ErrorDetail] | None = None


class ErrorEnvelope(BaseModel):
    error: ErrorBody
    meta: ResponseMeta


class HealthData(BaseModel):
    status: str
    service: str
    mode: str
    storage: str


class HealthEnvelope(BaseModel):
    data: HealthData
    meta: ResponseMeta


class ReadinessChecks(BaseModel):
    database: str
    storage: str


class ReadinessData(BaseModel):
    status: str
    service: str
    checks: ReadinessChecks


class ReadinessEnvelope(BaseModel):
    data: ReadinessData
    meta: ResponseMeta


