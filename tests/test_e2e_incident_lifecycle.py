"""Root cross-application contract and end-to-end integration test runner.

Exercises the complete Citizen-to-Rescue lifecycle against the backend FastAPI application.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure backend package is discoverable from repository root
REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Import and expose the complete lifecycle test from backend tests
from backend.tests.test_incident_lifecycle_e2e import (  # noqa: E402
    test_complete_incident_lifecycle_e2e,
)

__all__ = ["test_complete_incident_lifecycle_e2e"]
