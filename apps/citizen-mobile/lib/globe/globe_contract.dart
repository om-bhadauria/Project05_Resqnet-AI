/// Stage 0 typed bridge contract for the renderer-only globe WebView.
///
/// Mirror of `apps/main-web/src/globe-module/contract.ts`. Flutter owns
/// authentication, API calls, and session state; the globe receives public
/// data only. Parsing rejects unknown types, extra fields, credential-like
/// fields, out-of-range or non-finite coordinates, invalid ids, duplicates,
/// and oversized snapshots.
library;

import "dart:convert";

const int globeProtocolVersion = 1;
const int maxGlobeEvents = 500;
const int maxGlobeIncidents = 500;
const int maxGlobeIdLength = 64;
const int maxGlobeShortTextLength = 120;
const int maxGlobeTitleLength = 300;
const int maxGlobeSummaryLength = 500;
const int maxGlobeErrorMessageLength = 300;

const Set<String> _credentialKeyNames = {
  "token",
  "accesstoken",
  "refreshtoken",
  "idtoken",
  "authtoken",
  "bearertoken",
  "authorization",
  "authheader",
  "password",
  "passwd",
  "secret",
  "clientsecret",
  "apikey",
  "bearer",
  "session",
  "sessionid",
  "sessiontoken",
  "cookie",
  "credential",
  "credentials",
  "jwt",
  "privatekey",
};

final RegExp _idPattern = RegExp(r"^[A-Za-z0-9][A-Za-z0-9._:-]*$");

class GlobeContractException implements Exception {
  const GlobeContractException(this.code, this.path, this.message);

  final String code;
  final String path;
  final String message;

  @override
  String toString() => "GlobeContractException($code at $path): $message";
}

sealed class GlobeModuleMessage {
  const GlobeModuleMessage();

  String get type;

  static GlobeModuleMessage parse(Object? raw) {
    final credentialPath = _findCredentialField(raw);
    if (credentialPath != null) {
      throw GlobeContractException(
        "credential_field",
        credentialPath,
        "Credential-like fields are not allowed in globe messages.",
      );
    }
    final envelope = _requireMap(raw, r"$");
    _rejectUnknownKeys(
      envelope,
      const ["type", "protocolVersion", "payload"],
      r"$",
    );
    final type = envelope["type"];
    if (type is! String || type.isEmpty) {
      throw const GlobeContractException(
        "missing_type",
        r"$.type",
        "Expected a message type.",
      );
    }
    final version = envelope["protocolVersion"];
    if (version is! int || version != globeProtocolVersion) {
      throw GlobeContractException(
        "unsupported_protocol",
        r"$.protocolVersion",
        "Only protocol version $globeProtocolVersion is supported.",
      );
    }
    final payload = _requireMap(envelope["payload"], r"$.payload");
    switch (type) {
      case "globe_ready":
        _rejectUnknownKeys(
          payload,
          const ["mapLibreVersion", "webgl"],
          r"$.payload",
        );
        final mapLibreVersion = _readText(
          payload["mapLibreVersion"],
          r"$.payload.mapLibreVersion",
          40,
        );
        final webgl = _readBool(payload["webgl"], r"$.payload.webgl");
        if (!webgl) {
          throw const GlobeContractException(
            "invalid_payload",
            r"$.payload.webgl",
            "A ready message must confirm WebGL support.",
          );
        }
        return GlobeReadyMessage(
          mapLibreVersion: mapLibreVersion,
          webgl: webgl,
        );
      case "request_public_events":
        _rejectUnknownKeys(payload, const ["reason"], r"$.payload");
        return GlobeRequestPublicEventsMessage(
          reason: _readOneOf(
            payload["reason"],
            const ["ready", "refresh"],
            r"$.payload.reason",
          ),
        );
      case "select_event":
        _rejectUnknownKeys(payload, const ["eventId"], r"$.payload");
        return GlobeSelectEventMessage(
          eventId: _readId(payload["eventId"], r"$.payload.eventId"),
        );
      case "select_incident":
        _rejectUnknownKeys(payload, const ["incidentId"], r"$.payload");
        return GlobeSelectIncidentMessage(
          incidentId: _readId(
            payload["incidentId"],
            r"$.payload.incidentId",
          ),
        );
      case "select_location":
        _rejectUnknownKeys(
          payload,
          const ["latitude", "longitude"],
          r"$.payload",
        );
        final coordinates = _readCoordinates(
          payload["latitude"],
          payload["longitude"],
          r"$.payload",
        );
        return GlobeSelectLocationMessage(
          latitude: coordinates.$1,
          longitude: coordinates.$2,
        );
      case "globe_error":
        _rejectUnknownKeys(payload, const ["code", "message"], r"$.payload");
        return GlobeErrorMessage(
          code: _readOneOf(
            payload["code"],
            const [
              "webgl_unavailable",
              "renderer_failure",
              "invalid_message",
              "invalid_snapshot",
              "assets_unavailable",
            ],
            r"$.payload.code",
          ),
          message: _readText(
            payload["message"],
            r"$.payload.message",
            maxGlobeErrorMessageLength,
          ),
        );
      default:
        throw GlobeContractException(
          "unknown_type",
          r"$.type",
          "The module does not send this message type.",
        );
    }
  }

  static GlobeModuleMessage fromJson(String raw) {
    Object? decoded;
    try {
      decoded = jsonDecode(raw);
    } on FormatException {
      throw const GlobeContractException(
        "invalid_json",
        r"$",
        "The message is not valid JSON.",
      );
    }
    return parse(decoded);
  }
}

final class GlobeReadyMessage extends GlobeModuleMessage {
  const GlobeReadyMessage({required this.mapLibreVersion, required this.webgl});

  final String mapLibreVersion;
  final bool webgl;

  @override
  String get type => "globe_ready";
}

final class GlobeRequestPublicEventsMessage extends GlobeModuleMessage {
  const GlobeRequestPublicEventsMessage({required this.reason});

  final String reason;

  @override
  String get type => "request_public_events";
}

final class GlobeSelectEventMessage extends GlobeModuleMessage {
  const GlobeSelectEventMessage({required this.eventId});

  final String eventId;

  @override
  String get type => "select_event";
}

final class GlobeSelectIncidentMessage extends GlobeModuleMessage {
  const GlobeSelectIncidentMessage({required this.incidentId});

  final String incidentId;

  @override
  String get type => "select_incident";
}

final class GlobeSelectLocationMessage extends GlobeModuleMessage {
  const GlobeSelectLocationMessage({
    required this.latitude,
    required this.longitude,
  });

  final double latitude;
  final double longitude;

  @override
  String get type => "select_location";
}

final class GlobeErrorMessage extends GlobeModuleMessage {
  const GlobeErrorMessage({required this.code, required this.message});

  final String code;
  final String message;

  @override
  String get type => "globe_error";
}

abstract class GlobeHostMessage {
  const GlobeHostMessage();

  Map<String, Object?> toJson();
}

final class GlobeEventPayload {
  const GlobeEventPayload({
    required this.eventId,
    required this.hazard,
    required this.hazardLabel,
    required this.title,
    required this.latitude,
    required this.longitude,
    required this.freshness,
    required this.severity,
    required this.providerId,
  });

  final String eventId;
  final String hazard;
  final String hazardLabel;
  final String title;
  final double latitude;
  final double longitude;
  final String freshness;
  final String? severity;
  final String providerId;

  Map<String, Object?> toJson() => {
    "eventId": eventId,
    "hazard": hazard,
    "hazardLabel": hazardLabel,
    "title": title,
    "latitude": latitude,
    "longitude": longitude,
    "freshness": freshness,
    "severity": severity,
    "providerId": providerId,
  };
}

final class GlobeIncidentPayload {
  const GlobeIncidentPayload({
    required this.incidentId,
    required this.category,
    required this.summary,
    required this.latitude,
    required this.longitude,
    required this.verificationStatus,
    required this.estimatedRisk,
    required this.isDemo,
  });

  final String incidentId;
  final String category;
  final String summary;
  final double latitude;
  final double longitude;
  final String verificationStatus;
  final String? estimatedRisk;
  final bool isDemo;

  Map<String, Object?> toJson() => {
    "incidentId": incidentId,
    "category": category,
    "summary": summary,
    "latitude": latitude,
    "longitude": longitude,
    "verificationStatus": verificationStatus,
    "estimatedRisk": estimatedRisk,
    "isDemo": isDemo,
  };
}

/// Host-to-module snapshot. Validation runs at construction so an invalid
/// payload can never be serialized or sent.
final class GlobePublicEventsSnapshot extends GlobeHostMessage {
  GlobePublicEventsSnapshot({
    required this.revision,
    required List<GlobeEventPayload> events,
    required List<GlobeIncidentPayload> incidents,
  }) : events = List<GlobeEventPayload>.unmodifiable(events),
       incidents = List<GlobeIncidentPayload>.unmodifiable(incidents) {
    _validate();
  }

  final int revision;
  final List<GlobeEventPayload> events;
  final List<GlobeIncidentPayload> incidents;

  void _validate() {
    if (revision < 1 || revision > 1000000000) {
      throw const GlobeContractException(
        "invalid_payload",
        r"$.payload.revision",
        "Expected a positive integer revision.",
      );
    }
    if (events.length > maxGlobeEvents) {
      throw GlobeContractException(
        "limit_exceeded",
        r"$.payload.events",
        "At most $maxGlobeEvents events are accepted.",
      );
    }
    if (incidents.length > maxGlobeIncidents) {
      throw GlobeContractException(
        "limit_exceeded",
        r"$.payload.incidents",
        "At most $maxGlobeIncidents incidents are accepted.",
      );
    }
    final eventIds = <String>{};
    for (var index = 0; index < events.length; index += 1) {
      final event = events[index];
      final path = r"$.payload.events[" "$index]";
      _validateId(event.eventId, "$path.eventId");
      _validateText(event.hazard, "$path.hazard", maxGlobeShortTextLength);
      _validateText(
        event.hazardLabel,
        "$path.hazardLabel",
        maxGlobeShortTextLength,
      );
      _validateText(event.title, "$path.title", maxGlobeTitleLength);
      _validateCoordinate(event.latitude, "$path.latitude", -90, 90);
      _validateCoordinate(event.longitude, "$path.longitude", -180, 180);
      _validateOneOf(
        event.freshness,
        const ["current", "stale", "unknown"],
        "$path.freshness",
      );
      if (event.severity != null) {
        _validateText(
          event.severity!,
          "$path.severity",
          maxGlobeShortTextLength,
        );
      }
      _validateText(
        event.providerId,
        "$path.providerId",
        maxGlobeShortTextLength,
      );
      if (!eventIds.add(event.eventId)) {
        throw GlobeContractException(
          "duplicate_id",
          "$path.eventId",
          "Duplicate event id.",
        );
      }
    }
    final incidentIds = <String>{};
    for (var index = 0; index < incidents.length; index += 1) {
      final incident = incidents[index];
      final path = r"$.payload.incidents[" "$index]";
      _validateId(incident.incidentId, "$path.incidentId");
      _validateText(
        incident.category,
        "$path.category",
        maxGlobeShortTextLength,
      );
      _validateText(
        incident.summary,
        "$path.summary",
        maxGlobeSummaryLength,
      );
      _validateCoordinate(incident.latitude, "$path.latitude", -90, 90);
      _validateCoordinate(
        incident.longitude,
        "$path.longitude",
        -180,
        180,
      );
      _validateOneOf(
        incident.verificationStatus,
        const [
          "unverified",
          "under_review",
          "corroborated",
          "verified",
          "rejected",
          "unknown",
        ],
        "$path.verificationStatus",
      );
      if (incident.estimatedRisk != null) {
        _validateText(
          incident.estimatedRisk!,
          "$path.estimatedRisk",
          maxGlobeShortTextLength,
        );
      }
      if (!incidentIds.add(incident.incidentId)) {
        throw GlobeContractException(
          "duplicate_id",
          "$path.incidentId",
          "Duplicate incident id.",
        );
      }
    }
  }

  @override
  Map<String, Object?> toJson() => {
    "type": "public_events_snapshot",
    "protocolVersion": globeProtocolVersion,
    "payload": {
      "revision": revision,
      "events": events.map((event) => event.toJson()).toList(),
      "incidents": incidents.map((incident) => incident.toJson()).toList(),
    },
  };
}

Map<String, Object?> _requireMap(Object? value, String path) {
  if (value is Map<String, Object?>) {
    return value;
  }
  if (value is Map) {
    final converted = <String, Object?>{};
    for (final entry in value.entries) {
      final key = entry.key;
      if (key is! String) {
        throw GlobeContractException(
          "not_an_object",
          path,
          "Object keys must be strings.",
        );
      }
      converted[key] = entry.value;
    }
    return converted;
  }
  throw GlobeContractException(
    "not_an_object",
    path,
    "Expected an object.",
  );
}

void _rejectUnknownKeys(
  Map<String, Object?> map,
  List<String> allowed,
  String path,
) {
  for (final key in map.keys) {
    if (!allowed.contains(key)) {
      throw GlobeContractException(
        "unexpected_field",
        "$path.$key",
        'Field "$key" is not part of the globe contract.',
      );
    }
  }
}

String? _findCredentialField(Object? value, [String path = r"$", int depth = 0]) {
  if (depth > 8) {
    return null;
  }
  if (value is Map) {
    for (final entry in value.entries) {
      final key = entry.key;
      if (key is String &&
          _credentialKeyNames.contains(
            key.toLowerCase().replaceAll(RegExp(r"[^a-z0-9]"), ""),
          )) {
        return "$path.$key";
      }
      final found = _findCredentialField(
        entry.value,
        "$path.${entry.key}",
        depth + 1,
      );
      if (found != null) {
        return found;
      }
    }
    return null;
  }
  if (value is List) {
    for (var index = 0; index < value.length; index += 1) {
      final found = _findCredentialField(
        value[index],
        "$path[$index]",
        depth + 1,
      );
      if (found != null) {
        return found;
      }
    }
  }
  return null;
}

String _readText(Object? value, String path, int maxLength) {
  if (value is! String) {
    throw GlobeContractException("invalid_payload", path, "Expected a string.");
  }
  final trimmed = value.trim();
  if (trimmed.isEmpty || trimmed.length > maxLength) {
    throw GlobeContractException(
      "invalid_payload",
      path,
      "Expected 1-$maxLength non-blank characters.",
    );
  }
  return trimmed;
}

String _readId(Object? value, String path) {
  if (value is! String || !isValidGlobeId(value)) {
    throw GlobeContractException(
      "invalid_id",
      path,
      "Expected 1-$maxGlobeIdLength characters of [A-Za-z0-9._:-].",
    );
  }
  return value;
}

bool isValidGlobeId(String value) =>
    value.isNotEmpty &&
    value.length <= maxGlobeIdLength &&
    _idPattern.hasMatch(value);

bool _readBool(Object? value, String path) {
  if (value is! bool) {
    throw GlobeContractException(
      "invalid_payload",
      path,
      "Expected a boolean.",
    );
  }
  return value;
}

String _readOneOf(Object? value, List<String> allowed, String path) {
  if (value is! String || !allowed.contains(value)) {
    throw GlobeContractException(
      "invalid_payload",
      path,
      "Expected one of: ${allowed.join(", ")}.",
    );
  }
  return value;
}

(double, double) _readCoordinates(
  Object? latitude,
  Object? longitude,
  String path,
) {
  return (
    _readCoordinate(latitude, "$path.latitude", -90, 90),
    _readCoordinate(longitude, "$path.longitude", -180, 180),
  );
}

double _readCoordinate(
  Object? value,
  String path,
  double min,
  double max,
) {
  if (value is! num) {
    throw GlobeContractException(
      "invalid_coordinates",
      path,
      "Expected a finite number.",
    );
  }
  final parsed = value.toDouble();
  if (!parsed.isFinite) {
    throw GlobeContractException(
      "invalid_coordinates",
      path,
      "Expected a finite number.",
    );
  }
  if (parsed < min || parsed > max) {
    throw GlobeContractException(
      "invalid_coordinates",
      path,
      "Expected a value between $min and $max.",
    );
  }
  return parsed;
}

void _validateId(String value, String path) => _readId(value, path);

void _validateText(String value, String path, int maxLength) =>
    _readText(value, path, maxLength);

void _validateCoordinate(
  double value,
  String path,
  double min,
  double max,
) => _readCoordinate(value, path, min, max);

void _validateOneOf(String value, List<String> allowed, String path) =>
    _readOneOf(value, allowed, path);
