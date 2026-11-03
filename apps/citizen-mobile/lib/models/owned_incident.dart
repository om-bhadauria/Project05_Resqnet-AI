import "package:resqnet_citizen/core/formatters.dart";

/// A full incident record owned by the signed-in citizen.
///
/// Unlike [PublicIncident], this is the authenticated own-history projection:
/// it includes the private description and the coordinates the citizen
/// submitted. It must never be shown on a public surface.
class OwnedIncident {
  const OwnedIncident({
    required this.id,
    required this.category,
    required this.description,
    required this.locationLabel,
    required this.observedAt,
    required this.reportedAt,
    required this.observedStatus,
    required this.estimatedRisk,
    required this.verificationStatus,
    required this.source,
    required this.isDemo,
    this.latitude,
    this.longitude,
  });

  final String id;
  final String category;
  final String description;
  final String locationLabel;
  final double? latitude;
  final double? longitude;
  final DateTime observedAt;
  final DateTime reportedAt;
  final String observedStatus;
  final String estimatedRisk;
  final String verificationStatus;
  final String source;
  final bool isDemo;

  String get categoryLabel {
    switch (category) {
      case "flood":
        return "Flood";
      case "urban_waterlogging":
        return "Urban waterlogging";
      default:
        return titleCaseToken(category);
    }
  }

  String get verificationLabel => titleCaseToken(verificationStatus);

  String get observedStatusLabel => titleCaseToken(observedStatus);

  String get riskLabel => "Risk: ${titleCaseToken(estimatedRisk)}";

  static OwnedIncident fromJson(Map<String, dynamic> json) {
    final id = json["id"];
    final category = json["category"];
    final description = json["description"];
    final observedAt = _parseDate(json["observed_at"]);
    final reportedAt = _parseDate(json["reported_at"]);
    if (id is! String ||
        id.trim().isEmpty ||
        category is! String ||
        category.trim().isEmpty ||
        description is! String ||
        observedAt == null ||
        reportedAt == null) {
      throw const FormatException(
        "Owned incident record is missing required fields.",
      );
    }

    final location = json["location"];
    if (location is! Map<String, dynamic>) {
      throw const FormatException(
        "Owned incident record is missing its location.",
      );
    }
    final label = location["label"];

    return OwnedIncident(
      id: id.trim(),
      category: category.trim(),
      description: description,
      locationLabel: label is String && label.trim().isNotEmpty
          ? label.trim()
          : "Location not provided",
      latitude: _optionalDouble(location["latitude"]),
      longitude: _optionalDouble(location["longitude"]),
      observedAt: observedAt,
      reportedAt: reportedAt,
      observedStatus: _textOr(json["observed_status"], fallback: "unknown"),
      estimatedRisk: _textOr(json["estimated_risk"], fallback: "unknown"),
      verificationStatus: _textOr(
        json["verification_status"],
        fallback: "unknown",
      ),
      source: _textOr(json["source"], fallback: "unknown"),
      isDemo: json["is_demo"] == true,
    );
  }
}

String _textOr(Object? value, {required String fallback}) {
  if (value is String && value.trim().isNotEmpty) {
    return value.trim();
  }
  return fallback;
}

double? _optionalDouble(Object? value) {
  if (value is num) {
    final parsed = value.toDouble();
    return parsed.isFinite ? parsed : null;
  }
  return null;
}

DateTime? _parseDate(Object? value) {
  if (value is! String) {
    return null;
  }
  return DateTime.tryParse(value)?.toUtc();
}
