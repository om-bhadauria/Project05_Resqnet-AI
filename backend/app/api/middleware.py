from __future__ import annotations

from collections import OrderedDict, deque
import logging
import math
import re
from threading import Lock
import time
from uuid import uuid4

from fastapi.responses import JSONResponse
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import Settings


AUTH_LOGIN_PATH = "/api/v1/auth/login"
INCIDENT_CREATE_PATH = "/api/v1/incidents"
INCIDENT_EVIDENCE_PATTERN = re.compile(r"^/api/v1/incidents/[^/]+/evidence/?$")
WEATHER_CONTEXT_PATH = "/api/v1/weather/context"
FLOOD_ASSESS_PATH = "/api/v1/flood/assess"
REFRESH_TRIGGER_PATH = "/api/v1/ingestion/refresh"
SATELLITE_DISCOVERY_PATH = "/api/v1/satellite/discovery"
ROUTING_CALCULATE_PATH = "/api/v1/routing/calculate"


def _request_id(scope: Scope) -> str:
    state = scope.get("state") or {}
    request_id = state.get("request_id")
    return request_id if isinstance(request_id, str) and request_id else str(uuid4())


def _error_response(
    scope: Scope,
    status_code: int,
    code: str,
    message: str,
    retry_after_seconds: int | None = None,
    details: list[dict[str, str]] | None = None,
) -> JSONResponse:
    headers = {"Retry-After": str(retry_after_seconds)} if retry_after_seconds is not None else None
    return JSONResponse(
        status_code=status_code,
        headers=headers,
        content={
            "error": {"code": code, "message": message, "details": details},
            "meta": {"request_id": _request_id(scope)},
        },
    )


class SlidingWindowRateLimiter:
    """In-memory fixed-capacity sliding-window limiter.

    State is per process. Behind multiple workers or a reverse proxy the
    effective limit is per worker and the client address may be the proxy
    unless proxy header handling is configured at the server layer.
    """

    def __init__(self, window_seconds: int, max_clients: int) -> None:
        self._window_seconds = window_seconds
        self._max_clients = max_clients
        self._hits: OrderedDict[tuple[str, str], deque[float]] = OrderedDict()
        self._lock = Lock()

    def check(self, client_id: str, bucket: str, limit: int, now: float) -> tuple[bool, int]:
        key = (client_id, bucket)
        with self._lock:
            hits = self._hits.get(key)
            if hits is None:
                hits = deque()
                self._hits[key] = hits
            else:
                self._hits.move_to_end(key)

            cutoff = now - self._window_seconds
            while hits and hits[0] <= cutoff:
                hits.popleft()

            if len(hits) >= limit:
                retry_after = max(1, math.ceil(hits[0] + self._window_seconds - now))
                return False, retry_after

            hits.append(now)
            while len(self._hits) > self._max_clients:
                self._hits.popitem(last=False)
            return True, 0


def _rate_limit_bucket(method: str, path: str, settings: Settings) -> tuple[str, int]:
    if path == AUTH_LOGIN_PATH:
        return "auth", settings.rate_limit_auth_requests
    if method == "POST" and path.rstrip("/") == INCIDENT_CREATE_PATH:
        return "incident_create", settings.rate_limit_incident_create_requests
    if method == "POST" and INCIDENT_EVIDENCE_PATTERN.match(path):
        return "incident_evidence", settings.rate_limit_incident_evidence_requests
    if path == WEATHER_CONTEXT_PATH:
        return "weather", settings.rate_limit_weather_requests
    if path.rstrip("/") == FLOOD_ASSESS_PATH:
        return "flood_assess", settings.rate_limit_flood_assess_requests
    if method == "POST" and path.rstrip("/") == REFRESH_TRIGGER_PATH:
        return "refresh", settings.rate_limit_refresh_requests
    if method == "GET" and (
        path.rstrip("/") == REFRESH_TRIGGER_PATH
        or path.startswith(f"{REFRESH_TRIGGER_PATH}/")
    ):
        return "refresh_read", settings.rate_limit_refresh_read_requests
    if method == "POST" and path.rstrip("/") == SATELLITE_DISCOVERY_PATH:
        return "satellite", settings.rate_limit_satellite_requests
    if method == "POST" and path.rstrip("/") == ROUTING_CALCULATE_PATH:
        return "routing_calculate", settings.rate_limit_routing_requests
    return "default", settings.rate_limit_default_requests


class RateLimitMiddleware:
    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self._settings = settings
        self._enabled = settings.rate_limit_enabled
        self._limiter = SlidingWindowRateLimiter(
            window_seconds=settings.rate_limit_window_seconds,
            max_clients=settings.rate_limit_max_clients,
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not self._enabled:
            await self.app(scope, receive, send)
            return

        method = scope.get("method", "GET").upper()
        if method == "OPTIONS":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        bucket, limit = _rate_limit_bucket(method, path, self._settings)
        client = scope.get("client")
        client_id = client[0] if client else "unknown"
        allowed, retry_after = self._limiter.check(client_id, bucket, limit, time.monotonic())
        if allowed:
            await self.app(scope, receive, send)
            return

        response = _error_response(
            scope,
            429,
            "rate_limited",
            "Too many requests. Please retry after the indicated delay.",
            retry_after_seconds=retry_after,
            details=[{"field": "retry_after_seconds", "reason": str(retry_after)}],
        )
        await response(scope, receive, send)


class RequestBodyLimitMiddleware:
    """Reject request bodies above a byte cap before routing.

    The body is buffered up to the cap because FastAPI converts unexpected
    exceptions raised while reading the body into a generic 400. JSON requests
    use the small API cap; the citizen evidence upload route gets a larger,
    separately configured cap because it carries one image. Both are bounded,
    so buffering stays acceptable for this phase.
    """

    def __init__(
        self,
        app: ASGIApp,
        max_bytes: int,
        *,
        upload_max_bytes: int | None = None,
        refresh_max_bytes: int | None = None,
    ) -> None:
        self.app = app
        self._max_bytes = max_bytes
        self._upload_max_bytes = max(max_bytes, upload_max_bytes or max_bytes)
        self._refresh_max_bytes = min(max_bytes, refresh_max_bytes or max_bytes)

    def _limit_for(self, scope: Scope) -> int:
        if scope.get("method", "").upper() != "POST":
            return self._max_bytes
        path = scope.get("path", "")
        if INCIDENT_EVIDENCE_PATTERN.match(path):
            return self._upload_max_bytes
        if path.rstrip("/") == REFRESH_TRIGGER_PATH:
            return self._refresh_max_bytes
        return self._max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        limit = self._limit_for(scope)
        content_length = Headers(scope=scope).get("content-length")
        if content_length is not None:
            try:
                declared_length = int(content_length)
            except ValueError:
                declared_length = -1
            if declared_length < 0:
                response = _error_response(
                    scope,
                    400,
                    "invalid_request",
                    "The Content-Length header is not valid.",
                )
                await response(scope, receive, send)
                return
            if declared_length > limit:
                await self._reject(scope, receive, send, limit)
                return

        messages, received = await self._read_body(receive, limit)
        if received > limit:
            await self._reject(scope, receive, send, limit)
            return

        index = 0

        async def replay_receive() -> Message:
            nonlocal index
            if index < len(messages):
                message = messages[index]
                index += 1
                return message
            return await receive()

        await self.app(scope, replay_receive, send)

    async def _read_body(
        self, receive: Receive, limit: int
    ) -> tuple[list[Message], int]:
        messages: list[Message] = []
        received = 0
        while True:
            message = await receive()
            messages.append(message)
            if message["type"] != "http.request":
                break
            received += len(message.get("body", b""))
            if received > limit or not message.get("more_body", False):
                break
        return messages, received

    async def _reject(
        self, scope: Scope, receive: Receive, send: Send, limit: int
    ) -> None:
        response = _error_response(
            scope,
            413,
            "request_too_large",
            "The request body exceeds the configured size limit.",
            details=[{"field": "body", "reason": f"Maximum {limit} bytes."}],
        )
        await response(scope, receive, send)


class StructuredServerErrorMiddleware:
    """Convert unhandled HTTP exceptions into the project error envelope.

    Runs inside the request-id and CORS middleware so the response carries both
    headers. Error logs include only the exception type, method, path, and
    request identifier; full tracebacks are emitted at DEBUG. Request bodies,
    headers, credentials, and query strings are never logged.
    """

    def __init__(self, app: ASGIApp, logger: logging.Logger) -> None:
        self.app = app
        self._logger = logger

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = _request_id(scope)
        response_started = False

        async def tracked_send(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, receive, tracked_send)
        except Exception as exc:
            self._logger.error(
                "Unhandled %s for %s %s (request_id=%s)",
                type(exc).__name__,
                scope.get("method", "GET"),
                scope.get("path", ""),
                request_id,
            )
            self._logger.debug(
                "Unhandled error detail (request_id=%s)",
                request_id,
                exc_info=True,
            )
            if response_started:
                raise
            response = _error_response(
                scope,
                500,
                "internal_error",
                "An unexpected server error occurred.",
            )
            await response(scope, receive, send)
