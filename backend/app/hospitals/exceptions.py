from __future__ import annotations


class HospitalNotFoundError(LookupError):
    """Raised when a medical facility does not exist or is outside the caller's scope."""

    def __init__(self, facility_id: str) -> None:
        super().__init__(f"Medical facility '{facility_id}' was not found.")
        self.facility_id = facility_id


class HospitalCapacityNotFoundError(LookupError):
    """Raised when a capacity observation does not exist for the target facility."""

    def __init__(self, observation_id: str) -> None:
        super().__init__(f"Capacity observation '{observation_id}' was not found.")
        self.observation_id = observation_id


class HospitalWorkflowError(ValueError):
    """Raised when a facility state transition or duplicate/workflow invariant fails."""

    def __init__(self, message: str) -> None:
        super().__init__(message)


class InvalidHospitalQueryError(ValueError):
    """Raised when facility filter, bounding, or proximity parameters are invalid."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
