"""Owner-scoped incident photo evidence.

Every test uses a temporary database and a temporary storage root. The
configured project storage root is never inspected or written.
"""

from __future__ import annotations

import base64
from dataclasses import replace
from pathlib import Path
import struct
import zlib

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.models import (
    AuditEventModel,
    Base,
    IncidentEvidenceModel,
)
from app.incidents.evidence import evidence_relative_path
from app.main import create_app
from app.storage.errors import UnsafeStoragePathError
from tests.conftest import DEMO_PASSWORD, settings_for
from tests.test_incidents_mine import (
    OTHER_EMAIL,
    SECOND_EMAIL,
    add_citizens,
)
from tests.test_operational_foundation import (
    login,
    submit_operational_report,
)

# A real 1x1 JPEG. The validator reads dimensions from the frame header.
JPEG_1X1 = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0a"
    "HBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIy"
    "MjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAABAAEDASIA"
    "AhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQA"
    "AAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3"
    "ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWm"
    "p6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEA"
    "AwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSEx"
    "BhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElK"
    "U1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3"
    "uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwD3+iii"
    "gD//2Q=="
)


def png_chunk(kind: bytes, payload: bytes) -> bytes:
    crc = zlib.crc32(kind + payload) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", crc)


def png_1x1() -> bytes:
    header = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    pixels = zlib.compress(b"\x00\x00\x00\x00")
    return (
        b"\x89PNG\r\n\x1a\n"
        + png_chunk(b"IHDR", header)
        + png_chunk(b"IDAT", pixels)
        + png_chunk(b"IEND", b"")
    )


def jpeg_segment(marker: int, payload: bytes) -> bytes:
    return bytes((0xFF, marker)) + struct.pack(">H", len(payload) + 2) + payload


@pytest.fixture
def evidence_client(tmp_path: Path):
    settings = replace(
        settings_for(tmp_path / "evidence-test.db"),
        rate_limit_enabled=False,
    )
    app = create_app(settings)
    Base.metadata.create_all(app.state.database.engine)
    with TestClient(app) as client:
        # Provision the layout only inside the temporary root.
        app.state.storage_service.ensure_layout()
        yield client


def stored_files(client: TestClient) -> list[Path]:
    root = client.app.state.storage_service.root / "evidence"
    return sorted(path for path in root.rglob("*") if path.is_file())


def evidence_rows(client: TestClient) -> list[IncidentEvidenceModel]:
    with client.app.state.database.session() as session:
        return list(session.scalars(select(IncidentEvidenceModel)).all())


def upload(
    client: TestClient,
    headers: dict[str, str],
    incident_id: str,
    data: bytes,
    content_type: str = "image/jpeg",
    **extra_headers: str,
):
    return client.post(
        f"/api/v1/incidents/{incident_id}/evidence",
        headers={**headers, "Content-Type": content_type, **extra_headers},
        content=data,
    )


def test_evidence_upload_requires_an_authenticated_citizen(
    evidence_client: TestClient,
) -> None:
    response = evidence_client.post(
        "/api/v1/incidents/00000000-0000-4000-8000-000000000001/evidence",
        content=JPEG_1X1,
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


def test_valid_upload_is_stored_and_readable_by_its_owner(
    evidence_client: TestClient,
) -> None:
    citizen = login(evidence_client, "citizen@demo.resqnet.local", DEMO_PASSWORD)
    incident = submit_operational_report(
        evidence_client,
        citizen,
        description="Evidence upload report beside the west crossing.",
        location_text="Evidence west crossing",
    )

    created = upload(evidence_client, citizen, incident["id"], JPEG_1X1)
    assert created.status_code == 201, created.text
    evidence = created.json()["data"]
    assert evidence["incident_id"] == incident["id"]
    assert evidence["media_type"] == "image/jpeg"
    assert evidence["byte_size"] == len(JPEG_1X1)
    assert evidence["content_url"] == (
        f"/api/v1/incidents/{incident['id']}/evidence/{evidence['id']}/content"
    )
    # No filesystem path or user filename is exposed.
    assert str(evidence_client.app.state.storage_service.root) not in created.text
    assert "storage_locator" not in evidence

    listed = evidence_client.get(
        f"/api/v1/incidents/{incident['id']}/evidence", headers=citizen
    )
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["data"]] == [evidence["id"]]

    content = evidence_client.get(evidence["content_url"], headers=citizen)
    assert content.status_code == 200
    assert content.content == JPEG_1X1
    assert content.headers["content-type"] == "image/jpeg"
    assert content.headers["cache-control"] == "private, no-store"
    assert content.headers["x-content-type-options"] == "nosniff"

    path = evidence_client.app.state.storage_service.resolve(
        next(iter(stored_files(evidence_client))).relative_to(
            evidence_client.app.state.storage_service.root
        ).as_posix()
    )
    assert path.is_file()

    with evidence_client.app.state.database.session() as session:
        actions = session.scalars(
            select(AuditEventModel.action).where(
                AuditEventModel.entity_id == incident["id"]
            )
        ).all()
    assert "incident.evidence_uploaded" in actions


def test_png_content_is_detected_from_bytes(evidence_client: TestClient) -> None:
    citizen = login(evidence_client, "citizen@demo.resqnet.local", DEMO_PASSWORD)
    incident = submit_operational_report(
        evidence_client,
        citizen,
        description="PNG evidence report near the north embankment.",
        location_text="PNG north embankment",
    )
    created = upload(
        evidence_client,
        citizen,
        incident["id"],
        png_1x1(),
        content_type="application/octet-stream",
    )
    assert created.status_code == 201, created.text
    assert created.json()["data"]["media_type"] == "image/png"


def test_jpeg_exif_iptc_and_comment_metadata_are_removed(
    evidence_client: TestClient,
) -> None:
    citizen = login(evidence_client, "citizen@demo.resqnet.local", DEMO_PASSWORD)
    incident = submit_operational_report(
        evidence_client,
        citizen,
        description="Metadata privacy report near the clinic.",
        location_text="Metadata clinic",
    )
    exif = b"Exif\x00\x00II*\x00\x08\x00\x00\x00GPSLatitudeRef"
    iptc = b"Photoshop 3.0\x00" + b"8BIM" + b"private home address"
    with_metadata = (
        JPEG_1X1[:2]
        + jpeg_segment(0xE1, exif)
        + jpeg_segment(0xE1, b"http://ns.adobe.com/xap/1.0/\x00<x:xmpmeta/>")
        + jpeg_segment(0xED, iptc)
        + jpeg_segment(0xFE, b"captured at private home")
        + JPEG_1X1[2:]
    )

    created = upload(evidence_client, citizen, incident["id"], with_metadata)
    assert created.status_code == 201, created.text
    assert created.json()["data"]["byte_size"] == len(JPEG_1X1)

    content = evidence_client.get(created.json()["data"]["content_url"], headers=citizen)
    assert content.status_code == 200
    assert content.content == JPEG_1X1
    assert b"Exif" not in content.content
    assert b"private home" not in content.content

    stored = stored_files(evidence_client)[0].read_bytes()
    assert stored == JPEG_1X1


def test_png_text_exif_and_time_chunks_are_removed(
    evidence_client: TestClient,
) -> None:
    citizen = login(evidence_client, "citizen@demo.resqnet.local", DEMO_PASSWORD)
    incident = submit_operational_report(
        evidence_client,
        citizen,
        description="PNG metadata privacy report at the ferry dock.",
        location_text="Metadata ferry dock",
    )
    base = png_1x1()
    header_end = 8 + 12 + 13
    with_metadata = (
        base[:header_end]
        + png_chunk(b"tEXt", b"Author\x00Private Person")
        + png_chunk(b"eXIf", b"II*\x00" + b"\x00" * 16)
        + png_chunk(b"tIME", struct.pack(">HBBBBB", 2026, 11, 2, 22, 0, 0))
        + base[header_end:]
    )

    created = upload(
        evidence_client,
        citizen,
        incident["id"],
        with_metadata,
        content_type="image/png",
    )
    assert created.status_code == 201, created.text
    assert created.json()["data"]["byte_size"] == len(base)

    content = evidence_client.get(created.json()["data"]["content_url"], headers=citizen)
    assert content.status_code == 200
    assert content.content == base
    assert b"Private Person" not in content.content

    stored = stored_files(evidence_client)[0].read_bytes()
    assert stored == base


def test_invalid_and_mismatched_content_is_rejected(
    evidence_client: TestClient,
) -> None:
    citizen = login(evidence_client, "citizen@demo.resqnet.local", DEMO_PASSWORD)
    incident = submit_operational_report(
        evidence_client,
        citizen,
        description="Invalid evidence report at the east underpass.",
        location_text="Invalid east underpass",
    )

    not_an_image = upload(
        evidence_client,
        citizen,
        incident["id"],
        b"this is not an image" * 20,
    )
    assert not_an_image.status_code == 422
    assert not_an_image.json()["error"]["code"] == "evidence_invalid"

    mismatch = upload(
        evidence_client,
        citizen,
        incident["id"],
        png_1x1(),
        content_type="image/jpeg",
    )
    assert mismatch.status_code == 422
    assert mismatch.json()["error"]["code"] == "evidence_invalid"

    unsupported = upload(
        evidence_client,
        citizen,
        incident["id"],
        b"GIF89a" + b"\x00" * 32,
        content_type="image/gif",
    )
    assert unsupported.status_code == 422
    assert unsupported.json()["error"]["code"] == "evidence_invalid"

    empty = upload(evidence_client, citizen, incident["id"], b"")
    assert empty.status_code == 422
    assert empty.json()["error"]["code"] == "evidence_invalid"

    assert stored_files(evidence_client) == []
    assert evidence_rows(evidence_client) == []


def test_oversized_image_is_rejected_without_a_record(tmp_path: Path) -> None:
    (tmp_path / "small").mkdir()
    settings = replace(
        settings_for(tmp_path / "small" / "evidence.db"),
        rate_limit_enabled=False,
        incident_evidence_max_bytes=2048,
    )
    app = create_app(settings)
    Base.metadata.create_all(app.state.database.engine)
    with TestClient(app) as client:
        app.state.storage_service.ensure_layout()
        citizen = login(client, "citizen@demo.resqnet.local", DEMO_PASSWORD)
        incident = submit_operational_report(
            client,
            citizen,
            description="Oversized evidence report at the south gate.",
            location_text="Oversized south gate",
        )
        response = upload(client, citizen, incident["id"], b"\xff\xd8" + b"x" * 4096)
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "evidence_too_large"
        assert list((app.state.storage_service.root / "evidence").rglob("*")) == []


def test_evidence_body_limit_uses_the_upload_cap(tmp_path: Path) -> None:
    (tmp_path / "chunked").mkdir()
    settings = replace(
        settings_for(tmp_path / "chunked" / "evidence.db"),
        rate_limit_enabled=False,
        max_request_bytes=300,
        incident_evidence_max_bytes=512,
    )
    app = create_app(settings)
    Base.metadata.create_all(app.state.database.engine)
    with TestClient(app) as client:
        app.state.storage_service.ensure_layout()
        citizen = login(client, "citizen@demo.resqnet.local", DEMO_PASSWORD)
        incident = submit_operational_report(
            client,
            citizen,
            description="Body limit report at the river path.",
            location_text="Body limit river path",
        )
        response = upload(client, citizen, incident["id"], JPEG_1X1)
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "request_too_large"


def test_another_citizen_cannot_upload_list_or_read_evidence(
    evidence_client: TestClient,
) -> None:
    add_citizens(evidence_client)
    owner = login(evidence_client, "citizen@demo.resqnet.local", DEMO_PASSWORD)
    same_org = login(evidence_client, SECOND_EMAIL, DEMO_PASSWORD)
    other_org = login(evidence_client, OTHER_EMAIL, DEMO_PASSWORD)

    incident = submit_operational_report(
        evidence_client,
        owner,
        description="Ownership evidence report at the market lane.",
        location_text="Ownership market lane",
    )
    created = upload(evidence_client, owner, incident["id"], JPEG_1X1)
    assert created.status_code == 201
    evidence_id = created.json()["data"]["id"]

    for headers in (same_org, other_org):
        denied_upload = upload(evidence_client, headers, incident["id"], JPEG_1X1)
        assert denied_upload.status_code == 404
        denied_list = evidence_client.get(
            f"/api/v1/incidents/{incident['id']}/evidence", headers=headers
        )
        assert denied_list.status_code == 404
        denied_content = evidence_client.get(
            f"/api/v1/incidents/{incident['id']}/evidence/{evidence_id}/content",
            headers=headers,
        )
        assert denied_content.status_code == 404

    verifier = login(evidence_client, "verifier@demo.resqnet.local", DEMO_PASSWORD)
    forbidden = evidence_client.get(
        f"/api/v1/incidents/{incident['id']}/evidence", headers=verifier
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["error"]["code"] == "forbidden"


def test_unowned_and_unknown_incidents_are_not_distinguishable(
    evidence_client: TestClient,
) -> None:
    citizen = login(evidence_client, "citizen@demo.resqnet.local", DEMO_PASSWORD)
    seeded = "10000000-0000-4000-8000-000000000001"
    unknown = "00000000-0000-4000-8000-000000000099"

    for incident_id in (seeded, unknown):
        response = upload(evidence_client, citizen, incident_id, JPEG_1X1)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"


def test_path_traversal_text_never_reaches_the_stored_path(
    evidence_client: TestClient,
) -> None:
    citizen = login(evidence_client, "citizen@demo.resqnet.local", DEMO_PASSWORD)
    incident = submit_operational_report(
        evidence_client,
        citizen,
        description="Filename safety report beside the old bridge.",
        location_text="Filename safety old bridge",
    )
    created = upload(
        evidence_client,
        citizen,
        incident["id"],
        JPEG_1X1,
        **{
            "Content-Disposition": 'attachment; filename="../../evil.jpg"',
            "X-Filename": "../../evil.jpg",
        },
    )
    assert created.status_code == 201
    files = stored_files(evidence_client)
    assert len(files) == 1
    relative = files[0].relative_to(evidence_client.app.state.storage_service.root)
    assert ".." not in relative.parts
    assert relative.parts[0] == "evidence"
    assert files[0].name.endswith(".jpg")

    with pytest.raises(UnsafeStoragePathError):
        evidence_relative_path("../../escape", "../other", ".jpg")


def test_a_second_upload_returns_the_existing_evidence_without_a_duplicate(
    evidence_client: TestClient,
) -> None:
    citizen = login(evidence_client, "citizen@demo.resqnet.local", DEMO_PASSWORD)
    incident = submit_operational_report(
        evidence_client,
        citizen,
        description="Duplicate evidence report at the tram stop.",
        location_text="Duplicate tram stop",
    )
    first = upload(evidence_client, citizen, incident["id"], JPEG_1X1)
    assert first.status_code == 201
    second = upload(evidence_client, citizen, incident["id"], JPEG_1X1)
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "evidence_exists"
    assert second.json()["error"]["details"][0]["reason"] == first.json()["data"]["id"]
    assert len(evidence_rows(evidence_client)) == 1
    assert len(stored_files(evidence_client)) == 1


def test_a_failed_record_removes_the_new_file(
    evidence_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.incidents.evidence import SqlAlchemyIncidentEvidenceRepository

    citizen = login(evidence_client, "citizen@demo.resqnet.local", DEMO_PASSWORD)
    incident = submit_operational_report(
        evidence_client,
        citizen,
        description="Cleanup evidence report at the sports field.",
        location_text="Cleanup sports field",
    )

    def explode(self, incident, user, pending):  # noqa: ANN001
        raise RuntimeError("simulated database failure")

    monkeypatch.setattr(SqlAlchemyIncidentEvidenceRepository, "add", explode)
    response = upload(evidence_client, citizen, incident["id"], JPEG_1X1)
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"

    assert evidence_rows(evidence_client) == []
    assert stored_files(evidence_client) == []


def test_missing_file_on_disk_is_a_safe_not_found(
    evidence_client: TestClient,
) -> None:
    citizen = login(evidence_client, "citizen@demo.resqnet.local", DEMO_PASSWORD)
    incident = submit_operational_report(
        evidence_client,
        citizen,
        description="Missing file report at the bus depot.",
        location_text="Missing file bus depot",
    )
    created = upload(evidence_client, citizen, incident["id"], JPEG_1X1)
    assert created.status_code == 201
    stored_files(evidence_client)[0].unlink()

    response = evidence_client.get(created.json()["data"]["content_url"], headers=citizen)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_evidence_does_not_change_incident_submission_or_verification(
    evidence_client: TestClient,
) -> None:
    citizen = login(evidence_client, "citizen@demo.resqnet.local", DEMO_PASSWORD)
    verifier = login(evidence_client, "verifier@demo.resqnet.local", DEMO_PASSWORD)
    incident = submit_operational_report(
        evidence_client,
        citizen,
        description="Verification regression report at the hospital road.",
        location_text="Verification hospital road",
    )
    assert upload(evidence_client, citizen, incident["id"], JPEG_1X1).status_code == 201

    started = evidence_client.post(
        f"/api/v1/incidents/{incident['id']}/verification",
        headers=verifier,
        json={"status": "under_review", "reason": "Photo evidence review."},
    )
    assert started.status_code == 200
    corroborated = evidence_client.post(
        f"/api/v1/incidents/{incident['id']}/verification",
        headers=verifier,
        json={"status": "corroborated", "reason": "Independent report agrees."},
    )
    assert corroborated.status_code == 200
    assert corroborated.json()["data"]["verification_status"] == "corroborated"

    public = evidence_client.get(f"/api/v1/incidents/{incident['id']}")
    assert public.status_code == 200
    assert "evidence" not in public.json()["data"]

    mine = evidence_client.get("/api/v1/incidents/mine", headers=citizen)
    assert [item["id"] for item in mine.json()["data"]] == [incident["id"]]

    with evidence_client.app.state.database.session() as session:
        count = session.scalar(
            select(func.count()).select_from(IncidentEvidenceModel)
        )
    assert count == 1
