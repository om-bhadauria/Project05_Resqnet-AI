"""Domain exceptions for Phase 7 Emergency Resources Management."""


class ResourceNotFoundError(LookupError):
    """Raised when a resource catalog item is missing or out of organization scope."""


class StorageLocationNotFoundError(LookupError):
    """Raised when a storage location is missing or out of organization scope."""


class InventoryItemNotFoundError(LookupError):
    """Raised when an inventory lot record is missing or out of organization scope."""


class ResourceRequestNotFoundError(LookupError):
    """Raised when a resource request is missing or out of organization scope."""


class ResourceAllocationNotFoundError(LookupError):
    """Raised when an allocation record is missing or out of organization scope."""


class ResourceDispatchNotFoundError(LookupError):
    """Raised when a dispatch record is missing or out of organization scope."""


class ResourceValidationError(ValueError):
    """Raised on semantic/domain validation errors (HTTP 422)."""


class ResourceWorkflowError(ValueError):
    """Raised when a resource state/stock invariant forbids an action (HTTP 409)."""
