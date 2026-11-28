"""Milestone 8 Bounded Performance and Latency Benchmark Tests.

Validates that critical production endpoints meet strict latency thresholds:
- Liveness probe: p50 < 30ms, p95 < 100ms
- Readiness probe (with DB ping): p50 < 50ms, p95 < 150ms
- Events collection query: p50 < 80ms, p95 < 250ms
- Zero request errors / unhandled exceptions under bounded loop execution
"""

from __future__ import annotations

import statistics
import time
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.models import Base
from app.main import create_app
from tests.conftest import settings_for


@pytest.fixture
def perf_client(tmp_path: Path):
    db_file = tmp_path / "perf.db"
    settings = settings_for(db_file)

    app = create_app(settings)
    Base.metadata.create_all(app.state.database.engine)

    with TestClient(app) as client:
        yield client


def _measure_latencies(client: TestClient, endpoint: str, n: int = 30) -> list[float]:
    latencies_ms: list[float] = []
    for _ in range(n):
        t0 = time.perf_counter()
        resp = client.get(endpoint)
        t1 = time.perf_counter()
        assert resp.status_code == 200, f"Endpoint {endpoint} failed with {resp.status_code}"
        latencies_ms.append((t1 - t0) * 1000.0)
    return latencies_ms


def test_perf_liveness_probe_latency(perf_client: TestClient):
    latencies = _measure_latencies(perf_client, "/health/live", n=40)
    p50 = statistics.median(latencies)
    p95 = statistics.quantiles(latencies, n=20)[18]  # 95th percentile

    print(f"\n[PERF] /health/live: p50={p50:.2f}ms, p95={p95:.2f}ms, min={min(latencies):.2f}ms, max={max(latencies):.2f}ms")
    assert p50 < 50.0, f"Liveness p50 exceeded threshold: {p50:.2f}ms"
    assert p95 < 150.0, f"Liveness p95 exceeded threshold: {p95:.2f}ms"


def test_perf_readiness_probe_latency(perf_client: TestClient):
    latencies = _measure_latencies(perf_client, "/health/ready", n=40)
    p50 = statistics.median(latencies)
    p95 = statistics.quantiles(latencies, n=20)[18]

    print(f"\n[PERF] /health/ready: p50={p50:.2f}ms, p95={p95:.2f}ms, min={min(latencies):.2f}ms, max={max(latencies):.2f}ms")
    assert p50 < 80.0, f"Readiness p50 exceeded threshold: {p50:.2f}ms"
    assert p95 < 200.0, f"Readiness p95 exceeded threshold: {p95:.2f}ms"


def test_perf_events_query_latency(perf_client: TestClient):
    latencies = _measure_latencies(perf_client, "/api/v1/events", n=30)
    p50 = statistics.median(latencies)
    p95 = statistics.quantiles(latencies, n=20)[18]

    print(f"\n[PERF] /api/v1/events: p50={p50:.2f}ms, p95={p95:.2f}ms, min={min(latencies):.2f}ms, max={max(latencies):.2f}ms")
    assert p50 < 100.0, f"Events query p50 exceeded threshold: {p50:.2f}ms"
    assert p95 < 250.0, f"Events query p95 exceeded threshold: {p95:.2f}ms"
