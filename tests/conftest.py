"""Conftest for root tests directory.
Imports common fixtures from backend/tests/conftest.py.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from backend.tests.conftest import (  # noqa: E402
    DEMO_PASSWORD,
    client,
    demo_password,
    settings_for,
)

__all__ = ["DEMO_PASSWORD", "client", "demo_password", "settings_for"]
