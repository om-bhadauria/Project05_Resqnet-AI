/// Server-confirmed evidence metadata for one of the citizen's own reports.
///
/// The image bytes are never referenced by a public URL here. The app fetches
/// them through the authenticated content endpoint using [id].
class IncidentEvidence {
  const IncidentEvidence({
    required this.id,
    required this.incidentId,
    required this.mediaType,
    required this.byteSize,
    required this.uploadedAt,
  });

  final String id;
  final String incidentId;
  final String mediaType;
  final int byteSize;
  final DateTime uploadedAt;

  String get typeLabel {
    switch (mediaType) {
      case "image/jpeg":
        return "JPEG";
      case "image/png":
        return "PNG";
      default:
        return mediaType;
    }
  }

  static IncidentEvidence fromJson(Map<String, dynamic> json) {
    final id = json["id"];
    final incidentId = json["incident_id"];
    final mediaType = json["media_type"];
    final byteSize = json["byte_size"];
    final uploadedAt = json["uploaded_at"];
    final parsedUploadedAt = uploadedAt is String
        ? DateTime.tryParse(uploadedAt)?.toUtc()
        : null;
    if (id is! String ||
        id.trim().isEmpty ||
        incidentId is! String ||
        incidentId.trim().isEmpty ||
        mediaType is! String ||
        (mediaType != "image/jpeg" && mediaType != "image/png") ||
        byteSize is! int ||
        byteSize <= 0 ||
        parsedUploadedAt == null) {
      throw const FormatException(
        "The evidence record was not in the expected format.",
      );
    }
    return IncidentEvidence(
      id: id.trim(),
      incidentId: incidentId.trim(),
      mediaType: mediaType,
      byteSize: byteSize,
      uploadedAt: parsedUploadedAt,
    );
  }
}
