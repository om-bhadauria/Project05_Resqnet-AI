from __future__ import annotations

from fastapi import APIRouter, Depends, Header, Query, Request, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_session, require_roles
from app.api.schemas import PaginatedResponseMeta, ResponseMeta
from app.core.database import commit_or_raise
from app.core.models import UserModel
from app.resources.repository import ResourceRepository
from app.resources.schemas import (
    DispatchDeliveryRequest,
    DispatchTransitionRequest,
    DispatchVerifyDeliveryRequest,
    InventoryAdjustmentRequest,
    InventoryItemEnvelope,
    InventoryItemListEnvelope,
    InventoryObservationRequest,
    InventoryVerifyRequest,
    ResourceAllocationCreate,
    ResourceAllocationEnvelope,
    ResourceAllocationReleaseRequest,
    ResourceCatalogEnvelope,
    ResourceCatalogListEnvelope,
    ResourceCategory,
    ResourceCriticality,
    ResourceCreateRequest,
    ResourceDispatchCreate,
    ResourceDispatchEnvelope,
    ResourceMonitoringEnvelope,
    ResourceRequestCreate,
    ResourceRequestEnvelope,
    ResourceRequestListEnvelope,
    ResourceRequestReviewRequest,
    ResourceRequestTaskLinkRequest,
    ResourceUpdateRequest,
    StockMovementListEnvelope,
    StockVerificationStatus,
    StorageLocationCreateRequest,
    StorageLocationEnvelope,
    StorageLocationListEnvelope,
    StorageLocationStatusRequest,
    StorageLocationType,
    StorageLocationVerifyRequest,
    StorageOperationalStatus,
    VerificationState,
)


router = APIRouter(prefix="/resources", tags=["emergency resources"])

ORG_VIEW_ROLES = ("verifier", "rescue_operator", "coordinator", "administrator")
OPERATOR_ROLES = ("rescue_operator", "coordinator", "administrator")
APPROVER_ROLES = ("coordinator", "administrator")
VERIFIER_ROLES = ("verifier",)


@router.get("", response_model=ResourceCatalogListEnvelope)
def list_resources(
    request: Request,
    category: ResourceCategory | None = None,
    criticality: ResourceCriticality | None = None,
    q: str | None = None,
    is_demo: bool | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*ORG_VIEW_ROLES)),
) -> ResourceCatalogListEnvelope:
    items, total = ResourceRepository(session).list_resources(
        user,
        category=category,
        criticality=criticality,
        q=q,
        is_demo=is_demo,
        limit=limit,
        offset=offset,
    )
    return ResourceCatalogListEnvelope(
        data=items,
        meta=PaginatedResponseMeta(
            request_id=request.state.request_id,
            limit=limit,
            offset=offset,
            count=len(items),
            total=total,
        ),
    )


@router.get("/monitoring", response_model=ResourceMonitoringEnvelope)
def get_resource_monitoring(
    request: Request,
    is_demo: bool | None = None,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*ORG_VIEW_ROLES)),
) -> ResourceMonitoringEnvelope:
    data = ResourceRepository(session).monitoring_summary(user, is_demo=is_demo)
    return ResourceMonitoringEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.get("/audit")
def list_resource_audit(
    request: Request,
    limit: int = Query(default=100, ge=1, le=200),
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*ORG_VIEW_ROLES)),
) -> dict[str, object]:
    data = ResourceRepository(session).list_audit_events(user, limit=limit)
    return {
        "data": data,
        "meta": {"request_id": request.state.request_id, "count": len(data)},
    }


@router.post("", response_model=ResourceCatalogEnvelope, status_code=status.HTTP_201_CREATED)
def create_resource(
    payload: ResourceCreateRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*OPERATOR_ROLES)),
) -> ResourceCatalogEnvelope:
    data = ResourceRepository(session).create_resource(payload, user)
    commit_or_raise(session)
    return ResourceCatalogEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.get("/storage-locations", response_model=StorageLocationListEnvelope)
def list_storage_locations(
    request: Request,
    location_type: StorageLocationType | None = None,
    operational_status: StorageOperationalStatus | None = None,
    verification_status: VerificationState | None = None,
    is_demo: bool | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*ORG_VIEW_ROLES)),
) -> StorageLocationListEnvelope:
    items, total = ResourceRepository(session).list_storage_locations(
        user,
        location_type=location_type,
        operational_status=operational_status,
        verification_status=verification_status,
        is_demo=is_demo,
        limit=limit,
        offset=offset,
    )
    return StorageLocationListEnvelope(
        data=items,
        meta=PaginatedResponseMeta(
            request_id=request.state.request_id,
            limit=limit,
            offset=offset,
            count=len(items),
            total=total,
        ),
    )


@router.post("/storage-locations", response_model=StorageLocationEnvelope, status_code=status.HTTP_201_CREATED)
def create_storage_location(
    payload: StorageLocationCreateRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*OPERATOR_ROLES)),
) -> StorageLocationEnvelope:
    data = ResourceRepository(session).create_storage_location(payload, user)
    commit_or_raise(session)
    return StorageLocationEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.patch("/storage-locations/{location_id}/verification", response_model=StorageLocationEnvelope)
def verify_storage_location(
    location_id: str,
    payload: StorageLocationVerifyRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*VERIFIER_ROLES)),
) -> StorageLocationEnvelope:
    data = ResourceRepository(session).verify_storage_location(location_id, payload, user)
    commit_or_raise(session)
    return StorageLocationEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.patch("/storage-locations/{location_id}/status", response_model=StorageLocationEnvelope)
def update_storage_location_status(
    location_id: str,
    payload: StorageLocationStatusRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*OPERATOR_ROLES)),
) -> StorageLocationEnvelope:
    data = ResourceRepository(session).update_storage_status(location_id, payload, user)
    commit_or_raise(session)
    return StorageLocationEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.get("/inventory", response_model=InventoryItemListEnvelope)
def list_inventory(
    request: Request,
    resource_id: str | None = None,
    storage_location_id: str | None = None,
    category: ResourceCategory | None = None,
    verification_status: StockVerificationStatus | None = None,
    is_demo: bool | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*ORG_VIEW_ROLES)),
) -> InventoryItemListEnvelope:
    items, total = ResourceRepository(session).list_inventory(
        user,
        resource_id=resource_id,
        storage_location_id=storage_location_id,
        category=category,
        verification_status=verification_status,
        is_demo=is_demo,
        limit=limit,
        offset=offset,
    )
    return InventoryItemListEnvelope(
        data=items,
        meta=PaginatedResponseMeta(
            request_id=request.state.request_id,
            limit=limit,
            offset=offset,
            count=len(items),
            total=total,
        ),
    )


@router.post("/inventory/observations", response_model=InventoryItemEnvelope, status_code=status.HTTP_201_CREATED)
def record_inventory_observation(
    payload: InventoryObservationRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*OPERATOR_ROLES)),
) -> InventoryItemEnvelope:
    data = ResourceRepository(session).record_inventory_observation(payload, user)
    commit_or_raise(session)
    return InventoryItemEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.patch("/inventory/{item_id}/verification", response_model=InventoryItemEnvelope)
def verify_inventory_item(
    item_id: str,
    payload: InventoryVerifyRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*VERIFIER_ROLES)),
) -> InventoryItemEnvelope:
    data = ResourceRepository(session).verify_inventory_item(item_id, payload, user)
    commit_or_raise(session)
    return InventoryItemEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.post("/inventory/{item_id}/adjustments", response_model=InventoryItemEnvelope)
def adjust_inventory_item(
    item_id: str,
    payload: InventoryAdjustmentRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*APPROVER_ROLES)),
) -> InventoryItemEnvelope:
    data = ResourceRepository(session).adjust_inventory(item_id, payload, user)
    commit_or_raise(session)
    return InventoryItemEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.get("/movements", response_model=StockMovementListEnvelope)
def list_stock_movements(
    request: Request,
    inventory_item_id: str | None = None,
    resource_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*ORG_VIEW_ROLES)),
) -> StockMovementListEnvelope:
    items, total = ResourceRepository(session).list_movements(
        user,
        inventory_item_id=inventory_item_id,
        resource_id=resource_id,
        limit=limit,
        offset=offset,
    )
    return StockMovementListEnvelope(
        data=items,
        meta=PaginatedResponseMeta(
            request_id=request.state.request_id,
            limit=limit,
            offset=offset,
            count=len(items),
            total=total,
        ),
    )


@router.get("/requests", response_model=ResourceRequestListEnvelope)
def list_resource_requests(
    request: Request,
    status_filter: str | None = Query(default=None, alias="status"),
    rescue_task_id: str | None = None,
    facility_id: str | None = None,
    shelter_id: str | None = None,
    is_demo: bool | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*ORG_VIEW_ROLES)),
) -> ResourceRequestListEnvelope:
    items, total = ResourceRepository(session).list_requests(
        user,
        status=status_filter,
        rescue_task_id=rescue_task_id,
        facility_id=facility_id,
        shelter_id=shelter_id,
        is_demo=is_demo,
        limit=limit,
        offset=offset,
    )
    return ResourceRequestListEnvelope(
        data=items,
        meta=PaginatedResponseMeta(
            request_id=request.state.request_id,
            limit=limit,
            offset=offset,
            count=len(items),
            total=total,
        ),
    )


@router.get("/requests/{request_id}", response_model=ResourceRequestEnvelope)
def get_resource_request(
    request_id: str,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*ORG_VIEW_ROLES)),
) -> ResourceRequestEnvelope:
    data = ResourceRepository(session).get_request(request_id, user)
    return ResourceRequestEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.post("/requests", response_model=ResourceRequestEnvelope, status_code=status.HTTP_201_CREATED)
def create_resource_request(
    payload: ResourceRequestCreate,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*OPERATOR_ROLES)),
) -> ResourceRequestEnvelope:
    data = ResourceRepository(session).create_request(
        payload,
        user,
        header_idempotency_key=idempotency_key,
    )
    commit_or_raise(session)
    return ResourceRequestEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.patch("/requests/{request_id}/task", response_model=ResourceRequestEnvelope)
def link_resource_request_to_task(
    request_id: str,
    payload: ResourceRequestTaskLinkRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*OPERATOR_ROLES)),
) -> ResourceRequestEnvelope:
    data = ResourceRepository(session).link_request_to_task(request_id, payload, user)
    commit_or_raise(session)
    return ResourceRequestEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.post("/requests/{request_id}/review", response_model=ResourceRequestEnvelope)
def review_resource_request(
    request_id: str,
    payload: ResourceRequestReviewRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*APPROVER_ROLES)),
) -> ResourceRequestEnvelope:
    data = ResourceRepository(session).review_request(request_id, payload, user)
    commit_or_raise(session)
    return ResourceRequestEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.post(
    "/requests/{request_id}/allocations",
    response_model=ResourceAllocationEnvelope,
    status_code=status.HTTP_201_CREATED,
)
def allocate_resource_request(
    request_id: str,
    payload: ResourceAllocationCreate,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*APPROVER_ROLES)),
) -> ResourceAllocationEnvelope:
    data = ResourceRepository(session).allocate_stock(
        request_id,
        payload,
        user,
        header_idempotency_key=idempotency_key,
    )
    commit_or_raise(session)
    return ResourceAllocationEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.post("/allocations/{allocation_id}/release", response_model=ResourceAllocationEnvelope)
def release_resource_allocation(
    allocation_id: str,
    payload: ResourceAllocationReleaseRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*APPROVER_ROLES)),
) -> ResourceAllocationEnvelope:
    data = ResourceRepository(session).release_allocation(allocation_id, payload, user)
    commit_or_raise(session)
    return ResourceAllocationEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.post(
    "/allocations/{allocation_id}/dispatch",
    response_model=ResourceDispatchEnvelope,
    status_code=status.HTTP_201_CREATED,
)
def dispatch_resource_allocation(
    allocation_id: str,
    payload: ResourceDispatchCreate,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*OPERATOR_ROLES)),
) -> ResourceDispatchEnvelope:
    data = ResourceRepository(session).dispatch_allocation(allocation_id, payload, user)
    commit_or_raise(session)
    return ResourceDispatchEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.patch("/dispatches/{dispatch_id}/in-transit", response_model=ResourceDispatchEnvelope)
def mark_dispatch_in_transit(
    dispatch_id: str,
    payload: DispatchTransitionRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*OPERATOR_ROLES)),
) -> ResourceDispatchEnvelope:
    data = ResourceRepository(session).mark_dispatch_in_transit(dispatch_id, payload, user)
    commit_or_raise(session)
    return ResourceDispatchEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.patch("/dispatches/{dispatch_id}/deliver", response_model=ResourceDispatchEnvelope)
def confirm_dispatch_delivery(
    dispatch_id: str,
    payload: DispatchDeliveryRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*OPERATOR_ROLES)),
) -> ResourceDispatchEnvelope:
    data = ResourceRepository(session).confirm_delivery(dispatch_id, payload, user)
    commit_or_raise(session)
    return ResourceDispatchEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.patch("/dispatches/{dispatch_id}/verify-delivery", response_model=ResourceDispatchEnvelope)
def verify_dispatch_delivery(
    dispatch_id: str,
    payload: DispatchVerifyDeliveryRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*VERIFIER_ROLES)),
) -> ResourceDispatchEnvelope:
    data = ResourceRepository(session).verify_delivery(dispatch_id, payload, user)
    commit_or_raise(session)
    return ResourceDispatchEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


# Dynamic resource detail/update routes kept at end so static paths like
# /monitoring, /inventory, /storage-locations, /requests never collide.
@router.get("/{resource_id}", response_model=ResourceCatalogEnvelope)
def get_resource(
    resource_id: str,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*ORG_VIEW_ROLES)),
) -> ResourceCatalogEnvelope:
    data = ResourceRepository(session).get_resource(resource_id, user)
    return ResourceCatalogEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.patch("/{resource_id}", response_model=ResourceCatalogEnvelope)
def update_resource(
    resource_id: str,
    payload: ResourceUpdateRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*OPERATOR_ROLES)),
) -> ResourceCatalogEnvelope:
    data = ResourceRepository(session).update_resource(resource_id, payload, user)
    commit_or_raise(session)
    return ResourceCatalogEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))
