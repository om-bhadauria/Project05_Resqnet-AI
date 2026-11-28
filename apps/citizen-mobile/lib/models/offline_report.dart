import "dart:convert";
import "dart:typed_data";

import "package:resqnet_citizen/models/captured_evidence.dart";
import "package:resqnet_citizen/models/report.dart";

enum OfflineReportStatus {
  draft("draft", "Draft"),
  pendingSync("pending_sync", "Pending synchronization"),
  submitted("submitted", "Submitted"),
  failedSync("failed_sync", "Failed");

  const OfflineReportStatus(this.value, this.label);

  final String value;
  final String label;

  static OfflineReportStatus fromValue(String? val) {
    for (final s in OfflineReportStatus.values) {
      if (s.value == val) {
        return s;
      }
    }
    return OfflineReportStatus.draft;
  }
}

enum OfflinePhotoStatus {
  none("none"),
  pending("pending"),
  uploaded("uploaded"),
  failed("failed");

  const OfflinePhotoStatus(this.value);

  final String value;

  static OfflinePhotoStatus fromValue(String? val) {
    for (final s in OfflinePhotoStatus.values) {
      if (s.value == val) {
        return s;
      }
    }
    return OfflinePhotoStatus.none;
  }
}

class OfflineReport {
  OfflineReport({
    required this.id,
    required this.category,
    required this.description,
    required this.locationText,
    this.latitude,
    this.longitude,
    required this.status,
    this.photoBase64,
    this.photoContentType,
    this.photoStatus = OfflinePhotoStatus.none,
    this.serverReference,
    this.syncError,
    this.retryCount = 0,
    DateTime? createdAt,
    DateTime? updatedAt,
  }) : createdAt = createdAt ?? DateTime.now().toUtc(),
       updatedAt = updatedAt ?? DateTime.now().toUtc();

  final String id;
  final String category;
  final String description;
  final String locationText;
  final double? latitude;
  final double? longitude;
  final OfflineReportStatus status;
  final String? photoBase64;
  final String? photoContentType;
  final OfflinePhotoStatus photoStatus;
  final String? serverReference;
  final String? syncError;
  final int retryCount;
  final DateTime createdAt;
  final DateTime updatedAt;

  bool get hasCoordinates => latitude != null && longitude != null;
  bool get hasPhoto => photoBase64 != null && photoBase64!.isNotEmpty;

  Uint8List? get photoBytes {
    if (photoBase64 == null || photoBase64!.isEmpty) {
      return null;
    }
    try {
      return base64Decode(photoBase64!);
    } catch (_) {
      return null;
    }
  }

  ReportDraft toDraft() {
    return ReportDraft(
      category: category,
      description: description,
      locationText: locationText,
      latitude: latitude,
      longitude: longitude,
    );
  }

  OfflineReport copyWith({
    String? category,
    String? description,
    String? locationText,
    double? latitude,
    double? longitude,
    OfflineReportStatus? status,
    String? photoBase64,
    String? photoContentType,
    OfflinePhotoStatus? photoStatus,
    String? serverReference,
    String? syncError,
    bool clearSyncError = false,
    int? retryCount,
    DateTime? updatedAt,
  }) {
    return OfflineReport(
      id: id,
      category: category ?? this.category,
      description: description ?? this.description,
      locationText: locationText ?? this.locationText,
      latitude: latitude ?? this.latitude,
      longitude: longitude ?? this.longitude,
      status: status ?? this.status,
      photoBase64: photoBase64 ?? this.photoBase64,
      photoContentType: photoContentType ?? this.photoContentType,
      photoStatus: photoStatus ?? this.photoStatus,
      serverReference: serverReference ?? this.serverReference,
      syncError: clearSyncError ? null : (syncError ?? this.syncError),
      retryCount: retryCount ?? this.retryCount,
      createdAt: createdAt,
      updatedAt: updatedAt ?? DateTime.now().toUtc(),
    );
  }

  static OfflineReport fromDraft(
    ReportDraft draft, {
    required String id,
    OfflineReportStatus status = OfflineReportStatus.draft,
    CapturedEvidence? evidence,
  }) {
    String? base64Photo;
    String? contentType;
    OfflinePhotoStatus pStatus = OfflinePhotoStatus.none;

    if (evidence != null) {
      base64Photo = base64Encode(evidence.bytes);
      contentType = evidence.mediaType.contentType;
      pStatus = OfflinePhotoStatus.pending;
    }

    return OfflineReport(
      id: id,
      category: draft.category,
      description: draft.description,
      locationText: draft.locationText,
      latitude: draft.latitude,
      longitude: draft.longitude,
      status: status,
      photoBase64: base64Photo,
      photoContentType: contentType,
      photoStatus: pStatus,
    );
  }

  Map<String, dynamic> toJson() {
    return {
      "id": id,
      "category": category,
      "description": description,
      "location_text": locationText,
      "latitude": latitude,
      "longitude": longitude,
      "status": status.value,
      "photo_base64": photoBase64,
      "photo_content_type": photoContentType,
      "photo_status": photoStatus.value,
      "server_reference": serverReference,
      "sync_error": syncError,
      "retry_count": retryCount,
      "created_at": createdAt.toIso8601String(),
      "updated_at": updatedAt.toIso8601String(),
    };
  }

  static OfflineReport fromJson(Map<String, dynamic> json) {
    return OfflineReport(
      id: json["id"] as String,
      category: json["category"] as String? ?? "urban_waterlogging",
      description: json["description"] as String? ?? "",
      locationText: json["location_text"] as String? ?? "",
      latitude: (json["latitude"] as num?)?.toDouble(),
      longitude: (json["longitude"] as num?)?.toDouble(),
      status: OfflineReportStatus.fromValue(json["status"] as String?),
      photoBase64: json["photo_base64"] as String?,
      photoContentType: json["photo_content_type"] as String?,
      photoStatus: OfflinePhotoStatus.fromValue(json["photo_status"] as String?),
      serverReference: json["server_reference"] as String?,
      syncError: json["sync_error"] as String?,
      retryCount: (json["retry_count"] as num?)?.toInt() ?? 0,
      createdAt: json["created_at"] != null
          ? DateTime.tryParse(json["created_at"] as String)
          : null,
      updatedAt: json["updated_at"] != null
          ? DateTime.tryParse(json["updated_at"] as String)
          : null,
    );
  }
}
