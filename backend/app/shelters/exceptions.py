from __future__ import annotations


class ShelterNotFoundError(LookupError):
    """Raised when a shelter or safe zone does not exist or is outside caller scope."""

    def __init__(self, shelter_id: str) -> None:
        super().__init__(f"Shelter or safe zone '{shelter_id}' was not found.")
        self.shelter_id = shelter_id


class ShelterCapacityNotFoundError(LookupError):
    """Raised when a shelter capacity observation does not exist for the target record."""

    def __init__(self, observation_id: str) -> None:
        super().__init__(f"Shelter capacity observation '{observation_id}' was not found.")
        self.observation_id = observation_id


class ShelterWorkflowError(ValueError):
    """Raised when a shelter/safe-zone state transition or duplicate invariant fails."""

    def __init__(self, message: str) -> None:
        super().__init__(message)


class InvalidShelterQueryError(ValueError):
    """Raised when shelter filter or proximity parameters are invalid."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
