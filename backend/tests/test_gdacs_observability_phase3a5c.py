"""GDACS parse-error observability (Phase 3A.5C).

Every document here is synthetic and served through ``FakeHttpClient``; no test
performs network access. The module verifies that the underlying
``ElementTree.ParseError`` reason survives the adapter, the ingestion summary,
source health, and the refresh job payload without exposing response content.
"""

from __future__ import annotations

from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from app.core.database import Database
from app.core.models import Base
from app.ingestion.errors import ProviderFetchError, ProviderParseError
from app.ingestion.http import HttpResponse
from app.ingestion.providers.gdacs import (
    GdacsAdapter,
    _parse_failure_detail,
)
from app.ingestion.refresh import RefreshService
from app.ingestion.service import IngestionService
from app.sources.schemas import SourceErrorCategory
from tests.ingestion_reliability_support import build_service
from tests.phase1b_support import (
    NOW,
    FakeHttpClient,
    gdacs_item,
    gdacs_rss,
    http_response,
)


GDACS_URL = "https://provider.test/gdacs"
PREFIX = "GDACS RSS document could not be parsed"
NO_CHANNEL = "GDACS RSS document has no channel"
BODY_MARKER = "RESQNET_BODY_MARKER_5C"

MALFORMED_BODIES = {
    "empty": (b"", "no element found"),
    "whitespace_only": (b"   \n\t", "no element found"),
    "undefined_entity": (
        b'<?xml version="1.0"?><rss><channel><description>'
        b"flood &nbsp; warning</description></channel></rss>",
        "undefined entity",
    ),
    "bare_ampersand": (
        b'<?xml version="1.0"?><rss><channel><description>'
        b"flood & warning</description></channel></rss>",
        "not well-formed",
    ),
    "truncated": (b'<?xml version="1.0"?><rss><channel><item>', "no element found"),
    "encoding_declaration_mismatch": (
        '<?xml version="1.0" encoding="UTF-8"?><rss/>'.encode("utf-16"),
        "encoding specified in XML declaration is incorrect",
    ),
    "leading_whitespace": (
        b'\n <?xml version="1.0"?><rss/>',
        "XML or text declaration not at start of entity",
    ),
}


def _adapter() -> GdacsAdapter:
    return GdacsAdapter(feed_url=GDACS_URL)


def _malformed_body_with_marker() -> bytes:
    return (
        b'<?xml version="1.0"?><rss><channel><title>'
        + BODY_MARKER.encode("utf-8")
        + b" & raw</title></channel></rss>"
    )


# --------------------------------------------------------------------------
# Adapter-level observability
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("body", "reason"),
    MALFORMED_BODIES.values(),
    ids=MALFORMED_BODIES.keys(),
)
def test_parse_error_detail_preserves_reason_and_position(
    body: bytes, reason: str
) -> None:
    with pytest.raises(ProviderParseError) as raised:
        _adapter().parse(http_response(body, url=GDACS_URL))

    error = raised.value
    assert error.category is SourceErrorCategory.invalid_response
    assert error.detail.startswith(PREFIX)
    assert reason in error.detail
    assert "line " in error.detail
    assert "column " in error.detail
    assert len(error.detail) <= 200
    assert isinstance(error.__cause__, ET.ParseError)


def test_valid_rss_with_misleading_content_type_parses_unchanged() -> None:
    body = gdacs_rss([gdacs_item(event_id="601")])
    response = HttpResponse(
        url=GDACS_URL,
        status_code=200,
        content=body.encode("utf-8"),
        headers={"content-type": "text/html; charset=utf-8"},
        retrieved_at=NOW,
    )

    batch = _adapter().parse(response)

    assert batch.received == 1
    assert [event.external_event_id for event in batch.events] == ["FL601"]


def test_well_formed_non_rss_keeps_the_distinct_no_channel_detail() -> None:
    with pytest.raises(ProviderParseError) as raised:
        _adapter().parse(
            http_response(b"<html><body>maintenance</body></html>", url=GDACS_URL)
        )

    assert raised.value.category is SourceErrorCategory.invalid_response
    assert raised.value.detail == NO_CHANNEL
    assert "could not be parsed" not in raised.value.detail


def test_error_detail_never_contains_provider_body_content() -> None:
    with pytest.raises(ProviderParseError) as raised:
        _adapter().parse(http_response(_malformed_body_with_marker(), url=GDACS_URL))

    detail = raised.value.detail
    assert "not well-formed" in detail
    assert BODY_MARKER not in detail
    for fragment in ("<", ">", "&", "/", "?", "=", "http"):
        assert fragment not in detail


def test_detail_is_bounded_and_drops_out_of_vocabulary_characters() -> None:
    detail = _parse_failure_detail(
        ET.ParseError("<script>https://example.test/?token=abc&x=1 " + "R" * 500)
    )

    assert len(detail) == 200
    assert detail.startswith(PREFIX)
    for fragment in ("<", ">", "/", "?", "&", "=", "token=abc", "https://"):
        assert fragment not in detail


# --------------------------------------------------------------------------
# Propagation through the ingestion service
# --------------------------------------------------------------------------


def test_service_summary_and_source_health_keep_the_parser_reason(client) -> None:
    body = MALFORMED_BODIES["truncated"][0]
    service = build_service(client.app.state.database, gdacs=body)

    summary = service.run("gdacs")

    assert summary.status == "failed"
    assert summary.error_category == "invalid_response"
    assert summary.received == 0
    assert summary.error_detail.startswith(PREFIX)
    assert "no element found" in summary.error_detail
    assert "line " in summary.error_detail
    assert "column " in summary.error_detail
    assert len(summary.error_detail) <= 200

    source = client.get("/api/v1/sources/gdacs").json()["data"]
    assert source["last_error_category"] == "invalid_response"
    assert source["freshness"] == "unavailable"
    assert client.get("/api/v1/events").json()["meta"]["total"] == 0


def test_service_summary_does_not_leak_body_marker(client) -> None:
    service = build_service(
        client.app.state.database, gdacs=_malformed_body_with_marker()
    )

    summary = service.run("gdacs")

    assert summary.status == "failed"
    assert BODY_MARKER not in (summary.error_detail or "")
    assert "not well-formed" in (summary.error_detail or "")


# --------------------------------------------------------------------------
# Propagation through a refresh job
# --------------------------------------------------------------------------


class RecordingExecutor:
    """Collects submitted work so the test decides when a job runs."""

    def __init__(self) -> None:
        self.calls: list[tuple[object, tuple, dict]] = []

    def submit(self, fn, /, *args, **kwargs):
        self.calls.append((fn, args, kwargs))
        return None

    def run_next(self) -> None:
        fn, args, kwargs = self.calls.pop(0)
        fn(*args, **kwargs)  # type: ignore[operator]


@pytest.fixture
def database(tmp_path: Path) -> Database:
    db = Database("sqlite:///" + (tmp_path / "gdacs-observability.db").as_posix())
    Base.metadata.create_all(db.engine)
    return db


def _refresh_service(
    database: Database,
    body: bytes,
    executor: RecordingExecutor,
) -> RefreshService:
    def factory() -> IngestionService:
        return IngestionService(
            database,
            http_client=FakeHttpClient(
                {GDACS_URL: http_response(body, url=GDACS_URL)}
            ),
            adapters=[GdacsAdapter(feed_url=GDACS_URL)],
            now_factory=lambda: NOW,
        )

    return RefreshService(
        database,
        ingestion_factory=factory,
        provider_ids=("gdacs",),
        cooldown_seconds=0,
        now_factory=lambda: NOW,
        executor=executor,
    )


def test_refresh_job_provider_summary_keeps_the_parser_reason(
    database: Database,
) -> None:
    executor = RecordingExecutor()
    service = _refresh_service(
        database, MALFORMED_BODIES["undefined_entity"][0], executor
    )

    queued = service.start()
    executor.run_next()
    job = service.get(queued["id"])

    assert job["status"] == "failed"
    provider = job["providers"][0]
    assert provider["provider_id"] == "gdacs"
    assert provider["status"] == "failed"
    assert provider["error_category"] == "invalid_response"
    assert provider["error_detail"].startswith(PREFIX)
    assert "undefined entity" in provider["error_detail"]
    assert "line " in provider["error_detail"]
    assert "column " in provider["error_detail"]
    assert len(provider["error_detail"]) <= 200


def test_refresh_job_does_not_persist_body_content(database: Database) -> None:
    executor = RecordingExecutor()
    service = _refresh_service(database, _malformed_body_with_marker(), executor)

    queued = service.start()
    executor.run_next()
    job = service.get(queued["id"])

    detail = job["providers"][0]["error_detail"]
    assert "not well-formed" in detail
    assert BODY_MARKER not in detail
    for fragment in ("<", ">", "&", "/", "?", "=", "http"):
        assert fragment not in detail


def test_html_anti_bot_with_html_content_type_fails_as_unavailable_without_leaks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_if_called(*_args, **_kwargs):
        raise AssertionError("ElementTree.fromstring must not parse HTML interstitials")

    monkeypatch.setattr(ET, "fromstring", fail_if_called)
    html_page = (
        f"<!DOCTYPE html>\r\n<html><head><script>var tok='{BODY_MARKER}';</script></head>"
        "<body>Checking your browser...</body></html>"
    )
    response = HttpResponse(
        url=GDACS_URL,
        status_code=200,
        content=html_page.encode("utf-8"),
        headers={"content-type": "text/html"},
        retrieved_at=NOW,
    )

    with pytest.raises(ProviderParseError) as raised:
        _adapter().parse(response)

    assert raised.value.category is SourceErrorCategory.unavailable
    assert "HTML" in raised.value.detail
    assert BODY_MARKER not in raised.value.detail
    assert "<script>" not in raised.value.detail


def test_html_challenge_with_misleading_xml_content_type_fails_before_xml_parse(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_if_called(*_args, **_kwargs):
        raise AssertionError("ElementTree.fromstring must not parse HTML documents")

    monkeypatch.setattr(ET, "fromstring", fail_if_called)
    for body in (
        f"<!doctype html><html><body>{BODY_MARKER}</body></html>",
        f"<html><head><meta http-equiv='CacheControl'/><script>{BODY_MARKER}</script></head></html>",
    ):
        with pytest.raises(ProviderParseError) as raised:
            _adapter().parse(http_response(body, url=GDACS_URL))

        assert raised.value.category is SourceErrorCategory.unavailable
        assert BODY_MARKER not in raised.value.detail


@pytest.mark.parametrize(
    ("status_code", "expected_category"),
    [
        (403, SourceErrorCategory.unauthorized),
        (429, SourceErrorCategory.rate_limited),
        (503, SourceErrorCategory.unavailable),
    ],
)
def test_non_2xx_response_passed_to_gdacs_parse_raises_fetch_error(
    status_code: int, expected_category: SourceErrorCategory
) -> None:
    response = HttpResponse(
        url=GDACS_URL,
        status_code=status_code,
        content=b"<!DOCTYPE html><html><body>blocked</body></html>",
        headers={"content-type": "text/html"},
        retrieved_at=NOW,
    )
    with pytest.raises(ProviderFetchError) as raised:
        _adapter().parse(response)
    assert raised.value.category is expected_category
