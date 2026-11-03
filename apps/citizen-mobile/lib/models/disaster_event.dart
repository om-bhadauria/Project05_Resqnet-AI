import "package:resqnet_citizen/core/formatters.dart";

class EventSourceInfo {
  const EventSourceInfo({
    required this.providerName,
    required this.isPrimary,
    this.attribution,
    this.sourceUrl,
    this.retrievedAt,
    this.sourceSeverity,
  });

  final String providerName;
  final bool isPrimary;
  final String? attribution;
  final String? sourceUrl;
  final DateTime? retrievedAt;
  final String? sourceSeverity;

  static EventSourceInfo? fromJson(Object? value) {
    if (value is! Map<String, dynamic>) {
      return null;
    }
    final providerName = value["provider_name"];
    if (providerName is! String || providerName.trim().isEmpty) {
      return null;
    }
    return EventSourceInfo(
      providerName: providerName,
      isPrimary: value["is_primary"] == true,
      attribution: _optionalText(value["attribution"]),
      sourceUrl: _optionalText(value["source_url"]),
      retrievedAt: _optionalDate(value["retrieved_at"]),
      sourceSeverity: _optionalText(value["source_severity"]),
    );
  }
}

class DisasterEvent {
  const DisasterEvent({
    required this.id,
    required this.hazard,
    required this.hazardLabel,
    required this.title,
    required this.firstDetectedAt,
    required this.lastUpdatedAt,
    required this.verificationStatus,
    required this.freshness,
    required this.sources,
    this.description,
    this.locationLabel,
    this.latitude,
    this.longitude,
    this.occurrenceAt,
    this.sourceSeverity,
    this.sourceStatus,
  });

  final String id;
  final String hazard;
  final String hazardLabel;
  final String title;
  final String? description;
  final String? locationLabel;
  final double? latitude;
  final double? longitude;
  final DateTime? occurrenceAt;
  final DateTime firstDetectedAt;
  final DateTime lastUpdatedAt;
  final String verificationStatus;
  final String freshness;
  final String? sourceSeverity;
  final String? sourceStatus;
  final List<EventSourceInfo> sources;

  String get timeLabel => formatTimestamp(occurrenceAt ?? firstDetectedAt);

  String get severityLabel {
    final severity = sourceSeverity;
    if (severity == null || severity.trim().isEmpty) {
      return "Severity not reported";
    }
    return "Source severity: ${titleCaseToken(severity)}";
  }

  EventSourceInfo? get primarySource {
    if (sources.isEmpty) {
      return null;
    }
    for (final source in sources) {
      if (source.isPrimary) {
        return source;
      }
    }
    return sources.first;
  }

  String? get sourceName => primarySource?.providerName;

  String? get sourceAttribution {
    final primary = primarySource;
    if (primary == null) {
      return null;
    }
    final attribution = primary.attribution;
    if (attribution == null || attribution.trim().isEmpty) {
      return null;
    }
    return attribution;
  }

  static DisasterEvent fromJson(Map<String, dynamic> json) {
    final id = json["id"];
    final title = json["title"];
    final hazard = json["hazard"];
    final hazardLabel = json["hazard_label"];
    final firstDetectedAt = _parseDate(json["first_detected_at"]);
    final lastUpdatedAt = _parseDate(json["last_updated_at"]);
    if (id is! String ||
        id.trim().isEmpty ||
        title is! String ||
        title.trim().isEmpty ||
        hazard is! String ||
        firstDetectedAt == null ||
        lastUpdatedAt == null) {
      throw const FormatException("Event record is missing required fields.");
    }

    final location = json["location"];
    final sources = (json["sources"] is List)
        ? (json["sources"] as List)
              .map(EventSourceInfo.fromJson)
              .whereType<EventSourceInfo>()
              .toList()
        : <EventSourceInfo>[];

    return DisasterEvent(
      id: id,
      hazard: hazard,
      hazardLabel: hazardLabel is String && hazardLabel.trim().isNotEmpty
          ? hazardLabel
          : titleCaseToken(hazard),
      title: title,
      description: _optionalText(json["description"]),
      locationLabel: location is Map<String, dynamic>
          ? _optionalText(location["label"])
          : null,
      latitude: _optionalDouble(
        location is Map<String, dynamic> ? location["latitude"] : null,
      ),
      longitude: _optionalDouble(
        location is Map<String, dynamic> ? location["longitude"] : null,
      ),
      occurrenceAt: _optionalDate(json["occurrence_at"]),
      firstDetectedAt: firstDetectedAt,
      lastUpdatedAt: lastUpdatedAt,
      verificationStatus: _textOr(
        json["verification_status"],
        fallback: "unknown",
      ),
      freshness: _textOr(json["freshness"], fallback: "unknown"),
      sourceSeverity: _optionalText(json["source_severity"]),
      sourceStatus: _optionalText(json["source_status"]),
      sources: sources,
    );
  }
}

class EventFeedPage {
  const EventFeedPage({
    required this.items,
    required this.total,
    required this.limit,
    required this.offset,
  });

  final List<DisasterEvent> items;
  final int total;
  final int limit;
  final int offset;

  bool get hasMore => offset + items.length < total;
}

String? _optionalText(Object? value) {
  if (value is! String) {
    return null;
  }
  final trimmed = value.trim();
  return trimmed.isEmpty ? null : trimmed;
}

String _textOr(Object? value, {required String fallback}) {
  final text = _optionalText(value);
  return text ?? fallback;
}

double? _optionalDouble(Object? value) {
  if (value is num) {
    final parsed = value.toDouble();
    return parsed.isFinite ? parsed : null;
  }
  return null;
}

DateTime? _optionalDate(Object? value) {
  if (value is! String) {
    return null;
  }
  return DateTime.tryParse(value);
}

DateTime? _parseDate(Object? value) {
  final parsed = _optionalDate(value);
  if (parsed == null) {
    return null;
  }
  return parsed.toUtc();
}
