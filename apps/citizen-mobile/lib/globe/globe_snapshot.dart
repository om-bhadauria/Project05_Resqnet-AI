/// Builds the renderer snapshot from the existing Flutter models.
///
/// Records without usable public coordinates are skipped, never placed at an
/// invented location. Rejected public reports stay off the globe, matching the
/// public feed. Text is trimmed and bounded by the bridge contract, and the
/// snapshot is capped at the contract limits so the WebView never receives an
/// unbounded payload.
library;

import "package:resqnet_citizen/globe/globe_contract.dart";
import "package:resqnet_citizen/models/disaster_event.dart";
import "package:resqnet_citizen/models/public_incident.dart";

const Set<String> _allowedFreshness = {"current", "stale", "unknown"};
const Set<String> _allowedVerification = {
  "unverified",
  "under_review",
  "corroborated",
  "verified",
  "rejected",
  "unknown",
};

GlobePublicEventsSnapshot buildPublicEventsSnapshot({
  required List<DisasterEvent> events,
  required List<PublicIncident> incidents,
  required int revision,
  int maxEvents = maxGlobeEvents,
  int maxIncidents = maxGlobeIncidents,
}) {
  final payloadEvents = <GlobeEventPayload>[];
  for (final event in events) {
    if (payloadEvents.length >= maxEvents) {
      break;
    }
    final latitude = event.latitude;
    final longitude = event.longitude;
    if (!isValidGlobeId(event.id) ||
        !_hasCoordinates(latitude, longitude)) {
      continue;
    }
    payloadEvents.add(
      GlobeEventPayload(
        eventId: event.id,
        hazard: _bounded(event.hazard, maxGlobeShortTextLength, "other"),
        hazardLabel: _bounded(
          event.hazardLabel,
          maxGlobeShortTextLength,
          "Other",
        ),
        title: _bounded(event.title, maxGlobeTitleLength, "Untitled event"),
        latitude: latitude!.toDouble(),
        longitude: longitude!.toDouble(),
        freshness: _allowedFreshness.contains(event.freshness)
            ? event.freshness
            : "unknown",
        severity: _optionalBounded(
          event.sourceSeverity,
          maxGlobeShortTextLength,
        ),
        providerId: _bounded(
          event.sourceName ?? "",
          maxGlobeShortTextLength,
          "unknown",
        ),
      ),
    );
  }

  final payloadIncidents = <GlobeIncidentPayload>[];
  for (final incident in incidents) {
    if (payloadIncidents.length >= maxIncidents) {
      break;
    }
    final latitude = incident.latitude;
    final longitude = incident.longitude;
    final verificationStatus = _allowedVerification.contains(
      incident.verificationStatus,
    )
        ? incident.verificationStatus
        : "unknown";
    if (!isValidGlobeId(incident.id) ||
        verificationStatus == "rejected" ||
        !_hasCoordinates(latitude, longitude)) {
      continue;
    }
    final risk = incident.estimatedRisk.trim();
    payloadIncidents.add(
      GlobeIncidentPayload(
        incidentId: incident.id,
        category: _bounded(incident.category, maxGlobeShortTextLength, "other"),
        summary: _bounded(
          incident.summary,
          maxGlobeSummaryLength,
          "Public report",
        ),
        latitude: latitude!.toDouble(),
        longitude: longitude!.toDouble(),
        verificationStatus: verificationStatus,
        estimatedRisk:
            risk.isEmpty || risk.toLowerCase() == "unknown"
            ? null
            : _bounded(risk, maxGlobeShortTextLength, "unknown"),
        isDemo: incident.isDemo,
      ),
    );
  }

  return GlobePublicEventsSnapshot(
    revision: revision,
    events: payloadEvents,
    incidents: payloadIncidents,
  );
}

bool _hasCoordinates(double? latitude, double? longitude) {
  if (latitude == null || longitude == null) {
    return false;
  }
  return latitude.isFinite &&
      longitude.isFinite &&
      latitude >= -90 &&
      latitude <= 90 &&
      longitude >= -180 &&
      longitude <= 180;
}

String _bounded(String value, int maxLength, String fallback) {
  final trimmed = value.trim();
  if (trimmed.isEmpty) {
    return fallback;
  }
  final runes = trimmed.runes;
  if (runes.length <= maxLength) {
    return trimmed;
  }
  return String.fromCharCodes(runes.take(maxLength));
}

String? _optionalBounded(String? value, int maxLength) {
  if (value == null) {
    return null;
  }
  final trimmed = value.trim();
  if (trimmed.isEmpty) {
    return null;
  }
  final runes = trimmed.runes;
  if (runes.length <= maxLength) {
    return trimmed;
  }
  return String.fromCharCodes(runes.take(maxLength));
}
