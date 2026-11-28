import "package:resqnet_citizen/core/formatters.dart";

enum PublicIncidentClassification {
  demo("demo"),
  operational("operational");

  const PublicIncidentClassification(this.apiValue);

  final String apiValue;

  /// Unknown or missing tokens fall back to [demo] so an unclassifiable record
  /// is never presented as operational.
  static PublicIncidentClassification fromApiValue(Object? value) {
    for (final classification in PublicIncidentClassification.values) {
      if (classification.apiValue == value) {
        return classification;
      }
    }
    return PublicIncidentClassification.demo;
  }
}

class PublicIncident {
  const PublicIncident({
    required this.id,
    required this.category,
    required this.summary,
    required this.locationLabel,
    required this.precision,
    required this.observedAt,
    required this.reportedAt,
    required this.observedStatus,
    required this.estimatedRisk,
    required this.verificationStatus,
    required this.dataClassification,
    this.latitude,
    this.longitude,
    this.precisionMeters,
  });

  final String id;
  final String category;
  final String summary;
  final String locationLabel;
  final double? latitude;
  final double? longitude;
  final String precision;
  final int? precisionMeters;
  final DateTime observedAt;
  final DateTime reportedAt;
  final String observedStatus;
  final String estimatedRisk;
  final String verificationStatus;
  final PublicIncidentClassification dataClassification;

  bool get isDemo =>
      dataClassification == PublicIncidentClassification.demo;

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

  String get riskLabel => "Estimated risk: ${titleCaseToken(estimatedRisk)}";

  String get locationSummary {
    final meters = precisionMeters;
    if (meters == null || meters <= 0) {
      return locationLabel;
    }
    return "$locationLabel (~$meters m precision)";
  }

  static PublicIncident fromJson(Map<String, dynamic> json) {
    final id = json["id"];
    final category = json["category"];
    final summary = json["summary"];
    final observedAt = _parseDate(json["observed_at"]);
    final reportedAt = _parseDate(json["reported_at"]);
    if (id is! String ||
        id.trim().isEmpty ||
        category is! String ||
        summary is! String ||
        observedAt == null ||
        reportedAt == null) {
      throw const FormatException(
        "Public incident record is missing required fields.",
      );
    }

    final location = json["location"];
    if (location is! Map<String, dynamic>) {
      throw const FormatException(
        "Public incident record is missing its public location.",
      );
    }
    final locationLabel = location["label"];
    final dataClassification = json["is_demo"] == true
        ? PublicIncidentClassification.demo
        : PublicIncidentClassification.fromApiValue(
            json["data_classification"],
          );

    return PublicIncident(
      id: id,
      category: category,
      summary: summary,
      locationLabel: locationLabel is String && locationLabel.trim().isNotEmpty
          ? locationLabel.trim()
          : "Approximate public area",
      latitude: _optionalDouble(location["latitude"]),
      longitude: _optionalDouble(location["longitude"]),
      precision: _textOr(location["precision"], fallback: "unavailable"),
      precisionMeters: _optionalInt(location["precision_meters"]),
      observedAt: observedAt,
      reportedAt: reportedAt,
      observedStatus: _textOr(json["observed_status"], fallback: "unknown"),
      estimatedRisk: _textOr(json["estimated_risk"], fallback: "unknown"),
      verificationStatus: _textOr(
        json["verification_status"],
        fallback: "unknown",
      ),
      dataClassification: dataClassification,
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

int? _optionalInt(Object? value) {
  if (value is int) {
    return value;
  }
  if (value is num) {
    return value.toInt();
  }
  return null;
}

DateTime? _parseDate(Object? value) {
  if (value is! String) {
    return null;
  }
  return DateTime.tryParse(value)?.toUtc();
}
