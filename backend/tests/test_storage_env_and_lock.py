"""Phase 3.4: storage root aliasing and non-destructive lock diagnostics."""

from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from app.core.config import GIB, Settings
from app.storage.errors import StorageConfigurationError
from app.storage.instance import StorageInstanceLock, _process_alive


_WORKER = """
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, sys.argv[1])
from app.storage.instance import StorageInstanceLock

lock = StorageInstanceLock(Path(sys.argv[2]))
try:
    recovered = lock.acquire()
except Exception as exc:
    print("blocked " + type(exc).__name__, flush=True)
    raise SystemExit(3)
print("acquired " + str(recovered), flush=True)
if sys.argv[3] == "crash":
    os._exit(7)
time.sleep(float(sys.argv[4]))
lock.release()
"""


def _start_worker(root: Path, mode: str, hold_seconds: float) -> subprocess.Popen[str]:
    return subprocess.Popen(
        [
            sys.executable,
            "-c",
            _WORKER,
            str(Path(__file__).resolve().parents[1]),
            str(root),
            mode,
            str(hold_seconds),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


@pytest.fixture(autouse=True)
def _isolated_storage_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("RESQNET_STORAGE_ROOT", raising=False)
    monkeypatch.delenv("RESQNET_DATA_ROOT", raising=False)
    monkeypatch.setenv("RESQNET_ENV", "test")
    monkeypatch.setenv("RESQNET_TOKEN_SECRET", "storage-config-test-secret")
    monkeypatch.setenv("RESQNET_SEED_DEMO_DATA", "false")


def test_data_root_alias_sets_the_storage_root(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RESQNET_DATA_ROOT", r"F:\RESQNET-DATA")

    assert Settings.from_environment().storage_root == r"F:\RESQNET-DATA"


def test_legacy_storage_root_still_works(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RESQNET_STORAGE_ROOT", r"F:\RESQNET-DATA")

    assert Settings.from_environment().storage_root == r"F:\RESQNET-DATA"


def test_identical_aliases_are_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RESQNET_STORAGE_ROOT", r"F:\RESQNET-DATA")
    monkeypatch.setenv("RESQNET_DATA_ROOT", r"f:\resqnet-data")

    assert Settings.from_environment().storage_root == r"F:\RESQNET-DATA"


def test_conflicting_aliases_are_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RESQNET_STORAGE_ROOT", r"F:\RESQNET-DATA")
    monkeypatch.setenv("RESQNET_DATA_ROOT", r"G:\OTHER-DATA")

    with pytest.raises(RuntimeError, match="both set"):
        Settings.from_environment()


def test_blank_alias_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RESQNET_DATA_ROOT", "   ")

    with pytest.raises(RuntimeError, match="must not be blank"):
        Settings.from_environment()


def test_default_storage_root_is_unchanged() -> None:
    assert Settings.from_environment().storage_root == r"F:\RESQNET-DATA"


def test_storage_quota_and_reserve_are_configurable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RESQNET_STORAGE_QUOTA_GIB", "25")
    monkeypatch.setenv("RESQNET_STORAGE_RESERVE_GIB", "5")

    settings = Settings.from_environment()
    assert settings.storage_quota_bytes == 25 * GIB
    assert settings.storage_reserve_bytes == 5 * GIB


def test_missing_lock_file_is_reported_without_creating_it(tmp_path: Path) -> None:
    lock = StorageInstanceLock(tmp_path)
    snapshot = lock.inspect()

    assert snapshot.exists is False
    assert snapshot.payload_valid is False
    assert snapshot.holder_alive is None
    assert not lock.path.exists()


def test_acquire_records_pid_and_time_and_release_keeps_the_file(
    tmp_path: Path,
) -> None:
    lock = StorageInstanceLock(tmp_path)
    lock.acquire()
    try:
        snapshot = lock.inspect()
        assert snapshot.exists is True
        assert snapshot.payload_valid is True
        assert snapshot.pid == os.getpid()
        assert snapshot.holder_alive is True
        assert snapshot.owner_verified is True
        assert snapshot.pid_reused is False
        assert snapshot.acquired_at is not None
        assert snapshot.process_start_token is not None
        datetime.fromisoformat(snapshot.acquired_at)
    finally:
        lock.release()

    # Releasing must not delete the diagnostic file.
    after = lock.inspect()
    assert after.exists is True
    assert after.pid == os.getpid()
    payload = json.loads(lock.path.read_text(encoding="utf-8").lstrip("\n"))
    assert payload["pid"] == os.getpid()
    assert payload["process_start_token"] == after.process_start_token
    assert payload["lock_format"] == 2


def test_stale_lock_from_a_dead_process_is_detected_not_deleted(
    tmp_path: Path,
) -> None:
    lock = StorageInstanceLock(tmp_path)
    lock.path.write_text(
        json.dumps({"pid": 999999999, "acquired_at": "2026-01-01T00:00:00+00:00"}),
        encoding="utf-8",
    )

    stale = lock.inspect()
    assert stale.payload_valid is True
    assert stale.holder_alive is False
    assert stale.owner_verified is False
    assert stale.pid_reused is False

    recovered = lock.acquire()
    try:
        assert recovered is True
        assert lock.held is True
        current = lock.inspect()
        assert current.pid == os.getpid()
        assert current.owner_verified is True
    finally:
        lock.release()

    assert lock.path.exists()
    payload = json.loads(lock.path.read_text(encoding="utf-8").lstrip("\n"))
    assert payload["pid"] == os.getpid()


def test_malformed_lock_payload_is_reported_without_failing(tmp_path: Path) -> None:
    lock = StorageInstanceLock(tmp_path)
    lock.path.write_text("not json", encoding="utf-8")

    snapshot = lock.inspect()
    assert snapshot.exists is True
    assert snapshot.payload_valid is False
    assert snapshot.pid is None

    lock.acquire()
    lock.release()
    assert lock.inspect().payload_valid is True


def test_live_holder_blocks_a_second_acquire_without_deleting_the_file(
    tmp_path: Path,
) -> None:
    first = StorageInstanceLock(tmp_path)
    first.acquire()
    try:
        second = StorageInstanceLock(tmp_path)
        assert second.inspect().holder_alive is True
        assert second.inspect().owner_verified is True
        with pytest.raises(StorageConfigurationError):
            second.acquire()
        assert second.held is False
        assert first.path.exists()
    finally:
        first.release()


def test_process_liveness_probe_does_not_signal_the_process() -> None:
    assert _process_alive(os.getpid()) is True
    assert _process_alive(999999999) is False


def test_live_pid_reuse_is_detected_and_refused(tmp_path: Path) -> None:
    lock = StorageInstanceLock(tmp_path)
    lock.path.write_text(
        json.dumps(
            {
                "pid": os.getpid(),
                "acquired_at": "2026-01-01T00:00:00+00:00",
                "process_start_token": "0",
            }
        ),
        encoding="utf-8",
    )

    snapshot = lock.inspect()
    assert snapshot.holder_alive is True
    assert snapshot.owner_verified is False
    assert snapshot.pid_reused is True

    original = lock.path.read_bytes()
    with pytest.raises(StorageConfigurationError, match="PID reuse"):
        lock.acquire()
    assert lock.held is False
    assert lock.path.read_bytes() == original


def test_live_pid_without_start_identity_is_ambiguous_and_refused(
    tmp_path: Path,
) -> None:
    lock = StorageInstanceLock(tmp_path)
    lock.path.write_text(
        json.dumps(
            {
                "pid": os.getpid(),
                "acquired_at": "2026-01-01T00:00:00+00:00",
            }
        ),
        encoding="utf-8",
    )

    snapshot = lock.inspect()
    assert snapshot.holder_alive is True
    assert snapshot.owner_verified is None
    assert snapshot.pid_reused is None

    with pytest.raises(StorageConfigurationError, match="cannot be verified"):
        lock.acquire()
    assert lock.held is False
    assert lock.path.exists()


def test_graceful_release_allows_same_process_reacquisition(tmp_path: Path) -> None:
    first = StorageInstanceLock(tmp_path)
    first.acquire()
    first.release()

    second = StorageInstanceLock(tmp_path)
    assert second.acquire() is False
    try:
        assert second.held is True
        assert second.inspect().owner_verified is True
    finally:
        second.release()


def test_concurrent_acquisition_attempts_have_exactly_one_winner(
    tmp_path: Path,
) -> None:
    first = _start_worker(tmp_path, "hold", 2.0)
    second = _start_worker(tmp_path, "hold", 2.0)
    first_out, first_err = first.communicate(timeout=30)
    second_out, second_err = second.communicate(timeout=30)

    attempts = [
        (first.returncode, first_out, first_err),
        (second.returncode, second_out, second_err),
    ]
    winners = [item for item in attempts if item[0] == 0]
    blocked = [item for item in attempts if item[0] == 3]
    assert len(winners) == 1, attempts
    assert len(blocked) == 1, attempts
    assert "acquired" in winners[0][1]
    assert "blocked StorageConfigurationError" in blocked[0][1]

    after = StorageInstanceLock(tmp_path)
    after.acquire()
    try:
        assert after.held is True
        assert after.inspect().owner_verified is True
    finally:
        after.release()


def test_recovery_after_simulated_process_failure(tmp_path: Path) -> None:
    worker = _start_worker(tmp_path, "crash", 1.0)
    output, error = worker.communicate(timeout=30)
    assert worker.returncode == 7, (output, error)
    assert "acquired" in output

    stale = StorageInstanceLock(tmp_path).inspect()
    assert stale.holder_alive is False
    assert stale.owner_verified is False

    recovered = StorageInstanceLock(tmp_path)
    assert recovered.acquire() is True
    try:
        snapshot = recovered.inspect()
        assert snapshot.pid == os.getpid()
        assert snapshot.holder_alive is True
        assert snapshot.owner_verified is True
    finally:
        recovered.release()
