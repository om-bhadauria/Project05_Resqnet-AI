"""Single-process enforcement for one storage root.

The storage design is an in-process modular monolith: one download slot per
process, capacity scans that are not cross-process reservations, and no
distributed lease. Two server processes sharing one storage root would race on
finalization and retention, so startup takes an exclusive OS lock on the root
and refuses to continue when another live process holds it.

The lock file (``<root>/.instance.lock``) is left in place after shutdown. It
records the holder PID, acquisition time, and an opaque process-start token so
a later reader can distinguish the original process from a reused PID. It never
contains credentials. A stale file is recovered only after the recorded process
is verified not to be running; a live or unverifiable owner is never displaced.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path

from app.storage.errors import StorageConfigurationError


_LOCK_READ_LIMIT = 64 * 1024
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_STILL_ACTIVE = 259
_ERROR_ACCESS_DENIED = 5


@dataclass(frozen=True)
class LockSnapshot:
    """Read-only view of the lock file. Inspecting never changes the lock."""

    path: Path
    exists: bool
    pid: int | None
    acquired_at: str | None
    process_start_token: str | None
    payload_valid: bool
    holder_alive: bool | None
    owner_verified: bool | None
    pid_reused: bool | None


def _process_alive(pid: int) -> bool:
    """Report whether ``pid`` is a live process without signalling it.

    On Windows ``os.kill(pid, sig)`` terminates the process for ordinary signal
    numbers, so liveness is checked through ``OpenProcess``/``GetExitCodeProcess``
    instead. Nothing is sent to the process.
    """

    if os.name == "nt":  # pragma: no cover - exercised on Windows
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(
            _PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid)
        )
        if not handle:
            # Access denied means the process exists but is not inspectable.
            return kernel32.GetLastError() == _ERROR_ACCESS_DENIED
        try:
            exit_code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return False
            return exit_code.value == _STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)  # pragma: no cover - POSIX
    except ProcessLookupError:  # pragma: no cover - POSIX
        return False
    except PermissionError:  # pragma: no cover - POSIX
        return True
    return True  # pragma: no cover - POSIX


def _process_start_token(pid: int) -> str | None:
    """Return an opaque identity token for the process start time.

    Windows uses the ``FILETIME`` creation time in 100-nanosecond units. A
    reused PID therefore has a different token. POSIX reads field 22 of
    ``/proc/<pid>/stat`` when available. Returning ``None`` means the identity
    could not be established and callers must treat ownership as ambiguous.
    """

    if os.name == "nt":  # pragma: no cover - exercised on Windows
        import ctypes

        class _FileTime(ctypes.Structure):
            _fields_ = [
                ("dwLowDateTime", ctypes.c_uint32),
                ("dwHighDateTime", ctypes.c_uint32),
            ]

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(
            _PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid)
        )
        if not handle:
            return None
        try:
            creation = _FileTime()
            exit_time = _FileTime()
            kernel_time = _FileTime()
            user_time = _FileTime()
            if not kernel32.GetProcessTimes(
                handle,
                ctypes.byref(creation),
                ctypes.byref(exit_time),
                ctypes.byref(kernel_time),
                ctypes.byref(user_time),
            ):
                return None
            return str((creation.dwHighDateTime << 32) | creation.dwLowDateTime)
        finally:
            kernel32.CloseHandle(handle)

    try:  # pragma: no cover - POSIX
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
        fields = stat.rsplit(")", 1)[1].split()
        return fields[19]
    except (OSError, IndexError, UnicodeDecodeError):  # pragma: no cover - POSIX
        return None


def _process_identity(
    pid: int, recorded_token: str | None
) -> tuple[bool, str | None, bool | None, bool | None]:
    """Return ``(alive, current_token, owner_verified, pid_reused)``."""

    if not _process_alive(pid):
        return False, None, False, False
    current = _process_start_token(pid)
    if recorded_token is None or current is None:
        return True, current, None, None
    verified = current == recorded_token
    return True, current, verified, not verified


class StorageInstanceLock:
    def __init__(self, root: Path, *, clock=None) -> None:
        self._root = root
        self._path = root / ".instance.lock"
        self._handle: int | None = None
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    @property
    def path(self) -> Path:
        return self._path

    @property
    def held(self) -> bool:
        return self._handle is not None

    def inspect(self) -> LockSnapshot:
        """Describe the lock file without acquiring, altering, or deleting it.

        Byte zero carries the OS lock. Windows byte-range locks make that byte
        unreadable to other handles, so the JSON payload starts at byte one and
        is read from there when a full read is denied. Older files that begin at
        byte zero are still understood.
        """

        if not self._path.is_file():
            return LockSnapshot(
                path=self._path,
                exists=False,
                pid=None,
                acquired_at=None,
                process_start_token=None,
                payload_valid=False,
                holder_alive=None,
                owner_verified=None,
                pid_reused=None,
            )
        try:
            payload = json.loads(self._read_payload())
        except (OSError, UnicodeDecodeError, ValueError, TypeError):
            return LockSnapshot(
                path=self._path,
                exists=True,
                pid=None,
                acquired_at=None,
                process_start_token=None,
                payload_valid=False,
                holder_alive=None,
                owner_verified=None,
                pid_reused=None,
            )
        pid = payload.get("pid") if isinstance(payload, dict) else None
        acquired_at = (
            payload.get("acquired_at") if isinstance(payload, dict) else None
        )
        recorded_token = (
            payload.get("process_start_token") if isinstance(payload, dict) else None
        )
        valid = isinstance(pid, int) and not isinstance(pid, bool) and pid > 0
        token = recorded_token if isinstance(recorded_token, str) else None
        alive: bool | None = None
        verified: bool | None = None
        reused: bool | None = None
        if valid:
            alive, _current, verified, reused = _process_identity(pid, token)
        return LockSnapshot(
            path=self._path,
            exists=True,
            pid=pid if valid else None,
            acquired_at=acquired_at if isinstance(acquired_at, str) else None,
            process_start_token=token,
            payload_valid=valid,
            holder_alive=alive,
            owner_verified=verified,
            pid_reused=reused,
        )

    def _read_payload(self) -> str:
        try:
            raw = self._path.read_bytes()
        except PermissionError:
            # Byte zero is locked by a live holder; the payload is after it.
            with self._path.open("rb") as handle:
                handle.seek(1)
                raw = handle.read()
        return raw.decode("utf-8").lstrip("\n")

    def acquire(self) -> bool:
        """Take exclusive ownership of the root.

        Returns ``True`` when an existing lock file was verified stale and
        recovered, otherwise ``False``. Raises ``StorageConfigurationError``
        when another process holds the OS lock, or when the lock file names a
        live or unverifiable owner. The lock file is never deleted.
        """

        if self._handle is not None:
            return False
        try:
            handle = os.open(self._path, os.O_CREAT | os.O_RDWR, 0o600)
        except OSError as exc:
            raise StorageConfigurationError(
                "The storage instance lock could not be opened."
            ) from exc

        locked = False
        try:
            os.lseek(handle, 0, os.SEEK_SET)
            self._lock_handle(handle)
            locked = True
            previous = self._read_previous_payload(handle)
            recovered = self._verify_previous_owner(previous)
            payload = self._build_payload()
            # Lock byte zero first, then keep the human-readable payload at
            # byte one so diagnostics can read it while the lock is held.
            os.lseek(handle, 0, os.SEEK_SET)
            self._write_all(handle, b"\n")
            os.lseek(handle, 1, os.SEEK_SET)
            self._write_all(handle, payload)
            os.ftruncate(handle, 1 + len(payload))
            os.fsync(handle)
        except StorageConfigurationError:
            if locked:
                try:
                    self._unlock_handle(handle)
                except OSError:
                    pass
            os.close(handle)
            raise
        except OSError as exc:
            if locked:
                try:
                    self._unlock_handle(handle)
                except OSError:
                    pass
            os.close(handle)
            raise StorageConfigurationError(
                "The storage instance lock could not be written. "
                "Run exactly one backend process per storage root."
            ) from exc

        self._handle = handle
        return recovered

    def release(self) -> None:
        handle = self._handle
        if handle is None:
            return
        self._handle = None
        try:
            self._unlock_handle(handle)
        except OSError:
            pass
        finally:
            os.close(handle)

    def __del__(self) -> None:  # pragma: no cover - defensive cleanup
        try:
            self.release()
        except Exception:
            pass

    def _build_payload(self) -> bytes:
        return json.dumps(
            {
                "lock_format": 2,
                "pid": os.getpid(),
                "acquired_at": self._clock().isoformat(),
                "process_start_token": _process_start_token(os.getpid()),
            }
        ).encode("utf-8")

    def _read_previous_payload(self, handle: int) -> dict | None:
        try:
            size = os.fstat(handle).st_size
            if size <= 0:
                return None
            os.lseek(handle, 0, os.SEEK_SET)
            raw = os.read(handle, min(size, _LOCK_READ_LIMIT))
            payload = json.loads(raw.decode("utf-8").lstrip("\n"))
        except (OSError, UnicodeDecodeError, ValueError, TypeError):
            return None
        return payload if isinstance(payload, dict) else None

    def _verify_previous_owner(self, payload: dict | None) -> bool:
        """Return True only when a previous owner is verified not running."""

        if payload is None:
            return False
        pid = payload.get("pid")
        if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
            return False
        recorded_token = payload.get("process_start_token")
        token = recorded_token if isinstance(recorded_token, str) else None
        alive, _current, verified, reused = _process_identity(pid, token)

        if not alive:
            return True
        if pid == os.getpid() and verified is True:
            # Re-acquisition by the same process after a graceful release.
            return False
        if reused:
            reason = (
                "The recorded PID is now used by a different process "
                "(PID reuse was detected)."
            )
        elif verified is None:
            reason = (
                "The recorded process identity cannot be verified because no "
                "start token is available."
            )
        else:
            reason = "The recorded process is still running."
        raise StorageConfigurationError(
            f"The storage lock file names live PID {pid}, but this process does "
            f"not hold the operating-system lock. {reason} Refusing to take "
            "ownership. Verify the process and remove the lock file only after "
            "confirming it is stale."
        )

    @staticmethod
    def _write_all(handle: int, data: bytes) -> None:
        view = memoryview(data)
        while view:
            written = os.write(handle, view)
            if written <= 0:
                raise OSError("The storage lock payload could not be written.")
            view = view[written:]

    @staticmethod
    def _lock_handle(handle: int) -> None:
        if os.name == "nt":  # pragma: no cover - exercised on Windows
            import msvcrt

            msvcrt.locking(handle, msvcrt.LK_NBLCK, 1)
        else:  # pragma: no cover - POSIX
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)

    @staticmethod
    def _unlock_handle(handle: int) -> None:
        if os.name == "nt":  # pragma: no cover - exercised on Windows
            import msvcrt

            os.lseek(handle, 0, os.SEEK_SET)
            msvcrt.locking(handle, msvcrt.LK_UNLCK, 1)
        else:  # pragma: no cover - POSIX
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_UN)
