"""Owner-scoped incident photo evidence.

Image bytes are treated as untrusted. The declared content type is only a
claim: the format, dimensions, and terminator are read from the bytes
themselves. Metadata segments are removed before storage without re-encoding
the pixels. Storage paths are generated from server identifiers, never from a
client filename, and the row is written only after the file is safely stored.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import logging
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.models import AuditEventModel, IncidentEvidenceModel, IncidentModel, UserModel
from app.incidents.repository import IncidentNotFoundError
from app.incidents.schemas import EvidenceResponse
from app.storage.errors import StorageError, UnsafeStoragePathError
from app.storage.service import StorageService, StoredFile


logger = logging.getLogger("resqnet.evidence")

SUPPORTED_MEDIA_TYPES = ("image/jpeg", "image/png")
_EXTENSIONS = {"image/jpeg": ".jpg", "image/png": ".png"}
_MAX_DIMENSION = 12_000
_MAX_PIXELS = 40_000_000
_SOF_MARKERS = {
    0xC0,
    0xC1,
    0xC2,
    0xC3,
    0xC5,
    0xC6,
    0xC7,
    0xC9,
    0xCA,
    0xCB,
    0xCD,
    0xCE,
    0xCF,
}
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_PNG_IEND = b"\x00\x00\x00\x00IEND\xaeB`\x82"

# Metadata-bearing JPEG markers: APP1 (Exif/XMP), APP3-APP13, APP15, COM.
# APP0 (JFIF), APP2 (ICC colour profile), and APP14 (Adobe colour transform) are
# kept because decoders rely on them for correct rendering.
_JPEG_METADATA_MARKERS = frozenset(
    {0xE1, 0xFE, 0xEF, *range(0xE3, 0xEE)}
)
# PNG ancillary chunks that carry user, device, or timestamp metadata.
_PNG_METADATA_CHUNKS = frozenset(
    {b"eXIf", b"tEXt", b"zTXt", b"iTXt", b"tIME"}
)


class EvidenceValidationError(ValueError):
    """The upload is not an acceptable image. The message is client-safe."""


class EvidenceTooLargeError(ValueError):
    """The upload exceeds the configured image size limit."""


class EvidenceExistsError(ValueError):
    """The incident already has stored evidence."""

    def __init__(self, evidence_id: str) -> None:
        super().__init__("This incident already has stored evidence.")
        self.evidence_id = evidence_id


class EvidenceNotFoundError(LookupError):
    """No authorized evidence exists for the requested identifiers."""


@dataclass(frozen=True)
class ValidatedImage:
    media_type: str
    extension: str
    width: int
    height: int
    sha256: str
    data: bytes


def _check_dimensions(width: int, height: int) -> None:
    if width <= 0 or height <= 0:
        raise EvidenceValidationError("The image reports an invalid size.")
    if width > _MAX_DIMENSION or height > _MAX_DIMENSION:
        raise EvidenceValidationError(
            "The image dimensions exceed the supported limit."
        )
    if width * height > _MAX_PIXELS:
        raise EvidenceValidationError("The image contains too many pixels.")


def _jpeg_dimensions(data: bytes) -> tuple[int, int]:
    if len(data) < 4 or data[:2] != b"\xff\xd8":
        raise EvidenceValidationError("The file is not a valid JPEG image.")
    if data[-2:] != b"\xff\xd9":
        raise EvidenceValidationError("The JPEG image is incomplete.")
    position = 2
    length = len(data)
    while position < length:
        if data[position] != 0xFF:
            raise EvidenceValidationError("The JPEG image structure is invalid.")
        while position < length and data[position] == 0xFF:
            position += 1
        if position >= length:
            break
        marker = data[position]
        position += 1
        if marker == 0xD9 or marker == 0xDA:
            break
        if marker == 0x01 or 0xD0 <= marker <= 0xD7:
            continue
        if position + 2 > length:
            raise EvidenceValidationError("The JPEG image structure is invalid.")
        segment_length = int.from_bytes(data[position : position + 2], "big")
        if segment_length < 2 or position + segment_length > length:
            raise EvidenceValidationError("The JPEG image structure is invalid.")
        if marker in _SOF_MARKERS:
            if segment_length < 7:
                raise EvidenceValidationError("The JPEG frame header is incomplete.")
            height = int.from_bytes(data[position + 3 : position + 5], "big")
            width = int.from_bytes(data[position + 5 : position + 7], "big")
            return width, height
        position += segment_length
    raise EvidenceValidationError("The JPEG image has no readable frame header.")


def _png_dimensions(data: bytes) -> tuple[int, int]:
    if len(data) < 33 or not data.startswith(_PNG_SIGNATURE):
        raise EvidenceValidationError("The file is not a valid PNG image.")
    if data[12:16] != b"IHDR":
        raise EvidenceValidationError("The PNG header is missing.")
    if int.from_bytes(data[8:12], "big") != 13:
        raise EvidenceValidationError("The PNG header is invalid.")
    width = int.from_bytes(data[16:20], "big")
    height = int.from_bytes(data[20:24], "big")
    if data[-12:] != _PNG_IEND:
        raise EvidenceValidationError("The PNG image is incomplete.")
    return width, height


def _strip_jpeg_metadata(data: bytes) -> bytes:
    """Drop metadata segments without touching the encoded image data."""

    out = bytearray(data[:2])
    position = 2
    length = len(data)
    while position < length:
        segment_start = position
        if data[position] != 0xFF:
            raise EvidenceValidationError("The JPEG image structure is invalid.")
        while position < length and data[position] == 0xFF:
            position += 1
        if position >= length:
            raise EvidenceValidationError("The JPEG image structure is invalid.")
        marker = data[position]
        position += 1
        if marker in (0xD9, 0xDA):
            # End of image or start of scan: the remainder is pixel data.
            out += data[segment_start:]
            return bytes(out)
        if marker == 0x01 or 0xD0 <= marker <= 0xD7:
            out += data[segment_start:position]
            continue
        if position + 2 > length:
            raise EvidenceValidationError("The JPEG image structure is invalid.")
        segment_length = int.from_bytes(data[position : position + 2], "big")
        if segment_length < 2 or position + segment_length > length:
            raise EvidenceValidationError("The JPEG image structure is invalid.")
        segment_end = position + segment_length
        if marker not in _JPEG_METADATA_MARKERS:
            out += data[segment_start:segment_end]
        position = segment_end
    raise EvidenceValidationError("The JPEG image is incomplete.")


def _strip_png_metadata(data: bytes) -> bytes:
    """Drop user/device/timestamp chunks and keep every rendering chunk."""

    out = bytearray(_PNG_SIGNATURE)
    position = 8
    saw_iend = False
    while position + 12 <= len(data):
        chunk_length = int.from_bytes(data[position : position + 4], "big")
        chunk_end = position + 12 + chunk_length
        if chunk_end > len(data):
            raise EvidenceValidationError("The PNG image structure is invalid.")
        chunk_type = data[position + 4 : position + 8]
        if chunk_type not in _PNG_METADATA_CHUNKS:
            out += data[position:chunk_end]
        position = chunk_end
        if chunk_type == b"IEND":
            saw_iend = True
            break
    if not saw_iend or position != len(data):
        raise EvidenceValidationError("The PNG image is incomplete.")
    return bytes(out)


def validate_evidence_bytes(
    declared_content_type: str | None,
    data: bytes,
    *,
    max_bytes: int,
) -> ValidatedImage:
    """Validate one raw upload and report the type actually present.

    ``application/octet-stream`` is accepted as an undeclared binary body. If
    an image type is declared it must match the detected structure.
    """

    if not data:
        raise EvidenceValidationError("The uploaded photo is empty.")
    if len(data) > max_bytes:
        raise EvidenceTooLargeError(
            "The uploaded photo exceeds the configured size limit."
        )

    declared = (declared_content_type or "").split(";")[0].strip().lower()
    if declared not in {"", "application/octet-stream", *SUPPORTED_MEDIA_TYPES}:
        raise EvidenceValidationError("Only JPEG and PNG photos are supported.")

    if data.startswith(_PNG_SIGNATURE):
        media_type = "image/png"
        width, height = _png_dimensions(data)
    elif data[:2] == b"\xff\xd8":
        media_type = "image/jpeg"
        width, height = _jpeg_dimensions(data)
    else:
        raise EvidenceValidationError("The uploaded file is not a JPEG or PNG image.")

    if declared in SUPPORTED_MEDIA_TYPES and declared != media_type:
        raise EvidenceValidationError(
            "The declared image type does not match the file content."
        )
    _check_dimensions(width, height)

    if media_type == "image/jpeg":
        sanitized = _strip_jpeg_metadata(data)
        sanitized_size = _jpeg_dimensions(sanitized)
    else:
        sanitized = _strip_png_metadata(data)
        sanitized_size = _png_dimensions(sanitized)
    if sanitized_size != (width, height):
        raise EvidenceValidationError(
            "The image metadata could not be removed safely."
        )

    return ValidatedImage(
        media_type=media_type,
        extension=_EXTENSIONS[media_type],
        width=width,
        height=height,
        sha256=hashlib.sha256(sanitized).hexdigest(),
        data=sanitized,
    )


def _uuid_component(value: str, label: str) -> str:
    """Accept only a canonical UUID. Free text can never become a path."""

    try:
        return str(UUID(str(value)))
    except (AttributeError, TypeError, ValueError) as exc:
        raise UnsafeStoragePathError(
            f"The evidence {label} identifier is not valid."
        ) from exc


def evidence_relative_path(
    incident_id: str,
    evidence_id: str,
    extension: str,
) -> str:
    """Build a server-owned relative path. No client text enters this path."""

    if extension not in (".jpg", ".png"):
        raise EvidenceValidationError("The evidence file extension is not supported.")
    incident_component = _uuid_component(incident_id, "incident")
    evidence_component = _uuid_component(evidence_id, "evidence")
    return f"evidence/{incident_component}/{evidence_component}{extension}"


def store_evidence(
    storage: StorageService,
    incident_id: str,
    *,
    image: ValidatedImage,
) -> tuple[IncidentEvidenceModel, StoredFile]:
    evidence_id = str(uuid4())
    relative_path = evidence_relative_path(
        incident_id, evidence_id, image.extension
    )
    stored = storage.store_stream(
        relative_path,
        [image.data],
        expected_sha256=image.sha256,
        expected_size=len(image.data),
    )
    return (
        IncidentEvidenceModel(
            id=evidence_id,
            incident_id=incident_id,
            media_type=image.media_type,
            byte_size=stored.size_bytes,
            sha256=stored.sha256,
            storage_locator=stored.relative_path,
        ),
        stored,
    )


def discard_stored_evidence(storage: StorageService, relative_path: str) -> None:
    """Best-effort removal after a failed database write. No other file is touched."""

    try:
        storage.resolve(relative_path).unlink(missing_ok=True)
    except (OSError, StorageError):
        logger.warning("Evidence file cleanup failed after a rejected record.")


def read_evidence_bytes(
    storage: StorageService,
    row: IncidentEvidenceModel,
) -> bytes:
    path = storage.resolve(row.storage_locator)
    if not path.is_file():
        raise EvidenceNotFoundError(str(row.id))
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise StorageError("The stored evidence could not be read.") from exc
    if len(data) != row.byte_size or storage.sha256_bytes(data) != row.sha256:
        raise StorageError("The stored evidence failed its integrity check.")
    return data


def evidence_response(row: IncidentEvidenceModel) -> EvidenceResponse:
    return EvidenceResponse(
        id=UUID(row.id),
        incident_id=UUID(row.incident_id),
        media_type=row.media_type,
        byte_size=row.byte_size,
        uploaded_at=row.created_at,
        content_url=(
            f"/api/v1/incidents/{row.incident_id}/evidence/{row.id}/content"
        ),
    )


class SqlAlchemyIncidentEvidenceRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def owned_incident(self, incident_id: UUID, user: UserModel) -> IncidentModel:
        record = self.session.get(IncidentModel, str(incident_id))
        if (
            record is None
            or record.organization_id != user.organization_id
            or record.reporter_user_id != user.id
        ):
            # A non-owned identifier is indistinguishable from a missing one.
            raise IncidentNotFoundError(str(incident_id))
        return record

    def get_for_incident(
        self, incident: IncidentModel
    ) -> IncidentEvidenceModel | None:
        return self.session.scalar(
            select(IncidentEvidenceModel).where(
                IncidentEvidenceModel.incident_id == incident.id
            )
        )

    def require_absent(self, incident: IncidentModel) -> None:
        existing = self.get_for_incident(incident)
        if existing is not None:
            raise EvidenceExistsError(existing.id)

    def add(
        self,
        incident: IncidentModel,
        user: UserModel,
        pending: IncidentEvidenceModel,
    ) -> IncidentEvidenceModel:
        pending.organization_id = user.organization_id
        pending.uploaded_by_user_id = user.id
        self.session.add(pending)
        self.session.flush()
        self.session.add(
            AuditEventModel(
                organization_id=user.organization_id,
                actor_user_id=user.id,
                action="incident.evidence_uploaded",
                entity_type="incident",
                entity_id=incident.id,
                reason="Citizen photo evidence uploaded",
                details={
                    "evidence_id": pending.id,
                    "media_type": pending.media_type,
                    "size_bytes": str(pending.byte_size),
                    "sha256": pending.sha256,
                },
            )
        )
        return pending

    def get_owned(
        self,
        incident_id: UUID,
        evidence_id: UUID,
        user: UserModel,
    ) -> IncidentEvidenceModel:
        incident = self.owned_incident(incident_id, user)
        row = self.session.scalar(
            select(IncidentEvidenceModel).where(
                IncidentEvidenceModel.id == str(evidence_id),
                IncidentEvidenceModel.incident_id == incident.id,
                IncidentEvidenceModel.organization_id == user.organization_id,
            )
        )
        if row is None:
            raise EvidenceNotFoundError(str(evidence_id))
        return row
