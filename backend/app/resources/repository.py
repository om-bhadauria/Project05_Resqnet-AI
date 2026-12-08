from __future__ import annotations

from datetime import datetime, timedelta, timezone
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.models import (
    AuditEventModel,
    MedicalFacilityModel,
    RescueTaskModel,
    RescueTeamModel,
    ResourceAllocationModel,
    ResourceCatalogModel,
    ResourceDispatchModel,
    ResourceInventoryItemModel,
    ResourceRequestItemModel,
    ResourceRequestModel,
    ResourceStockMovementModel,
    ResourceStorageLocationModel,
    ShelterSafeZoneModel,
    UserModel,
    utc_now,
)
from app.resources.exceptions import (
    InventoryItemNotFoundError,
    ResourceAllocationNotFoundError,
    ResourceDispatchNotFoundError,
    ResourceNotFoundError,
    ResourceRequestNotFoundError,
    ResourceValidationError,
    ResourceWorkflowError,
    StorageLocationNotFoundError,
)
from app.resources.schemas import (
    DispatchDeliveryRequest,
    DispatchTransitionRequest,
    DispatchVerifyDeliveryRequest,
    InventoryAdjustmentRequest,
    InventoryItemResponse,
    InventoryObservationRequest,
    InventoryVerifyRequest,
    ResourceAllocationCreate,
    ResourceAllocationReleaseRequest,
    ResourceAllocationResponse,
    ResourceCatalogResponse,
    ResourceCategory,
    ResourceCriticality,
    ResourceCreateRequest,
    ResourceDispatchCreate,
    ResourceDispatchResponse,
    ResourceMonitoringSummary,
    ResourceProvenanceSource,
    ResourceRequestCreate,
    ResourceRequestItemResponse,
    ResourceRequestResponse,
    ResourceRequestReviewRequest,
    ResourceRequestTaskLinkRequest,
    ResourceUpdateRequest,
    StockFreshness,
    StockMovementResponse,
    StockVerificationStatus,
    StorageLocationCreateRequest,
    StorageLocationResponse,
    StorageLocationStatusRequest,
    StorageLocationType,
    StorageLocationVerifyRequest,
    StorageOperationalStatus,
    UnitOfMeasurement,
    VerificationState,
)


STOCK_STALE_HOURS = 12
EXPIRING_SOON_DAYS = 30


def _ensure_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _compute_stock_freshness(
    *,
    verification_status: str,
    observed_at: datetime | None,
    expires_observation_at: datetime | None,
    now: datetime,
) -> tuple[StockFreshness, bool]:
    obs_utc = _ensure_utc(observed_at)
    exp_utc = _ensure_utc(expires_observation_at)
    if obs_utc is None or verification_status == "unavailable":
        return "unknown", True
    age_hours = max(0.0, (now - obs_utc).total_seconds() / 3600.0)
    if (
        verification_status == "stale"
        or age_hours > STOCK_STALE_HOURS
        or (exp_utc is not None and exp_utc <= now)
    ):
        return "stale", True
    return "current", False


class ResourceRepository:
    """Organization-isolated domain repository for emergency resources, warehouses, stock, requests, allocations & dispatches."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def _audit(
        self,
        *,
        organization_id: str,
        actor_user_id: str | None,
        action: str,
        entity_type: str,
        entity_id: str,
        reason: str,
        details: dict[str, object],
    ) -> None:
        self._session.add(
            AuditEventModel(
                organization_id=organization_id,
                actor_user_id=actor_user_id,
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
                reason=reason,
                details={str(k): str(v) for k, v in details.items()},
            )
        )

    def _get_resource_or_404(self, resource_id: str, actor: UserModel) -> ResourceCatalogModel:
        row = self._session.get(ResourceCatalogModel, resource_id)
        if row is None or row.organization_id != actor.organization_id:
            raise ResourceNotFoundError(resource_id)
        return row

    def _get_storage_or_404(self, location_id: str, actor: UserModel) -> ResourceStorageLocationModel:
        row = self._session.get(ResourceStorageLocationModel, location_id)
        if row is None or row.organization_id != actor.organization_id:
            raise StorageLocationNotFoundError(location_id)
        return row

    def _get_inventory_or_404(self, item_id: str, actor: UserModel) -> ResourceInventoryItemModel:
        row = self._session.get(ResourceInventoryItemModel, item_id)
        if row is None or row.organization_id != actor.organization_id:
            raise InventoryItemNotFoundError(item_id)
        return row

    def _get_request_or_404(self, request_id: str, actor: UserModel) -> ResourceRequestModel:
        row = self._session.get(ResourceRequestModel, request_id)
        if row is None or row.organization_id != actor.organization_id:
            raise ResourceRequestNotFoundError(request_id)
        return row

    def _get_allocation_or_404(self, allocation_id: str, actor: UserModel) -> ResourceAllocationModel:
        row = self._session.get(ResourceAllocationModel, allocation_id)
        if row is None or row.organization_id != actor.organization_id:
            raise ResourceAllocationNotFoundError(allocation_id)
        return row

    def _get_dispatch_or_404(self, dispatch_id: str, actor: UserModel) -> ResourceDispatchModel:
        row = self._session.get(ResourceDispatchModel, dispatch_id)
        if row is None or row.organization_id != actor.organization_id:
            raise ResourceDispatchNotFoundError(dispatch_id)
        return row

    # ------------------------------------------------------------------
    # Catalog Resources
    # ------------------------------------------------------------------

    def _resource_to_response(
        self,
        row: ResourceCatalogModel,
        lots: list[ResourceInventoryItemModel],
    ) -> ResourceCatalogResponse:
        known_avail = [item.available_quantity for item in lots if item.available_quantity is not None]
        has_unknown = any(item.available_quantity is None for item in lots)
        total_avail = round(sum(known_avail), 3) if known_avail else None
        location_ids = {item.storage_location_id for item in lots}

        return ResourceCatalogResponse(
            id=row.id,
            organization_id=row.organization_id,
            sku_or_reference=row.sku_or_reference,
            name=row.name,
            category=row.category,  # type: ignore[arg-type]
            description=row.description,
            unit_of_measurement=row.unit_of_measurement,  # type: ignore[arg-type]
            criticality=row.criticality,  # type: ignore[arg-type]
            storage_requirements=row.storage_requirements,
            expiry_applicable=bool(row.expiry_applicable),
            low_stock_threshold=row.low_stock_threshold,
            provenance_source=row.provenance_source,  # type: ignore[arg-type]
            source_name=row.source_name,
            source_reference=row.source_reference,
            is_demo=bool(row.is_demo),
            created_at=_ensure_utc(row.created_at) or utc_now(),
            updated_at=_ensure_utc(row.updated_at) or utc_now(),
            total_available_quantity=total_avail,
            total_reserved_quantity=round(sum(item.reserved_quantity for item in lots), 3),
            total_dispatched_quantity=round(sum(item.dispatched_quantity for item in lots), 3),
            total_delivered_quantity=round(sum(item.delivered_quantity for item in lots), 3),
            total_damaged_quantity=round(sum(item.damaged_quantity for item in lots), 3),
            total_expired_quantity=round(sum(item.expired_quantity for item in lots), 3),
            location_count=len(location_ids),
            has_unknown_stock_locations=has_unknown,
        )

    def list_resources(
        self,
        actor: UserModel,
        *,
        category: ResourceCategory | None = None,
        criticality: ResourceCriticality | None = None,
        q: str | None = None,
        is_demo: bool | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[ResourceCatalogResponse], int]:
        stmt = select(ResourceCatalogModel).where(
            ResourceCatalogModel.organization_id == actor.organization_id
        )
        if category:
            stmt = stmt.where(ResourceCatalogModel.category == category)
        if criticality:
            stmt = stmt.where(ResourceCatalogModel.criticality == criticality)
        if is_demo is not None:
            stmt = stmt.where(ResourceCatalogModel.is_demo.is_(is_demo))

        rows = list(self._session.scalars(stmt.order_by(ResourceCatalogModel.name.asc())).all())
        if q and q.strip():
            needle = q.strip().lower()
            rows = [
                r
                for r in rows
                if needle in f"{r.name} {r.category} {r.sku_or_reference or ''} {r.description or ''}".lower()
            ]
        total = len(rows)
        page = rows[offset : offset + limit]
        res_ids = [r.id for r in page]
        lots_by_res: dict[str, list[ResourceInventoryItemModel]] = {}
        if res_ids:
            lot_rows = self._session.scalars(
                select(ResourceInventoryItemModel).where(
                    ResourceInventoryItemModel.organization_id == actor.organization_id,
                    ResourceInventoryItemModel.resource_id.in_(res_ids),
                )
            ).all()
            for lot in lot_rows:
                lots_by_res.setdefault(lot.resource_id, []).append(lot)

        return [
            self._resource_to_response(row, lots_by_res.get(row.id, []))
            for row in page
        ], total

    def get_resource(self, resource_id: str, actor: UserModel) -> ResourceCatalogResponse:
        row = self._get_resource_or_404(resource_id, actor)
        lots = list(
            self._session.scalars(
                select(ResourceInventoryItemModel).where(
                    ResourceInventoryItemModel.organization_id == actor.organization_id,
                    ResourceInventoryItemModel.resource_id == row.id,
                )
            ).all()
        )
        return self._resource_to_response(row, lots)

    def create_resource(self, payload: ResourceCreateRequest, actor: UserModel) -> ResourceCatalogResponse:
        if payload.sku_or_reference:
            existing = self._session.scalar(
                select(ResourceCatalogModel).where(
                    ResourceCatalogModel.organization_id == actor.organization_id,
                    ResourceCatalogModel.sku_or_reference == payload.sku_or_reference,
                )
            )
            if existing is not None:
                raise ResourceWorkflowError(
                    f"A resource with SKU/reference '{payload.sku_or_reference}' already exists in this organization."
                )

        now = utc_now()
        row = ResourceCatalogModel(
            organization_id=actor.organization_id,
            sku_or_reference=payload.sku_or_reference,
            name=payload.name,
            category=payload.category,
            description=payload.description,
            unit_of_measurement=payload.unit_of_measurement,
            criticality=payload.criticality,
            storage_requirements=payload.storage_requirements,
            expiry_applicable=payload.expiry_applicable,
            low_stock_threshold=payload.low_stock_threshold,
            provenance_source=payload.provenance_source,
            source_name=payload.source_name,
            source_reference=payload.source_reference,
            created_by_user_id=actor.id,
            is_demo=payload.is_demo,
            created_at=now,
            updated_at=now,
        )
        self._session.add(row)
        self._session.flush()
        self._audit(
            organization_id=actor.organization_id,
            actor_user_id=actor.id,
            action="resource.registered",
            entity_type="resource_catalog",
            entity_id=row.id,
            reason=payload.reason,
            details={"name": row.name, "category": row.category, "unit": row.unit_of_measurement},
        )
        return self._resource_to_response(row, [])

    def update_resource(
        self,
        resource_id: str,
        payload: ResourceUpdateRequest,
        actor: UserModel,
    ) -> ResourceCatalogResponse:
        row = self._get_resource_or_404(resource_id, actor)
        updates = payload.model_dump(exclude_unset=True, exclude={"reason"})
        changed: list[str] = []
        for field, value in updates.items():
            if getattr(row, field) != value:
                setattr(row, field, value)
                changed.append(field)
        row.updated_at = utc_now()
        self._audit(
            organization_id=actor.organization_id,
            actor_user_id=actor.id,
            action="resource.updated",
            entity_type="resource_catalog",
            entity_id=row.id,
            reason=payload.reason,
            details={"changed_fields": ",".join(changed) or "none"},
        )
        return self.get_resource(row.id, actor)

    # ------------------------------------------------------------------
    # Storage Locations
    # ------------------------------------------------------------------

    def _storage_to_response(
        self,
        row: ResourceStorageLocationModel,
        lot_count: int = 0,
    ) -> StorageLocationResponse:
        return StorageLocationResponse(
            id=row.id,
            organization_id=row.organization_id,
            external_source_id=row.external_source_id,
            name=row.name,
            location_type=row.location_type,  # type: ignore[arg-type]
            linked_facility_id=row.linked_facility_id,
            linked_shelter_id=row.linked_shelter_id,
            address_line=row.address_line,
            city=row.city,
            region_or_state=row.region_or_state,
            postal_code=row.postal_code,
            country=row.country,
            latitude=row.latitude,
            longitude=row.longitude,
            operational_status=row.operational_status,  # type: ignore[arg-type]
            verification_status=row.verification_status,  # type: ignore[arg-type]
            verified_at=_ensure_utc(row.verified_at),
            verification_notes=row.verification_notes,
            public_contact=row.public_contact,
            internal_contact_note=row.internal_contact_note,
            provenance_source=row.provenance_source,  # type: ignore[arg-type]
            source_name=row.source_name,
            source_reference=row.source_reference,
            is_demo=bool(row.is_demo),
            created_at=_ensure_utc(row.created_at) or utc_now(),
            updated_at=_ensure_utc(row.updated_at) or utc_now(),
            inventory_item_count=lot_count,
        )

    def list_storage_locations(
        self,
        actor: UserModel,
        *,
        location_type: StorageLocationType | None = None,
        operational_status: StorageOperationalStatus | None = None,
        verification_status: VerificationState | None = None,
        is_demo: bool | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[StorageLocationResponse], int]:
        stmt = select(ResourceStorageLocationModel).where(
            ResourceStorageLocationModel.organization_id == actor.organization_id
        )
        if location_type:
            stmt = stmt.where(ResourceStorageLocationModel.location_type == location_type)
        if operational_status:
            stmt = stmt.where(ResourceStorageLocationModel.operational_status == operational_status)
        if verification_status:
            stmt = stmt.where(ResourceStorageLocationModel.verification_status == verification_status)
        if is_demo is not None:
            stmt = stmt.where(ResourceStorageLocationModel.is_demo.is_(is_demo))

        rows = list(self._session.scalars(stmt.order_by(ResourceStorageLocationModel.name.asc())).all())
        total = len(rows)
        page = rows[offset : offset + limit]
        counts: dict[str, int] = {}
        if page:
            loc_ids = [loc.id for loc in page]
            count_rows = self._session.execute(
                select(
                    ResourceInventoryItemModel.storage_location_id,
                    func.count(ResourceInventoryItemModel.id),
                )
                .where(
                    ResourceInventoryItemModel.organization_id == actor.organization_id,
                    ResourceInventoryItemModel.storage_location_id.in_(loc_ids),
                )
                .group_by(ResourceInventoryItemModel.storage_location_id)
            ).all()
            counts = {loc_id: int(cnt) for loc_id, cnt in count_rows}

        return [self._storage_to_response(r, counts.get(r.id, 0)) for r in page], total

    def create_storage_location(
        self,
        payload: StorageLocationCreateRequest,
        actor: UserModel,
    ) -> StorageLocationResponse:
        if payload.external_source_id:
            existing = self._session.scalar(
                select(ResourceStorageLocationModel).where(
                    ResourceStorageLocationModel.organization_id == actor.organization_id,
                    ResourceStorageLocationModel.external_source_id == payload.external_source_id,
                )
            )
            if existing is not None:
                raise ResourceWorkflowError(
                    f"Storage location with external_source_id '{payload.external_source_id}' already exists."
                )

        if payload.linked_facility_id:
            facility = self._session.get(MedicalFacilityModel, payload.linked_facility_id)
            if facility is None or facility.organization_id != actor.organization_id:
                raise StorageLocationNotFoundError(payload.linked_facility_id)
            if facility.verification_status == "rejected":
                raise ResourceWorkflowError("Cannot link storage to a rejected medical facility.")

        if payload.linked_shelter_id:
            shelter = self._session.get(ShelterSafeZoneModel, payload.linked_shelter_id)
            if shelter is None or shelter.organization_id != actor.organization_id:
                raise StorageLocationNotFoundError(payload.linked_shelter_id)
            if shelter.verification_status == "rejected":
                raise ResourceWorkflowError("Cannot link storage to a rejected shelter or safe zone.")

        now = utc_now()
        init_verif = "pending_verification" if payload.submit_for_verification else "unverified"
        row = ResourceStorageLocationModel(
            organization_id=actor.organization_id,
            external_source_id=payload.external_source_id,
            name=payload.name,
            location_type=payload.location_type,
            linked_facility_id=payload.linked_facility_id,
            linked_shelter_id=payload.linked_shelter_id,
            address_line=payload.address_line,
            city=payload.city,
            region_or_state=payload.region_or_state,
            postal_code=payload.postal_code,
            country=payload.country,
            latitude=payload.latitude,
            longitude=payload.longitude,
            operational_status=payload.operational_status,
            verification_status=init_verif,
            public_contact=payload.public_contact,
            internal_contact_note=payload.internal_contact_note,
            provenance_source=payload.provenance_source,
            source_name=payload.source_name,
            source_reference=payload.source_reference,
            created_by_user_id=actor.id,
            is_demo=payload.is_demo,
            created_at=now,
            updated_at=now,
        )
        self._session.add(row)
        self._session.flush()
        self._audit(
            organization_id=actor.organization_id,
            actor_user_id=actor.id,
            action="resource_storage.registered",
            entity_type="resource_storage_location",
            entity_id=row.id,
            reason=payload.reason,
            details={"name": row.name, "location_type": row.location_type, "verification_status": init_verif},
        )
        return self._storage_to_response(row, 0)

    def verify_storage_location(
        self,
        location_id: str,
        payload: StorageLocationVerifyRequest,
        actor: UserModel,
    ) -> StorageLocationResponse:
        row = self._get_storage_or_404(location_id, actor)
        now = utc_now()
        prev = row.verification_status
        row.verification_status = payload.verification_status
        row.verification_notes = payload.verification_notes
        row.verified_by_user_id = actor.id
        row.verified_at = now if payload.verification_status == "verified" else None
        row.updated_at = now
        self._audit(
            organization_id=actor.organization_id,
            actor_user_id=actor.id,
            action="resource_storage.verification_updated",
            entity_type="resource_storage_location",
            entity_id=row.id,
            reason=payload.reason,
            details={"from": prev, "to": row.verification_status},
        )
        return self._storage_to_response(row, 0)

    def update_storage_status(
        self,
        location_id: str,
        payload: StorageLocationStatusRequest,
        actor: UserModel,
    ) -> StorageLocationResponse:
        row = self._get_storage_or_404(location_id, actor)
        if row.verification_status == "rejected":
            raise ResourceWorkflowError("Cannot change operational status of a rejected storage location.")
        prev = row.operational_status
        row.operational_status = payload.operational_status
        row.updated_at = utc_now()
        self._audit(
            organization_id=actor.organization_id,
            actor_user_id=actor.id,
            action="resource_storage.status_updated",
            entity_type="resource_storage_location",
            entity_id=row.id,
            reason=payload.reason,
            details={"from": prev, "to": row.operational_status},
        )
        return self._storage_to_response(row, 0)

    # ------------------------------------------------------------------
    # Inventory Items, Observations, Adjustments & Verification
    # ------------------------------------------------------------------

    def _inventory_to_response(
        self,
        inv: ResourceInventoryItemModel,
        resource: ResourceCatalogModel,
        storage: ResourceStorageLocationModel,
        now: datetime,
    ) -> InventoryItemResponse:
        freshness, is_stale = _compute_stock_freshness(
            verification_status=inv.verification_status,
            observed_at=inv.observed_at,
            expires_observation_at=inv.expires_observation_at,
            now=now,
        )
        exp_utc = _ensure_utc(inv.expiry_date)
        is_expired = bool(
            (exp_utc is not None and exp_utc <= now) or inv.expired_quantity > 0.0
        )
        soon_cutoff = now + timedelta(days=EXPIRING_SOON_DAYS)
        is_expiring_soon = bool(
            exp_utc is not None and now < exp_utc <= soon_cutoff
        )
        is_low_stock = bool(
            inv.available_quantity is not None
            and resource.low_stock_threshold is not None
            and inv.available_quantity <= resource.low_stock_threshold
        )
        notes: list[str] = []
        if inv.available_quantity is None:
            notes.append("Available stock quantity is unknown (never coerced to zero).")
        elif inv.available_quantity == 0:
            notes.append("Available usable stock is explicitly zero (0).")
        if inv.verification_status != "verified":
            notes.append(f"Physical stock status is {inv.verification_status}; not yet verifier-confirmed.")
        if is_stale:
            notes.append(f"Observation is stale (>{STOCK_STALE_HOURS}h old or unrecorded).")
        if is_expired:
            notes.append("Contains expired units or passed batch expiry date; expired stock is unusable.")
        if inv.damaged_quantity > 0:
            notes.append(f"{inv.damaged_quantity} damaged unit(s) excluded from usable available stock.")

        return InventoryItemResponse(
            id=inv.id,
            organization_id=inv.organization_id,
            resource_id=resource.id,
            resource_name=resource.name,
            resource_category=resource.category,  # type: ignore[arg-type]
            unit_of_measurement=resource.unit_of_measurement,  # type: ignore[arg-type]
            expiry_applicable=bool(resource.expiry_applicable),
            low_stock_threshold=resource.low_stock_threshold,
            storage_location_id=storage.id,
            storage_location_name=storage.name,
            storage_location_type=storage.location_type,  # type: ignore[arg-type]
            batch_lot_number=inv.batch_lot_number,
            expiry_date=exp_utc,
            is_expired=is_expired,
            is_expiring_soon=is_expiring_soon,
            is_low_stock=is_low_stock,
            total_recorded_quantity=inv.total_recorded_quantity,
            available_quantity=inv.available_quantity,
            reserved_quantity=inv.reserved_quantity,
            dispatched_quantity=inv.dispatched_quantity,
            delivered_quantity=inv.delivered_quantity,
            damaged_quantity=inv.damaged_quantity,
            expired_quantity=inv.expired_quantity,
            verification_status=inv.verification_status,  # type: ignore[arg-type]
            freshness=freshness,
            is_stale=is_stale,
            observed_at=_ensure_utc(inv.observed_at),
            expires_observation_at=_ensure_utc(inv.expires_observation_at),
            provenance_source=inv.provenance_source,  # type: ignore[arg-type]
            source_name=inv.source_name,
            verified_at=_ensure_utc(inv.verified_at),
            verification_notes=inv.verification_notes,
            version=inv.version,
            is_demo=bool(inv.is_demo),
            created_at=_ensure_utc(inv.created_at) or now,
            updated_at=_ensure_utc(inv.updated_at) or now,
            stock_disclosure=" ".join(notes) if notes else "Stock quantity verified and current.",
        )

    def _hydrate_inventory_items(
        self,
        items: list[ResourceInventoryItemModel],
        actor: UserModel,
    ) -> list[InventoryItemResponse]:
        if not items:
            return []
        res_ids = sorted({i.resource_id for i in items})
        loc_ids = sorted({i.storage_location_id for i in items})
        res_map = {
            r.id: r
            for r in self._session.scalars(
                select(ResourceCatalogModel).where(
                    ResourceCatalogModel.organization_id == actor.organization_id,
                    ResourceCatalogModel.id.in_(res_ids),
                )
            ).all()
        }
        loc_map = {
            s.id: s
            for s in self._session.scalars(
                select(ResourceStorageLocationModel).where(
                    ResourceStorageLocationModel.organization_id == actor.organization_id,
                    ResourceStorageLocationModel.id.in_(loc_ids),
                )
            ).all()
        }
        now = utc_now()
        return [
            self._inventory_to_response(item, res_map[item.resource_id], loc_map[item.storage_location_id], now)
            for item in items
            if item.resource_id in res_map and item.storage_location_id in loc_map
        ]

    def list_inventory(
        self,
        actor: UserModel,
        *,
        resource_id: str | None = None,
        storage_location_id: str | None = None,
        category: ResourceCategory | None = None,
        verification_status: StockVerificationStatus | None = None,
        is_demo: bool | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[InventoryItemResponse], int]:
        stmt = select(ResourceInventoryItemModel).where(
            ResourceInventoryItemModel.organization_id == actor.organization_id
        )
        if resource_id:
            stmt = stmt.where(ResourceInventoryItemModel.resource_id == resource_id)
        if storage_location_id:
            stmt = stmt.where(ResourceInventoryItemModel.storage_location_id == storage_location_id)
        if verification_status:
            stmt = stmt.where(ResourceInventoryItemModel.verification_status == verification_status)
        if is_demo is not None:
            stmt = stmt.where(ResourceInventoryItemModel.is_demo.is_(is_demo))

        rows = list(self._session.scalars(stmt.order_by(ResourceInventoryItemModel.updated_at.desc())).all())
        hydrated = self._hydrate_inventory_items(rows, actor)
        if category:
            hydrated = [item for item in hydrated if item.resource_category == category]
        total = len(hydrated)
        return hydrated[offset : offset + limit], total

    def record_inventory_observation(
        self,
        payload: InventoryObservationRequest,
        actor: UserModel,
    ) -> InventoryItemResponse:
        resource = self._get_resource_or_404(payload.resource_id, actor)
        storage = self._get_storage_or_404(payload.storage_location_id, actor)
        if storage.verification_status == "rejected":
            raise ResourceWorkflowError("Cannot record inventory at a rejected storage location.")
        if payload.expiry_date is not None and not resource.expiry_applicable:
            raise ResourceValidationError(
                "Expiry dates cannot be assigned to resources where expiry_applicable is false."
            )

        now = utc_now()
        obs_at = _ensure_utc(payload.observed_at) or now
        exp_obs = _ensure_utc(payload.expires_observation_at)
        if exp_obs is not None and exp_obs <= obs_at:
            raise ResourceValidationError("expires_observation_at must be strictly after observed_at.")

        batch_key = (payload.batch_lot_number or "").strip()
        existing = self._session.scalar(
            select(ResourceInventoryItemModel).where(
                ResourceInventoryItemModel.organization_id == actor.organization_id,
                ResourceInventoryItemModel.resource_id == resource.id,
                ResourceInventoryItemModel.storage_location_id == storage.id,
                ResourceInventoryItemModel.batch_lot_key == batch_key,
            )
        )
        if existing is None:
            inv = ResourceInventoryItemModel(
                organization_id=actor.organization_id,
                resource_id=resource.id,
                storage_location_id=storage.id,
                batch_lot_number=batch_key or None,
                batch_lot_key=batch_key,
                expiry_date=_ensure_utc(payload.expiry_date),
                total_recorded_quantity=payload.total_recorded_quantity,
                available_quantity=payload.available_quantity,
                reserved_quantity=0.0,
                dispatched_quantity=0.0,
                delivered_quantity=0.0,
                damaged_quantity=payload.damaged_quantity,
                expired_quantity=payload.expired_quantity,
                verification_status="unverified",
                observed_at=obs_at if payload.total_recorded_quantity is not None or payload.available_quantity is not None or payload.observed_at is not None else None,
                expires_observation_at=exp_obs,
                provenance_source=payload.provenance_source,
                source_name=payload.source_name,
                version=1,
                is_demo=bool(resource.is_demo or storage.is_demo),
                created_at=now,
                updated_at=now,
            )
            self._session.add(inv)
            self._session.flush()
        else:
            if existing.reserved_quantity > 0 and payload.available_quantity is not None:
                if payload.total_recorded_quantity is not None and (
                    payload.available_quantity + existing.reserved_quantity > payload.total_recorded_quantity
                ):
                    raise ResourceWorkflowError(
                        "Recorded usable quantity conflicts with existing reserved stock on this lot."
                    )
            inv = existing
            if payload.expiry_date is not None:
                inv.expiry_date = _ensure_utc(payload.expiry_date)
            inv.total_recorded_quantity = payload.total_recorded_quantity
            inv.available_quantity = payload.available_quantity
            inv.damaged_quantity = payload.damaged_quantity
            inv.expired_quantity = payload.expired_quantity
            inv.verification_status = "unverified"
            inv.verified_by_user_id = None
            inv.verified_at = None
            inv.observed_at = obs_at
            inv.expires_observation_at = exp_obs
            inv.provenance_source = payload.provenance_source
            inv.source_name = payload.source_name
            inv.version = int(inv.version) + 1
            inv.updated_at = now

        self._session.add(
            ResourceStockMovementModel(
                organization_id=actor.organization_id,
                inventory_item_id=inv.id,
                resource_id=resource.id,
                storage_location_id=storage.id,
                movement_type="observation",
                quantity_delta=inv.available_quantity,
                quantity_after_total=inv.total_recorded_quantity,
                quantity_after_available=inv.available_quantity,
                quantity_after_reserved=inv.reserved_quantity,
                quantity_after_dispatched=inv.dispatched_quantity,
                quantity_after_delivered=inv.delivered_quantity,
                quantity_after_damaged=inv.damaged_quantity,
                quantity_after_expired=inv.expired_quantity,
                actor_user_id=actor.id,
                reason=payload.reason,
                provenance_source=payload.provenance_source,
                observed_at=obs_at,
                is_demo=inv.is_demo,
                created_at=now,
            )
        )
        self._audit(
            organization_id=actor.organization_id,
            actor_user_id=actor.id,
            action="resource_inventory.observed",
            entity_type="resource_inventory",
            entity_id=inv.id,
            reason=payload.reason,
            details={
                "available_quantity": "unknown" if inv.available_quantity is None else inv.available_quantity,
                "total_recorded_quantity": "unknown" if inv.total_recorded_quantity is None else inv.total_recorded_quantity,
            },
        )
        return self._inventory_to_response(inv, resource, storage, now)

    def verify_inventory_item(
        self,
        item_id: str,
        payload: InventoryVerifyRequest,
        actor: UserModel,
    ) -> InventoryItemResponse:
        inv = self._get_inventory_or_404(item_id, actor)
        resource = self._get_resource_or_404(inv.resource_id, actor)
        storage = self._get_storage_or_404(inv.storage_location_id, actor)
        now = utc_now()
        prev = inv.verification_status
        inv.verification_status = payload.verification_status
        inv.verification_notes = payload.verification_notes
        inv.verified_by_user_id = actor.id
        inv.verified_at = now if payload.verification_status == "verified" else None
        inv.version = int(inv.version) + 1
        inv.updated_at = now
        self._audit(
            organization_id=actor.organization_id,
            actor_user_id=actor.id,
            action="resource_inventory.verification_updated",
            entity_type="resource_inventory",
            entity_id=inv.id,
            reason=payload.reason,
            details={"from": prev, "to": inv.verification_status},
        )
        return self._inventory_to_response(inv, resource, storage, now)

    def adjust_inventory(
        self,
        item_id: str,
        payload: InventoryAdjustmentRequest,
        actor: UserModel,
    ) -> InventoryItemResponse:
        inv = self._get_inventory_or_404(item_id, actor)
        resource = self._get_resource_or_404(inv.resource_id, actor)
        storage = self._get_storage_or_404(inv.storage_location_id, actor)
        if payload.expected_version is not None and inv.version != payload.expected_version:
            raise ResourceWorkflowError("Inventory version conflict: refresh before adjusting stock.")
        if inv.available_quantity is None:
            raise ResourceWorkflowError(
                "Cannot adjust stock when current available quantity is unknown; record a count observation first."
            )

        now = utc_now()
        current_version = int(inv.version)
        qty = float(payload.quantity)

        if payload.adjustment_type == "add_usable":
            new_avail = inv.available_quantity + qty
            new_total = (inv.total_recorded_quantity + qty) if inv.total_recorded_quantity is not None else None
            movement_type = "adjustment_add"
            delta = qty
            new_damaged = inv.damaged_quantity
            new_expired = inv.expired_quantity
        elif payload.adjustment_type == "remove_usable":
            if inv.available_quantity < qty:
                raise ResourceWorkflowError("Cannot remove more usable stock than available_quantity.")
            new_avail = inv.available_quantity - qty
            new_total = max(0.0, inv.total_recorded_quantity - qty) if inv.total_recorded_quantity is not None else None
            movement_type = "adjustment_remove"
            delta = -qty
            new_damaged = inv.damaged_quantity
            new_expired = inv.expired_quantity
        elif payload.adjustment_type == "mark_damaged":
            if inv.available_quantity < qty:
                raise ResourceWorkflowError("Damaged quantity exceeds available usable stock.")
            new_avail = inv.available_quantity - qty
            new_total = inv.total_recorded_quantity
            movement_type = "damaged_marked"
            delta = -qty
            new_damaged = inv.damaged_quantity + qty
            new_expired = inv.expired_quantity
        else:
            if not resource.expiry_applicable:
                raise ResourceValidationError(
                    "Cannot mark stock expired for a resource where expiry_applicable is false."
                )
            if inv.available_quantity < qty:
                raise ResourceWorkflowError("Expired quantity exceeds available usable stock.")
            new_avail = inv.available_quantity - qty
            new_total = inv.total_recorded_quantity
            movement_type = "expired_marked"
            delta = -qty
            new_damaged = inv.damaged_quantity
            new_expired = inv.expired_quantity + qty

        stmt = (
            update(ResourceInventoryItemModel)
            .where(
                ResourceInventoryItemModel.id == inv.id,
                ResourceInventoryItemModel.organization_id == actor.organization_id,
                ResourceInventoryItemModel.version == current_version,
            )
            .values(
                total_recorded_quantity=new_total,
                available_quantity=new_avail,
                damaged_quantity=new_damaged,
                expired_quantity=new_expired,
                version=current_version + 1,
                updated_at=now,
            )
        )
        if self._session.execute(stmt).rowcount != 1:
            raise ResourceWorkflowError("Concurrent stock update detected; refresh and retry.")

        self._session.refresh(inv)
        self._session.add(
            ResourceStockMovementModel(
                organization_id=actor.organization_id,
                inventory_item_id=inv.id,
                resource_id=resource.id,
                storage_location_id=storage.id,
                movement_type=movement_type,
                quantity_delta=delta,
                quantity_after_total=inv.total_recorded_quantity,
                quantity_after_available=inv.available_quantity,
                quantity_after_reserved=inv.reserved_quantity,
                quantity_after_dispatched=inv.dispatched_quantity,
                quantity_after_delivered=inv.delivered_quantity,
                quantity_after_damaged=inv.damaged_quantity,
                quantity_after_expired=inv.expired_quantity,
                actor_user_id=actor.id,
                reason=payload.reason,
                provenance_source=inv.provenance_source,
                observed_at=now,
                is_demo=inv.is_demo,
                created_at=now,
            )
        )
        self._audit(
            organization_id=actor.organization_id,
            actor_user_id=actor.id,
            action=f"resource_inventory.{movement_type}",
            entity_type="resource_inventory",
            entity_id=inv.id,
            reason=payload.reason,
            details={"quantity": qty, "available_after": new_avail},
        )
        return self._inventory_to_response(inv, resource, storage, now)

    def list_movements(
        self,
        actor: UserModel,
        *,
        inventory_item_id: str | None = None,
        resource_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[StockMovementResponse], int]:
        stmt = select(ResourceStockMovementModel).where(
            ResourceStockMovementModel.organization_id == actor.organization_id
        )
        if inventory_item_id:
            self._get_inventory_or_404(inventory_item_id, actor)
            stmt = stmt.where(ResourceStockMovementModel.inventory_item_id == inventory_item_id)
        if resource_id:
            self._get_resource_or_404(resource_id, actor)
            stmt = stmt.where(ResourceStockMovementModel.resource_id == resource_id)

        rows = list(
            self._session.scalars(
                stmt.order_by(
                    ResourceStockMovementModel.created_at.desc(),
                    ResourceStockMovementModel.id.desc(),
                )
            ).all()
        )
        total = len(rows)
        page = rows[offset : offset + limit]
        return [
            StockMovementResponse(
                id=r.id,
                organization_id=r.organization_id,
                inventory_item_id=r.inventory_item_id,
                resource_id=r.resource_id,
                storage_location_id=r.storage_location_id,
                movement_type=r.movement_type,  # type: ignore[arg-type]
                quantity_delta=r.quantity_delta,
                quantity_after_total=r.quantity_after_total,
                quantity_after_available=r.quantity_after_available,
                quantity_after_reserved=r.quantity_after_reserved,
                quantity_after_dispatched=r.quantity_after_dispatched,
                quantity_after_delivered=r.quantity_after_delivered,
                quantity_after_damaged=r.quantity_after_damaged,
                quantity_after_expired=r.quantity_after_expired,
                reference_entity_type=r.reference_entity_type,
                reference_entity_id=r.reference_entity_id,
                actor_user_id=r.actor_user_id,
                reason=r.reason,
                provenance_source=r.provenance_source,  # type: ignore[arg-type]
                observed_at=_ensure_utc(r.observed_at) or utc_now(),
                is_demo=bool(r.is_demo),
                created_at=_ensure_utc(r.created_at) or utc_now(),
            )
            for r in page
        ], total

    # ------------------------------------------------------------------
    # Resource Requests, Approval, Allocation, Dispatch & Delivery Verification
    # ------------------------------------------------------------------

    def _hydrate_request(self, req: ResourceRequestModel) -> ResourceRequestResponse:
        items = list(
            self._session.scalars(
                select(ResourceRequestItemModel).where(ResourceRequestItemModel.request_id == req.id)
            ).all()
        )
        allocs = list(
            self._session.scalars(
                select(ResourceAllocationModel)
                .where(ResourceAllocationModel.request_id == req.id)
                .order_by(ResourceAllocationModel.created_at.desc())
            ).all()
        )
        disps = list(
            self._session.scalars(
                select(ResourceDispatchModel)
                .where(ResourceDispatchModel.request_id == req.id)
                .order_by(ResourceDispatchModel.created_at.desc())
            ).all()
        )

        res_ids = sorted({i.resource_id for i in items})
        res_map = (
            {
                r.id: r
                for r in self._session.scalars(
                    select(ResourceCatalogModel).where(ResourceCatalogModel.id.in_(res_ids))
                ).all()
            }
            if res_ids
            else {}
        )
        inv_ids = sorted({a.inventory_item_id for a in allocs})
        inv_map = (
            {
                inv.id: inv
                for inv in self._session.scalars(
                    select(ResourceInventoryItemModel).where(ResourceInventoryItemModel.id.in_(inv_ids))
                ).all()
            }
            if inv_ids
            else {}
        )
        loc_ids = sorted({inv.storage_location_id for inv in inv_map.values()})
        loc_map = (
            {
                s.id: s
                for s in self._session.scalars(
                    select(ResourceStorageLocationModel).where(ResourceStorageLocationModel.id.in_(loc_ids))
                ).all()
            }
            if loc_ids
            else {}
        )

        item_responses = [
            ResourceRequestItemResponse(
                id=it.id,
                resource_id=it.resource_id,
                resource_name=res_map[it.resource_id].name if it.resource_id in res_map else it.resource_id,
                unit_of_measurement=(
                    res_map[it.resource_id].unit_of_measurement if it.resource_id in res_map else "units"
                ),  # type: ignore[arg-type]
                requested_quantity=it.requested_quantity,
                approved_quantity=it.approved_quantity,
                allocated_quantity=it.allocated_quantity,
                dispatched_quantity=it.dispatched_quantity,
                delivered_quantity=it.delivered_quantity,
                verified_delivered_quantity=it.verified_delivered_quantity,
                shortage_quantity=it.shortage_quantity,
                notes=it.notes,
            )
            for it in items
        ]

        alloc_responses: list[ResourceAllocationResponse] = []
        for a in allocs:
            inv = inv_map.get(a.inventory_item_id)
            res = res_map.get(inv.resource_id) if inv else None
            loc = loc_map.get(inv.storage_location_id) if inv else None
            alloc_responses.append(
                ResourceAllocationResponse(
                    id=a.id,
                    organization_id=a.organization_id,
                    request_id=a.request_id,
                    request_item_id=a.request_item_id,
                    inventory_item_id=a.inventory_item_id,
                    resource_id=inv.resource_id if inv else "",
                    resource_name=res.name if res else "",
                    storage_location_id=inv.storage_location_id if inv else "",
                    storage_location_name=loc.name if loc else "",
                    allocated_quantity=a.allocated_quantity,
                    dispatched_quantity=a.dispatched_quantity,
                    status=a.status,  # type: ignore[arg-type]
                    allocated_by_user_id=a.allocated_by_user_id,
                    reason=a.reason,
                    is_demo=bool(a.is_demo),
                    created_at=_ensure_utc(a.created_at) or utc_now(),
                    updated_at=_ensure_utc(a.updated_at) or utc_now(),
                )
            )

        disp_responses = [
            ResourceDispatchResponse(
                id=d.id,
                organization_id=d.organization_id,
                allocation_id=d.allocation_id,
                request_id=d.request_id,
                inventory_item_id=d.inventory_item_id,
                destination_kind=d.destination_kind,  # type: ignore[arg-type]
                destination_storage_id=d.destination_storage_id,
                destination_facility_id=d.destination_facility_id,
                destination_shelter_id=d.destination_shelter_id,
                destination_task_id=d.destination_task_id,
                destination_label=d.destination_label,
                dispatched_quantity=d.dispatched_quantity,
                delivered_quantity=d.delivered_quantity,
                damaged_in_transit_quantity=d.damaged_in_transit_quantity,
                shortage_quantity=d.shortage_quantity,
                status=d.status,  # type: ignore[arg-type]
                transport_reference=d.transport_reference,
                dispatched_by_user_id=d.dispatched_by_user_id,
                dispatched_at=_ensure_utc(d.dispatched_at) or utc_now(),
                in_transit_at=_ensure_utc(d.in_transit_at),
                delivered_by_user_id=d.delivered_by_user_id,
                delivered_at=_ensure_utc(d.delivered_at),
                delivery_notes=d.delivery_notes,
                delivery_verified_by_user_id=d.delivery_verified_by_user_id,
                delivery_verified_at=_ensure_utc(d.delivery_verified_at),
                delivery_verification_notes=d.delivery_verification_notes,
                is_demo=bool(d.is_demo),
                created_at=_ensure_utc(d.created_at) or utc_now(),
                updated_at=_ensure_utc(d.updated_at) or utc_now(),
            )
            for d in disps
        ]

        return ResourceRequestResponse(
            id=req.id,
            organization_id=req.organization_id,
            origin_type=req.origin_type,  # type: ignore[arg-type]
            rescue_task_id=req.rescue_task_id,
            facility_id=req.facility_id,
            shelter_id=req.shelter_id,
            rescue_team_id=req.rescue_team_id,
            priority=req.priority,  # type: ignore[arg-type]
            justification=req.justification,
            required_by_at=_ensure_utc(req.required_by_at),
            status=req.status,  # type: ignore[arg-type]
            requested_by_user_id=req.requested_by_user_id,
            reviewed_by_user_id=req.reviewed_by_user_id,
            reviewed_at=_ensure_utc(req.reviewed_at),
            review_reason=req.review_reason,
            version=req.version,
            is_demo=bool(req.is_demo),
            created_at=_ensure_utc(req.created_at) or utc_now(),
            updated_at=_ensure_utc(req.updated_at) or utc_now(),
            items=item_responses,
            allocations=alloc_responses,
            dispatches=disp_responses,
        )

    def list_requests(
        self,
        actor: UserModel,
        *,
        status: str | None = None,
        rescue_task_id: str | None = None,
        facility_id: str | None = None,
        shelter_id: str | None = None,
        is_demo: bool | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[ResourceRequestResponse], int]:
        stmt = select(ResourceRequestModel).where(
            ResourceRequestModel.organization_id == actor.organization_id
        )
        if status:
            stmt = stmt.where(ResourceRequestModel.status == status)
        if rescue_task_id:
            stmt = stmt.where(ResourceRequestModel.rescue_task_id == rescue_task_id)
        if facility_id:
            stmt = stmt.where(ResourceRequestModel.facility_id == facility_id)
        if shelter_id:
            stmt = stmt.where(ResourceRequestModel.shelter_id == shelter_id)
        if is_demo is not None:
            stmt = stmt.where(ResourceRequestModel.is_demo.is_(is_demo))

        rows = list(self._session.scalars(stmt.order_by(ResourceRequestModel.created_at.desc())).all())
        total = len(rows)
        page = rows[offset : offset + limit]
        return [self._hydrate_request(r) for r in page], total

    def get_request(self, request_id: str, actor: UserModel) -> ResourceRequestResponse:
        return self._hydrate_request(self._get_request_or_404(request_id, actor))

    def create_request(
        self,
        payload: ResourceRequestCreate,
        actor: UserModel,
        *,
        header_idempotency_key: str | None = None,
    ) -> ResourceRequestResponse:
        effective_key = header_idempotency_key or payload.idempotency_key
        if effective_key:
            existing = self._session.scalar(
                select(ResourceRequestModel).where(
                    ResourceRequestModel.organization_id == actor.organization_id,
                    ResourceRequestModel.idempotency_key == effective_key,
                )
            )
            if existing is not None:
                return self._hydrate_request(existing)

        if payload.rescue_task_id:
            task = self._session.get(RescueTaskModel, payload.rescue_task_id)
            if task is None or task.organization_id != actor.organization_id:
                raise ResourceRequestNotFoundError(payload.rescue_task_id)
        if payload.facility_id:
            fac = self._session.get(MedicalFacilityModel, payload.facility_id)
            if fac is None or fac.organization_id != actor.organization_id:
                raise ResourceRequestNotFoundError(payload.facility_id)
            if fac.verification_status == "rejected":
                raise ResourceWorkflowError("Cannot create resource request for a rejected facility.")
        if payload.shelter_id:
            sh = self._session.get(ShelterSafeZoneModel, payload.shelter_id)
            if sh is None or sh.organization_id != actor.organization_id:
                raise ResourceRequestNotFoundError(payload.shelter_id)
            if sh.verification_status == "rejected":
                raise ResourceWorkflowError("Cannot create resource request for a rejected shelter or safe zone.")
        if payload.rescue_team_id:
            team = self._session.get(RescueTeamModel, payload.rescue_team_id)
            if team is None or team.organization_id != actor.organization_id:
                raise ResourceRequestNotFoundError(payload.rescue_team_id)

        for item in payload.items:
            self._get_resource_or_404(item.resource_id, actor)

        now = utc_now()
        init_status = "submitted" if payload.submit_immediately else "draft"
        req = ResourceRequestModel(
            organization_id=actor.organization_id,
            idempotency_key=effective_key,
            origin_type=payload.origin_type,
            rescue_task_id=payload.rescue_task_id,
            facility_id=payload.facility_id,
            shelter_id=payload.shelter_id,
            rescue_team_id=payload.rescue_team_id,
            priority=payload.priority,
            justification=payload.justification,
            required_by_at=_ensure_utc(payload.required_by_at),
            status=init_status,
            requested_by_user_id=actor.id,
            version=1,
            is_demo=payload.is_demo,
            created_at=now,
            updated_at=now,
        )
        self._session.add(req)
        try:
            self._session.flush()
        except IntegrityError as exc:
            self._session.rollback()
            if effective_key:
                dup = self._session.scalar(
                    select(ResourceRequestModel).where(
                        ResourceRequestModel.organization_id == actor.organization_id,
                        ResourceRequestModel.idempotency_key == effective_key,
                    )
                )
                if dup is not None:
                    return self._hydrate_request(dup)
            raise ResourceWorkflowError("Could not create request due to duplicate or concurrent write.") from exc

        for item in payload.items:
            self._session.add(
                ResourceRequestItemModel(
                    request_id=req.id,
                    organization_id=actor.organization_id,
                    resource_id=item.resource_id,
                    requested_quantity=item.requested_quantity,
                    notes=item.notes,
                )
            )
        self._session.flush()
        self._audit(
            organization_id=actor.organization_id,
            actor_user_id=actor.id,
            action="resource_request.created",
            entity_type="resource_request",
            entity_id=req.id,
            reason=payload.justification[:500],
            details={"status": init_status, "origin_type": req.origin_type, "items_count": len(payload.items)},
        )
        return self._hydrate_request(req)

    def link_request_to_task(
        self,
        request_id: str,
        payload: ResourceRequestTaskLinkRequest,
        actor: UserModel,
    ) -> ResourceRequestResponse:
        req = self._get_request_or_404(request_id, actor)
        if payload.expected_version is not None and req.version != payload.expected_version:
            raise ResourceWorkflowError("Request version conflict: refresh before updating task link.")
        if payload.rescue_task_id:
            task = self._session.get(RescueTaskModel, payload.rescue_task_id)
            if task is None or task.organization_id != actor.organization_id:
                raise ResourceRequestNotFoundError(payload.rescue_task_id)
        prev = req.rescue_task_id or "none"
        req.rescue_task_id = payload.rescue_task_id
        req.version = int(req.version) + 1
        req.updated_at = utc_now()
        self._audit(
            organization_id=actor.organization_id,
            actor_user_id=actor.id,
            action="resource_request.task_linked",
            entity_type="resource_request",
            entity_id=req.id,
            reason=payload.reason,
            details={"from_task": prev, "to_task": payload.rescue_task_id or "none"},
        )
        return self._hydrate_request(req)

    def review_request(
        self,
        request_id: str,
        payload: ResourceRequestReviewRequest,
        actor: UserModel,
    ) -> ResourceRequestResponse:
        req = self._get_request_or_404(request_id, actor)
        if payload.expected_version is not None and req.version != payload.expected_version:
            raise ResourceWorkflowError("Request version conflict: refresh before reviewing.")

        allowed_from = {
            "under_review": {"submitted"},
            "approved": {"submitted", "under_review"},
            "partially_approved": {"submitted", "under_review"},
            "rejected": {"draft", "submitted", "under_review"},
            "cancelled": {"draft", "submitted", "under_review", "approved", "partially_approved"},
            "closed": {"approved", "partially_approved", "fulfilled"},
        }
        if req.status not in allowed_from.get(payload.decision, set()):
            raise ResourceWorkflowError(
                f"Cannot transition resource request from '{req.status}' to '{payload.decision}'."
            )

        items = list(
            self._session.scalars(
                select(ResourceRequestItemModel).where(ResourceRequestItemModel.request_id == req.id)
            ).all()
        )
        item_map = {it.id: it for it in items}
        decisions_map = {d.request_item_id: d.approved_quantity for d in payload.item_decisions}
        unknown_decision_ids = sorted(set(decisions_map) - set(item_map))
        if unknown_decision_ids:
            raise ResourceValidationError(
                f"item_decisions referenced unknown request_item_id(s): {', '.join(unknown_decision_ids)}."
            )

        if payload.decision == "approved":
            for it in items:
                qty = decisions_map.get(it.id, it.requested_quantity)
                if qty > it.requested_quantity:
                    raise ResourceValidationError("approved_quantity cannot exceed requested_quantity.")
                it.approved_quantity = qty
        elif payload.decision == "partially_approved":
            if not decisions_map:
                raise ResourceValidationError(
                    "partially_approved requires explicit item_decisions specifying approved_quantity."
                )
            for it in items:
                qty = decisions_map.get(it.id, 0.0)
                if qty > it.requested_quantity:
                    raise ResourceValidationError("approved_quantity cannot exceed requested_quantity.")
                it.approved_quantity = qty
        elif payload.decision == "rejected":
            for it in items:
                it.approved_quantity = 0.0
        elif payload.decision == "cancelled":
            active_allocs = self._session.scalars(
                select(ResourceAllocationModel).where(
                    ResourceAllocationModel.request_id == req.id,
                    ResourceAllocationModel.status.in_(["allocated", "partially_dispatched", "dispatched"]),
                )
            ).all()
            if active_allocs:
                raise ResourceWorkflowError(
                    "Release allocated/dispatched reservations before cancelling the request."
                )

        now = utc_now()
        prev_status = req.status
        req.status = payload.decision
        req.reviewed_by_user_id = actor.id
        req.reviewed_at = now
        req.review_reason = payload.reason
        req.version = int(req.version) + 1
        req.updated_at = now
        self._audit(
            organization_id=actor.organization_id,
            actor_user_id=actor.id,
            action=f"resource_request.{payload.decision}",
            entity_type="resource_request",
            entity_id=req.id,
            reason=payload.reason,
            details={"from": prev_status, "to": req.status},
        )
        return self._hydrate_request(req)

    def allocate_stock(
        self,
        request_id: str,
        payload: ResourceAllocationCreate,
        actor: UserModel,
        *,
        header_idempotency_key: str | None = None,
    ) -> ResourceAllocationResponse:
        effective_key = header_idempotency_key or payload.idempotency_key
        if effective_key:
            existing_alloc = self._session.scalar(
                select(ResourceAllocationModel).where(
                    ResourceAllocationModel.organization_id == actor.organization_id,
                    ResourceAllocationModel.idempotency_key == effective_key,
                )
            )
            if existing_alloc is not None:
                req_res = self._hydrate_request(self._get_request_or_404(existing_alloc.request_id, actor))
                for ar in req_res.allocations:
                    if ar.id == existing_alloc.id:
                        return ar

        req = self._get_request_or_404(request_id, actor)
        if req.status not in {"approved", "partially_approved"}:
            raise ResourceWorkflowError(
                f"Cannot allocate stock for request in status '{req.status}'; approval is required first."
            )

        req_item = self._session.get(ResourceRequestItemModel, payload.request_item_id)
        if (
            req_item is None
            or req_item.request_id != req.id
            or req_item.organization_id != actor.organization_id
        ):
            raise ResourceRequestNotFoundError(payload.request_item_id)

        approved_limit = float(req_item.approved_quantity or 0.0)
        remaining_needed = approved_limit - float(req_item.allocated_quantity)
        if payload.quantity > remaining_needed + 1e-9:
            raise ResourceWorkflowError(
                f"Allocation ({payload.quantity}) exceeds remaining approved quantity ({remaining_needed})."
            )

        inv = self._get_inventory_or_404(payload.inventory_item_id, actor)
        if inv.resource_id != req_item.resource_id:
            raise ResourceValidationError("Inventory lot resource_id does not match requested resource.")
        if payload.expected_inventory_version is not None and inv.version != payload.expected_inventory_version:
            raise ResourceWorkflowError("Inventory version conflict: refresh before allocating.")
        if inv.available_quantity is None:
            raise ResourceWorkflowError("Cannot allocate stock when available quantity is unknown.")
        if inv.available_quantity < payload.quantity:
            raise ResourceWorkflowError(
                f"Insufficient usable available quantity ({inv.available_quantity}) for allocation ({payload.quantity})."
            )

        now = utc_now()
        exp_utc = _ensure_utc(inv.expiry_date)
        if exp_utc is not None and exp_utc <= now:
            raise ResourceWorkflowError("Cannot allocate an expired inventory lot.")

        storage = self._get_storage_or_404(inv.storage_location_id, actor)
        if storage.verification_status == "rejected" or storage.operational_status in {
            "closed",
            "temporarily_unavailable",
        }:
            raise ResourceWorkflowError(
                f"Cannot allocate from storage '{storage.name}' (verification={storage.verification_status}, ops={storage.operational_status})."
            )

        req_item_stmt = (
            update(ResourceRequestItemModel)
            .where(
                ResourceRequestItemModel.id == req_item.id,
                ResourceRequestItemModel.request_id == req.id,
                ResourceRequestItemModel.organization_id == actor.organization_id,
                ResourceRequestItemModel.approved_quantity.is_not(None),
                ResourceRequestItemModel.approved_quantity - ResourceRequestItemModel.allocated_quantity
                >= float(payload.quantity) - 1e-9,
            )
            .values(
                allocated_quantity=ResourceRequestItemModel.allocated_quantity + float(payload.quantity),
            )
        )
        if self._session.execute(req_item_stmt).rowcount != 1:
            raise ResourceWorkflowError(
                "Allocation exceeds remaining approved request item quantity or concurrent update occurred."
            )

        current_version = int(inv.version)
        stmt = (
            update(ResourceInventoryItemModel)
            .where(
                ResourceInventoryItemModel.id == inv.id,
                ResourceInventoryItemModel.organization_id == actor.organization_id,
                ResourceInventoryItemModel.version == current_version,
                ResourceInventoryItemModel.available_quantity >= payload.quantity,
            )
            .values(
                available_quantity=ResourceInventoryItemModel.available_quantity - payload.quantity,
                reserved_quantity=ResourceInventoryItemModel.reserved_quantity + payload.quantity,
                version=current_version + 1,
                updated_at=now,
            )
        )
        if self._session.execute(stmt).rowcount != 1:
            self._session.rollback()
            raise ResourceWorkflowError(
                "Concurrent stock modification or insufficient available quantity; allocation rejected safely."
            )

        self._session.refresh(inv)
        self._session.refresh(req_item)

        alloc = ResourceAllocationModel(
            organization_id=actor.organization_id,
            request_id=req.id,
            request_item_id=req_item.id,
            inventory_item_id=inv.id,
            idempotency_key=effective_key,
            allocated_quantity=payload.quantity,
            dispatched_quantity=0.0,
            status="allocated",
            allocated_by_user_id=actor.id,
            reason=payload.reason,
            is_demo=bool(req.is_demo or inv.is_demo),
            created_at=now,
            updated_at=now,
        )
        self._session.add(alloc)
        try:
            self._session.flush()
        except IntegrityError as exc:
            self._session.rollback()
            if effective_key:
                dup = self._session.scalar(
                    select(ResourceAllocationModel).where(
                        ResourceAllocationModel.organization_id == actor.organization_id,
                        ResourceAllocationModel.idempotency_key == effective_key,
                    )
                )
                if dup is not None:
                    req_res = self._hydrate_request(self._get_request_or_404(dup.request_id, actor))
                    for ar in req_res.allocations:
                        if ar.id == dup.id:
                            return ar
            raise ResourceWorkflowError("Could not persist allocation due to concurrent write.") from exc

        self._session.add(
            ResourceStockMovementModel(
                organization_id=actor.organization_id,
                inventory_item_id=inv.id,
                resource_id=inv.resource_id,
                storage_location_id=inv.storage_location_id,
                movement_type="reserved",
                quantity_delta=-payload.quantity,
                quantity_after_total=inv.total_recorded_quantity,
                quantity_after_available=inv.available_quantity,
                quantity_after_reserved=inv.reserved_quantity,
                quantity_after_dispatched=inv.dispatched_quantity,
                quantity_after_delivered=inv.delivered_quantity,
                quantity_after_damaged=inv.damaged_quantity,
                quantity_after_expired=inv.expired_quantity,
                reference_entity_type="resource_allocation",
                reference_entity_id=alloc.id,
                actor_user_id=actor.id,
                reason=payload.reason,
                provenance_source=inv.provenance_source,
                observed_at=now,
                is_demo=inv.is_demo,
                created_at=now,
            )
        )
        self._audit(
            organization_id=actor.organization_id,
            actor_user_id=actor.id,
            action="resource_allocation.reserved",
            entity_type="resource_allocation",
            entity_id=alloc.id,
            reason=payload.reason,
            details={"request_id": req.id, "quantity": payload.quantity, "inventory_item_id": inv.id},
        )
        resource = self._get_resource_or_404(inv.resource_id, actor)
        return ResourceAllocationResponse(
            id=alloc.id,
            organization_id=alloc.organization_id,
            request_id=alloc.request_id,
            request_item_id=alloc.request_item_id,
            inventory_item_id=alloc.inventory_item_id,
            resource_id=resource.id,
            resource_name=resource.name,
            storage_location_id=storage.id,
            storage_location_name=storage.name,
            allocated_quantity=alloc.allocated_quantity,
            dispatched_quantity=alloc.dispatched_quantity,
            status=alloc.status,  # type: ignore[arg-type]
            allocated_by_user_id=alloc.allocated_by_user_id,
            reason=alloc.reason,
            is_demo=bool(alloc.is_demo),
            created_at=now,
            updated_at=now,
        )

    def release_allocation(
        self,
        allocation_id: str,
        payload: ResourceAllocationReleaseRequest,
        actor: UserModel,
    ) -> ResourceAllocationResponse:
        alloc = self._get_allocation_or_404(allocation_id, actor)
        unreleased = float(alloc.allocated_quantity) - float(alloc.dispatched_quantity)
        if unreleased <= 0.0 or alloc.status in {"dispatched", "cancelled", "returned"}:
            raise ResourceWorkflowError("Allocation has no remaining reserved stock to release.")

        inv = self._get_inventory_or_404(alloc.inventory_item_id, actor)
        req_item = self._session.get(ResourceRequestItemModel, alloc.request_item_id)
        now = utc_now()
        new_alloc_status = "cancelled" if alloc.dispatched_quantity == 0 else "partially_dispatched"
        alloc_stmt = (
            update(ResourceAllocationModel)
            .where(
                ResourceAllocationModel.id == alloc.id,
                ResourceAllocationModel.organization_id == actor.organization_id,
                ResourceAllocationModel.status.in_(["allocated", "partially_dispatched"]),
                ResourceAllocationModel.allocated_quantity - ResourceAllocationModel.dispatched_quantity
                >= unreleased - 1e-9,
            )
            .values(
                allocated_quantity=alloc.dispatched_quantity,
                status=new_alloc_status,
                updated_at=now,
            )
        )
        if self._session.execute(alloc_stmt).rowcount != 1:
            raise ResourceWorkflowError("Concurrent allocation update blocked release; retry cleanly.")

        current_version = int(inv.version)
        next_available = None if inv.available_quantity is None else (inv.available_quantity + unreleased)
        stmt = (
            update(ResourceInventoryItemModel)
            .where(
                ResourceInventoryItemModel.id == inv.id,
                ResourceInventoryItemModel.organization_id == actor.organization_id,
                ResourceInventoryItemModel.version == current_version,
                ResourceInventoryItemModel.reserved_quantity >= unreleased,
            )
            .values(
                available_quantity=next_available,
                reserved_quantity=ResourceInventoryItemModel.reserved_quantity - unreleased,
                version=current_version + 1,
                updated_at=now,
            )
        )
        if self._session.execute(stmt).rowcount != 1:
            self._session.rollback()
            raise ResourceWorkflowError("Concurrent inventory update while releasing allocation.")
        self._session.refresh(inv)
        self._session.refresh(alloc)
        if req_item is not None:
            req_item.allocated_quantity = max(0.0, float(req_item.allocated_quantity) - unreleased)

        self._session.add(
            ResourceStockMovementModel(
                organization_id=actor.organization_id,
                inventory_item_id=inv.id,
                resource_id=inv.resource_id,
                storage_location_id=inv.storage_location_id,
                movement_type="reservation_released",
                quantity_delta=unreleased,
                quantity_after_total=inv.total_recorded_quantity,
                quantity_after_available=inv.available_quantity,
                quantity_after_reserved=inv.reserved_quantity,
                quantity_after_dispatched=inv.dispatched_quantity,
                quantity_after_delivered=inv.delivered_quantity,
                quantity_after_damaged=inv.damaged_quantity,
                quantity_after_expired=inv.expired_quantity,
                reference_entity_type="resource_allocation",
                reference_entity_id=alloc.id,
                actor_user_id=actor.id,
                reason=payload.reason,
                provenance_source=inv.provenance_source,
                observed_at=now,
                is_demo=inv.is_demo,
                created_at=now,
            )
        )
        self._audit(
            organization_id=actor.organization_id,
            actor_user_id=actor.id,
            action="resource_allocation.released",
            entity_type="resource_allocation",
            entity_id=alloc.id,
            reason=payload.reason,
            details={"released_quantity": unreleased},
        )
        resource = self._get_resource_or_404(inv.resource_id, actor)
        storage = self._get_storage_or_404(inv.storage_location_id, actor)
        return ResourceAllocationResponse(
            id=alloc.id,
            organization_id=alloc.organization_id,
            request_id=alloc.request_id,
            request_item_id=alloc.request_item_id,
            inventory_item_id=alloc.inventory_item_id,
            resource_id=resource.id,
            resource_name=resource.name,
            storage_location_id=storage.id,
            storage_location_name=storage.name,
            allocated_quantity=alloc.allocated_quantity,
            dispatched_quantity=alloc.dispatched_quantity,
            status=alloc.status,  # type: ignore[arg-type]
            allocated_by_user_id=alloc.allocated_by_user_id,
            reason=alloc.reason,
            is_demo=bool(alloc.is_demo),
            created_at=_ensure_utc(alloc.created_at) or now,
            updated_at=now,
        )

    def dispatch_allocation(
        self,
        allocation_id: str,
        payload: ResourceDispatchCreate,
        actor: UserModel,
    ) -> ResourceDispatchResponse:
        alloc = self._get_allocation_or_404(allocation_id, actor)
        remaining_to_dispatch = float(alloc.allocated_quantity) - float(alloc.dispatched_quantity)
        if alloc.status in {"cancelled", "returned"} or remaining_to_dispatch <= 0.0:
            raise ResourceWorkflowError("Allocation has no remaining quantity available for dispatch.")
        if payload.quantity > remaining_to_dispatch + 1e-9:
            raise ResourceWorkflowError(
                f"Dispatch quantity ({payload.quantity}) exceeds unreleased allocation ({remaining_to_dispatch})."
            )

        if payload.destination_storage_id:
            self._get_storage_or_404(payload.destination_storage_id, actor)
        if payload.destination_facility_id:
            fac = self._session.get(MedicalFacilityModel, payload.destination_facility_id)
            if fac is None or fac.organization_id != actor.organization_id:
                raise ResourceDispatchNotFoundError(payload.destination_facility_id)
            if fac.verification_status == "rejected":
                raise ResourceWorkflowError("Cannot dispatch resources to a rejected medical facility.")
        if payload.destination_shelter_id:
            sh = self._session.get(ShelterSafeZoneModel, payload.destination_shelter_id)
            if sh is None or sh.organization_id != actor.organization_id:
                raise ResourceDispatchNotFoundError(payload.destination_shelter_id)
            if sh.verification_status == "rejected":
                raise ResourceWorkflowError("Cannot dispatch resources to a rejected shelter or safe zone.")
        if payload.destination_task_id:
            task = self._session.get(RescueTaskModel, payload.destination_task_id)
            if task is None or task.organization_id != actor.organization_id:
                raise ResourceDispatchNotFoundError(payload.destination_task_id)

        inv = self._get_inventory_or_404(alloc.inventory_item_id, actor)
        now = utc_now()
        new_disp_qty = round(float(alloc.dispatched_quantity) + float(payload.quantity), 3)
        new_alloc_status = (
            "dispatched" if new_disp_qty >= float(alloc.allocated_quantity) - 1e-9 else "partially_dispatched"
        )
        alloc_stmt = (
            update(ResourceAllocationModel)
            .where(
                ResourceAllocationModel.id == alloc.id,
                ResourceAllocationModel.organization_id == actor.organization_id,
                ResourceAllocationModel.status.in_(["allocated", "partially_dispatched"]),
                ResourceAllocationModel.allocated_quantity - ResourceAllocationModel.dispatched_quantity
                >= float(payload.quantity) - 1e-9,
            )
            .values(
                dispatched_quantity=new_disp_qty,
                status=new_alloc_status,
                updated_at=now,
            )
        )
        if self._session.execute(alloc_stmt).rowcount != 1:
            raise ResourceWorkflowError("Concurrent allocation dispatch detected; retry cleanly.")

        current_version = int(inv.version)
        stmt = (
            update(ResourceInventoryItemModel)
            .where(
                ResourceInventoryItemModel.id == inv.id,
                ResourceInventoryItemModel.organization_id == actor.organization_id,
                ResourceInventoryItemModel.version == current_version,
                ResourceInventoryItemModel.reserved_quantity >= payload.quantity,
            )
            .values(
                reserved_quantity=ResourceInventoryItemModel.reserved_quantity - payload.quantity,
                dispatched_quantity=ResourceInventoryItemModel.dispatched_quantity + payload.quantity,
                version=current_version + 1,
                updated_at=now,
            )
        )
        if self._session.execute(stmt).rowcount != 1:
            self._session.rollback()
            raise ResourceWorkflowError("Concurrent inventory update blocked dispatch; retry cleanly.")
        self._session.refresh(inv)
        self._session.refresh(alloc)

        req_item = self._session.get(ResourceRequestItemModel, alloc.request_item_id)
        if req_item is not None:
            req_item.dispatched_quantity = round(float(req_item.dispatched_quantity) + float(payload.quantity), 3)

        disp = ResourceDispatchModel(
            organization_id=actor.organization_id,
            allocation_id=alloc.id,
            request_id=alloc.request_id,
            inventory_item_id=inv.id,
            destination_kind=payload.destination_kind,
            destination_storage_id=payload.destination_storage_id,
            destination_facility_id=payload.destination_facility_id,
            destination_shelter_id=payload.destination_shelter_id,
            destination_task_id=payload.destination_task_id,
            destination_label=payload.destination_label,
            dispatched_quantity=payload.quantity,
            delivered_quantity=None,
            damaged_in_transit_quantity=0.0,
            shortage_quantity=0.0,
            status="dispatched",
            transport_reference=payload.transport_reference,
            dispatched_by_user_id=actor.id,
            dispatched_at=now,
            is_demo=bool(alloc.is_demo),
            created_at=now,
            updated_at=now,
        )
        self._session.add(disp)
        self._session.flush()

        self._session.add(
            ResourceStockMovementModel(
                organization_id=actor.organization_id,
                inventory_item_id=inv.id,
                resource_id=inv.resource_id,
                storage_location_id=inv.storage_location_id,
                movement_type="dispatched",
                quantity_delta=-payload.quantity,
                quantity_after_total=inv.total_recorded_quantity,
                quantity_after_available=inv.available_quantity,
                quantity_after_reserved=inv.reserved_quantity,
                quantity_after_dispatched=inv.dispatched_quantity,
                quantity_after_delivered=inv.delivered_quantity,
                quantity_after_damaged=inv.damaged_quantity,
                quantity_after_expired=inv.expired_quantity,
                reference_entity_type="resource_dispatch",
                reference_entity_id=disp.id,
                actor_user_id=actor.id,
                reason=payload.reason,
                provenance_source=inv.provenance_source,
                observed_at=now,
                is_demo=inv.is_demo,
                created_at=now,
            )
        )
        self._audit(
            organization_id=actor.organization_id,
            actor_user_id=actor.id,
            action="resource_dispatch.dispatched",
            entity_type="resource_dispatch",
            entity_id=disp.id,
            reason=payload.reason,
            details={"quantity": payload.quantity, "destination": payload.destination_label},
        )
        req_resp = self._hydrate_request(self._get_request_or_404(alloc.request_id, actor))
        return next(d for d in req_resp.dispatches if d.id == disp.id)

    def mark_dispatch_in_transit(
        self,
        dispatch_id: str,
        payload: DispatchTransitionRequest,
        actor: UserModel,
    ) -> ResourceDispatchResponse:
        disp = self._get_dispatch_or_404(dispatch_id, actor)
        if disp.status != "dispatched":
            raise ResourceWorkflowError(f"Only 'dispatched' shipments can enter 'in_transit' (current={disp.status}).")
        now = utc_now()
        disp_stmt = (
            update(ResourceDispatchModel)
            .where(
                ResourceDispatchModel.id == disp.id,
                ResourceDispatchModel.organization_id == actor.organization_id,
                ResourceDispatchModel.status == "dispatched",
            )
            .values(
                status="in_transit",
                in_transit_at=now,
                updated_at=now,
            )
        )
        if self._session.execute(disp_stmt).rowcount != 1:
            raise ResourceWorkflowError("Concurrent dispatch status change detected; retry cleanly.")
        self._session.refresh(disp)
        inv = self._get_inventory_or_404(disp.inventory_item_id, actor)
        self._session.add(
            ResourceStockMovementModel(
                organization_id=actor.organization_id,
                inventory_item_id=inv.id,
                resource_id=inv.resource_id,
                storage_location_id=inv.storage_location_id,
                movement_type="in_transit",
                quantity_delta=0.0,
                quantity_after_total=inv.total_recorded_quantity,
                quantity_after_available=inv.available_quantity,
                quantity_after_reserved=inv.reserved_quantity,
                quantity_after_dispatched=inv.dispatched_quantity,
                quantity_after_delivered=inv.delivered_quantity,
                quantity_after_damaged=inv.damaged_quantity,
                quantity_after_expired=inv.expired_quantity,
                reference_entity_type="resource_dispatch",
                reference_entity_id=disp.id,
                actor_user_id=actor.id,
                reason=payload.reason,
                provenance_source=inv.provenance_source,
                observed_at=now,
                is_demo=inv.is_demo,
                created_at=now,
            )
        )
        self._audit(
            organization_id=actor.organization_id,
            actor_user_id=actor.id,
            action="resource_dispatch.in_transit",
            entity_type="resource_dispatch",
            entity_id=disp.id,
            reason=payload.reason,
            details={"destination": disp.destination_label},
        )
        req_resp = self._hydrate_request(self._get_request_or_404(disp.request_id, actor))
        return next(d for d in req_resp.dispatches if d.id == disp.id)

    def confirm_delivery(
        self,
        dispatch_id: str,
        payload: DispatchDeliveryRequest,
        actor: UserModel,
    ) -> ResourceDispatchResponse:
        disp = self._get_dispatch_or_404(dispatch_id, actor)
        if disp.status not in {"dispatched", "in_transit"}:
            raise ResourceWorkflowError(f"Cannot confirm delivery for dispatch in status '{disp.status}'.")
        if payload.delivered_quantity + payload.damaged_in_transit_quantity > disp.dispatched_quantity + 1e-9:
            raise ResourceValidationError(
                "delivered_quantity + damaged_in_transit_quantity cannot exceed dispatched_quantity."
            )

        shortage = max(
            0.0,
            round(disp.dispatched_quantity - payload.delivered_quantity - payload.damaged_in_transit_quantity, 3),
        )
        inv = self._get_inventory_or_404(disp.inventory_item_id, actor)
        now = utc_now()
        disp_stmt = (
            update(ResourceDispatchModel)
            .where(
                ResourceDispatchModel.id == disp.id,
                ResourceDispatchModel.organization_id == actor.organization_id,
                ResourceDispatchModel.status.in_(["dispatched", "in_transit"]),
            )
            .values(
                delivered_quantity=payload.delivered_quantity,
                damaged_in_transit_quantity=payload.damaged_in_transit_quantity,
                shortage_quantity=shortage,
                status="delivered",
                delivered_by_user_id=actor.id,
                delivered_at=now,
                delivery_notes=payload.delivery_notes,
                updated_at=now,
            )
        )
        if self._session.execute(disp_stmt).rowcount != 1:
            raise ResourceWorkflowError("Concurrent delivery confirmation blocked; dispatch already transitioned.")

        current_version = int(inv.version)
        stmt = (
            update(ResourceInventoryItemModel)
            .where(
                ResourceInventoryItemModel.id == inv.id,
                ResourceInventoryItemModel.organization_id == actor.organization_id,
                ResourceInventoryItemModel.version == current_version,
                ResourceInventoryItemModel.dispatched_quantity >= disp.dispatched_quantity,
            )
            .values(
                dispatched_quantity=ResourceInventoryItemModel.dispatched_quantity - disp.dispatched_quantity,
                delivered_quantity=ResourceInventoryItemModel.delivered_quantity + payload.delivered_quantity,
                damaged_quantity=ResourceInventoryItemModel.damaged_quantity + payload.damaged_in_transit_quantity,
                version=current_version + 1,
                updated_at=now,
            )
        )
        if self._session.execute(stmt).rowcount != 1:
            self._session.rollback()
            raise ResourceWorkflowError("Concurrent inventory update while recording delivery.")
        self._session.refresh(inv)
        self._session.refresh(disp)

        alloc = self._get_allocation_or_404(disp.allocation_id, actor)
        req_item = self._session.get(ResourceRequestItemModel, alloc.request_item_id)
        if req_item is not None:
            req_item.delivered_quantity = round(float(req_item.delivered_quantity) + payload.delivered_quantity, 3)
            req_item.shortage_quantity = round(float(req_item.shortage_quantity) + shortage, 3)

        self._session.add(
            ResourceStockMovementModel(
                organization_id=actor.organization_id,
                inventory_item_id=inv.id,
                resource_id=inv.resource_id,
                storage_location_id=inv.storage_location_id,
                movement_type="delivered",
                quantity_delta=payload.delivered_quantity,
                quantity_after_total=inv.total_recorded_quantity,
                quantity_after_available=inv.available_quantity,
                quantity_after_reserved=inv.reserved_quantity,
                quantity_after_dispatched=inv.dispatched_quantity,
                quantity_after_delivered=inv.delivered_quantity,
                quantity_after_damaged=inv.damaged_quantity,
                quantity_after_expired=inv.expired_quantity,
                reference_entity_type="resource_dispatch",
                reference_entity_id=disp.id,
                actor_user_id=actor.id,
                reason=payload.reason,
                provenance_source=inv.provenance_source,
                observed_at=now,
                is_demo=inv.is_demo,
                created_at=now,
            )
        )
        self._audit(
            organization_id=actor.organization_id,
            actor_user_id=actor.id,
            action="resource_dispatch.delivered",
            entity_type="resource_dispatch",
            entity_id=disp.id,
            reason=payload.reason,
            details={
                "delivered_quantity": payload.delivered_quantity,
                "damaged": payload.damaged_in_transit_quantity,
                "shortage": shortage,
            },
        )
        req_resp = self._hydrate_request(self._get_request_or_404(disp.request_id, actor))
        return next(d for d in req_resp.dispatches if d.id == disp.id)

    def verify_delivery(
        self,
        dispatch_id: str,
        payload: DispatchVerifyDeliveryRequest,
        actor: UserModel,
    ) -> ResourceDispatchResponse:
        disp = self._get_dispatch_or_404(dispatch_id, actor)
        if disp.status != "delivered":
            raise ResourceWorkflowError(
                f"Only 'delivered' shipments can receive delivery verification (current={disp.status})."
            )
        now = utc_now()
        disp_stmt = (
            update(ResourceDispatchModel)
            .where(
                ResourceDispatchModel.id == disp.id,
                ResourceDispatchModel.organization_id == actor.organization_id,
                ResourceDispatchModel.status == "delivered",
            )
            .values(
                status="delivery_verified",
                delivery_verified_by_user_id=actor.id,
                delivery_verified_at=now,
                delivery_verification_notes=payload.verification_notes,
                updated_at=now,
            )
        )
        if self._session.execute(disp_stmt).rowcount != 1:
            raise ResourceWorkflowError("Concurrent delivery verification blocked; receipt already verified.")
        self._session.refresh(disp)

        alloc = self._get_allocation_or_404(disp.allocation_id, actor)
        req_item = self._session.get(ResourceRequestItemModel, alloc.request_item_id)
        if req_item is not None and disp.delivered_quantity is not None:
            req_item.verified_delivered_quantity = round(
                float(req_item.verified_delivered_quantity) + float(disp.delivered_quantity), 3
            )

        req = self._get_request_or_404(disp.request_id, actor)
        all_items = list(
            self._session.scalars(
                select(ResourceRequestItemModel).where(ResourceRequestItemModel.request_id == req.id)
            ).all()
        )
        if all_items and all(
            it.verified_delivered_quantity >= float(it.approved_quantity or 0.0) - 1e-9
            for it in all_items
            if (it.approved_quantity or 0.0) > 0.0
        ):
            req.status = "fulfilled"
            req.version = int(req.version) + 1
            req.updated_at = now

        inv = self._get_inventory_or_404(disp.inventory_item_id, actor)
        self._session.add(
            ResourceStockMovementModel(
                organization_id=actor.organization_id,
                inventory_item_id=inv.id,
                resource_id=inv.resource_id,
                storage_location_id=inv.storage_location_id,
                movement_type="delivery_verified",
                quantity_delta=disp.delivered_quantity,
                quantity_after_total=inv.total_recorded_quantity,
                quantity_after_available=inv.available_quantity,
                quantity_after_reserved=inv.reserved_quantity,
                quantity_after_dispatched=inv.dispatched_quantity,
                quantity_after_delivered=inv.delivered_quantity,
                quantity_after_damaged=inv.damaged_quantity,
                quantity_after_expired=inv.expired_quantity,
                reference_entity_type="resource_dispatch",
                reference_entity_id=disp.id,
                actor_user_id=actor.id,
                reason=payload.reason,
                provenance_source=inv.provenance_source,
                observed_at=now,
                is_demo=inv.is_demo,
                created_at=now,
            )
        )
        self._audit(
            organization_id=actor.organization_id,
            actor_user_id=actor.id,
            action="resource_dispatch.delivery_verified",
            entity_type="resource_dispatch",
            entity_id=disp.id,
            reason=payload.reason,
            details={"verified_quantity": disp.delivered_quantity or 0.0},
        )
        req_resp = self._hydrate_request(req)
        return next(d for d in req_resp.dispatches if d.id == disp.id)

    def monitoring_summary(
        self,
        actor: UserModel,
        *,
        is_demo: bool | None = None,
    ) -> ResourceMonitoringSummary:
        now = utc_now()
        catalog_count = len(
            self._session.scalars(
                select(ResourceCatalogModel.id).where(
                    ResourceCatalogModel.organization_id == actor.organization_id,
                    *( [ResourceCatalogModel.is_demo.is_(is_demo)] if is_demo is not None else [] ),
                )
            ).all()
        )
        storages = list(
            self._session.scalars(
                select(ResourceStorageLocationModel).where(
                    ResourceStorageLocationModel.organization_id == actor.organization_id,
                    *( [ResourceStorageLocationModel.is_demo.is_(is_demo)] if is_demo is not None else [] ),
                )
            ).all()
        )
        inv_rows = list(
            self._session.scalars(
                select(ResourceInventoryItemModel).where(
                    ResourceInventoryItemModel.organization_id == actor.organization_id,
                    *( [ResourceInventoryItemModel.is_demo.is_(is_demo)] if is_demo is not None else [] ),
                )
            ).all()
        )
        hydrated = self._hydrate_inventory_items(inv_rows, actor)

        unknown_count = sum(1 for i in hydrated if i.available_quantity is None)
        out_count = sum(1 for i in hydrated if i.available_quantity is not None and i.available_quantity == 0)
        low_count = sum(1 for i in hydrated if i.is_low_stock and (i.available_quantity or 0) > 0)
        stale_count = sum(1 for i in hydrated if i.is_stale)
        unver_count = sum(1 for i in hydrated if i.verification_status != "verified")
        exp_soon = sum(1 for i in hydrated if i.is_expiring_soon)
        expired = sum(1 for i in hydrated if i.is_expired)
        damaged = sum(1 for i in hydrated if i.damaged_quantity > 0)

        flagged = [
            i
            for i in hydrated
            if i.available_quantity is None
            or i.is_low_stock
            or i.is_stale
            or i.is_expired
            or i.is_expiring_soon
            or i.damaged_quantity > 0
            or i.verification_status != "verified"
        ][:20]

        open_reqs = len(
            self._session.scalars(
                select(ResourceRequestModel.id).where(
                    ResourceRequestModel.organization_id == actor.organization_id,
                    ResourceRequestModel.status.in_(
                        ["draft", "submitted", "under_review", "approved", "partially_approved"]
                    ),
                )
            ).all()
        )
        pending_disp = len(
            self._session.scalars(
                select(ResourceDispatchModel.id).where(
                    ResourceDispatchModel.organization_id == actor.organization_id,
                    ResourceDispatchModel.status.in_(["dispatched", "in_transit"]),
                )
            ).all()
        )
        unver_deliv = len(
            self._session.scalars(
                select(ResourceDispatchModel.id).where(
                    ResourceDispatchModel.organization_id == actor.organization_id,
                    ResourceDispatchModel.status == "delivered",
                )
            ).all()
        )

        return ResourceMonitoringSummary(
            total_catalog_resources=catalog_count,
            total_storage_locations=len(storages),
            verified_storage_locations=sum(1 for s in storages if s.verification_status == "verified"),
            total_inventory_lots=len(hydrated),
            unknown_stock_lots=unknown_count,
            low_stock_lots=low_count,
            out_of_stock_lots=out_count,
            stale_stock_lots=stale_count,
            unverified_stock_lots=unver_count,
            expiring_soon_lots=exp_soon,
            expired_lots=expired,
            damaged_lots=damaged,
            open_requests=open_reqs,
            pending_dispatches=pending_disp,
            unverified_deliveries=unver_deliv,
            flagged_items=flagged,
            notification_status_note=(
                "Dashboard monitoring summary only; no external notification provider, supplier, or transport alert was triggered."
            ),
            generated_at=now,
        )

    def list_audit_events(self, actor: UserModel, *, limit: int = 100) -> list[dict[str, object]]:
        rows = self._session.scalars(
            select(AuditEventModel)
            .where(
                AuditEventModel.organization_id == actor.organization_id,
                AuditEventModel.entity_type.in_(
                    [
                        "resource_catalog",
                        "resource_storage_location",
                        "resource_inventory",
                        "resource_request",
                        "resource_allocation",
                        "resource_dispatch",
                    ]
                ),
            )
            .order_by(AuditEventModel.created_at.desc())
            .limit(limit)
        ).all()
        return [
            {
                "id": r.id,
                "action": r.action,
                "entity_type": r.entity_type,
                "entity_id": r.entity_id,
                "actor_user_id": r.actor_user_id,
                "reason": r.reason,
                "details": dict(r.details or {}),
                "created_at": (_ensure_utc(r.created_at) or utc_now()).isoformat(),
            }
            for r in rows
        ]
