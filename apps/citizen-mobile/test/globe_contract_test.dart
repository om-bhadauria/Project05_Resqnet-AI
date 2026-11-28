import "dart:convert";

import "package:flutter_test/flutter_test.dart";
import "package:resqnet_citizen/globe/globe_contract.dart";
import "package:resqnet_citizen/globe/globe_snapshot.dart";
import "package:resqnet_citizen/models/disaster_event.dart";
import "package:resqnet_citizen/models/public_incident.dart";

Map<String, Object?> _moduleMessage(
  String type,
  Map<String, Object?> payload,
) => {"type": type, "protocolVersion": 1, "payload": payload};

void main() {
  group("module message parsing", () {
    test("accepts each initial message type", () {
      final ready = GlobeModuleMessage.parse(
        _moduleMessage("globe_ready", {
          "mapLibreVersion": "6.16.0",
          "webgl": true,
        }),
      );
      expect(ready, isA<GlobeReadyMessage>());
      expect((ready as GlobeReadyMessage).mapLibreVersion, "6.16.0");

      final request = GlobeModuleMessage.parse(
        _moduleMessage("request_public_events", {"reason": "ready"}),
      );
      expect(request, isA<GlobeRequestPublicEventsMessage>());

      final event = GlobeModuleMessage.parse(
        _moduleMessage("select_event", {"eventId": "evt-1"}),
      );
      expect((event as GlobeSelectEventMessage).eventId, "evt-1");

      final incident = GlobeModuleMessage.parse(
        _moduleMessage("select_incident", {"incidentId": "inc-1"}),
      );
      expect(
        (incident as GlobeSelectIncidentMessage).incidentId,
        "inc-1",
      );

      final location = GlobeModuleMessage.parse(
        _moduleMessage("select_location", {
          "latitude": 21.1,
          "longitude": 78.2,
        }),
      );
      expect(
        (location as GlobeSelectLocationMessage).latitude,
        closeTo(21.1, 1e-9),
      );
      expect(location.longitude, closeTo(78.2, 1e-9));

      final error = GlobeModuleMessage.parse(
        _moduleMessage("globe_error", {
          "code": "webgl_unavailable",
          "message": "No WebGL context.",
        }),
      );
      expect((error as GlobeErrorMessage).code, "webgl_unavailable");
    });

    test("rejects unknown types, versions, and extra fields", () {
      expect(
        () => GlobeModuleMessage.parse(
          _moduleMessage("call_any_method", {}),
        ),
        throwsA(
          isA<GlobeContractException>().having(
            (error) => error.code,
            "code",
            "unknown_type",
          ),
        ),
      );

      expect(
        () => GlobeModuleMessage.parse({
          "type": "select_event",
          "protocolVersion": 2,
          "payload": {"eventId": "evt-1"},
        }),
        throwsA(
          isA<GlobeContractException>().having(
            (error) => error.code,
            "code",
            "unsupported_protocol",
          ),
        ),
      );

      expect(
        () => GlobeModuleMessage.parse(
          _moduleMessage("select_event", {
            "eventId": "evt-1",
            "chain": "other",
          }),
        ),
        throwsA(
          isA<GlobeContractException>().having(
            (error) => error.code,
            "code",
            "unexpected_field",
          ),
        ),
      );
    });

    test("rejects invalid coordinates", () {
      final payloads = <Map<String, Object?>>[
        {"latitude": 91.0, "longitude": 0.0},
        {"latitude": -91.0, "longitude": 0.0},
        {"latitude": 0.0, "longitude": 180.5},
        {"latitude": 0.0, "longitude": -180.5},
        {"latitude": double.nan, "longitude": 0.0},
        {"latitude": 0.0, "longitude": double.infinity},
        {"latitude": "12", "longitude": 0.0},
      ];
      for (final payload in payloads) {
        expect(
          () => GlobeModuleMessage.parse(
            _moduleMessage("select_location", payload),
          ),
          throwsA(
            isA<GlobeContractException>().having(
              (error) => error.code,
              "code",
              "invalid_coordinates",
            ),
          ),
          reason: "$payload",
        );
      }
    });

    test("rejects credential-like fields and invalid ids", () {
      expect(
        () => GlobeModuleMessage.parse(
          _moduleMessage("select_event", {
            "eventId": "evt-1",
            "access_token": "secret",
          }),
        ),
        throwsA(
          isA<GlobeContractException>().having(
            (error) => error.code,
            "code",
            "credential_field",
          ),
        ),
      );

      expect(
        () => GlobeModuleMessage.parse({
          "type": "select_event",
          "protocolVersion": 1,
          "payload": {"eventId": "evt-1"},
          "authorization": "Bearer secret",
        }),
        throwsA(
          isA<GlobeContractException>().having(
            (error) => error.code,
            "code",
            "credential_field",
          ),
        ),
      );

      expect(
        () => GlobeModuleMessage.parse(
          _moduleMessage("select_event", {"eventId": "e" * 65}),
        ),
        throwsA(
          isA<GlobeContractException>().having(
            (error) => error.code,
            "code",
            "invalid_id",
          ),
        ),
      );
    });

    test("parses JSON strings and rejects malformed JSON", () {
      final parsed = GlobeModuleMessage.fromJson(
        jsonEncode(_moduleMessage("select_event", {"eventId": "evt-1"})),
      );
      expect(parsed, isA<GlobeSelectEventMessage>());

      expect(
        () => GlobeModuleMessage.fromJson("{not json"),
        throwsA(
          isA<GlobeContractException>().having(
            (error) => error.code,
            "code",
            "invalid_json",
          ),
        ),
      );
    });
  });

  group("snapshot building", () {
    test("maps only plottable public records and keeps demo labels", () {
      final snapshot = buildPublicEventsSnapshot(
        revision: 3,
        events: [
          _event(),
          _event(id: "evt-no-coords", latitude: null, longitude: null),
          _event(id: "bad id"),
        ],
        incidents: [
          _incident(),
          _incident(id: "inc-rejected", verificationStatus: "rejected"),
          _incident(id: "inc-no-coords", latitude: null, longitude: null),
          _incident(id: "inc-demo", isDemo: true),
        ],
      );

      expect(snapshot.revision, 3);
      expect(
        snapshot.events.map((event) => event.eventId),
        ["evt-1"],
      );
      expect(
        snapshot.incidents.map((incident) => incident.incidentId),
        ["inc-1", "inc-demo"],
      );
      expect(snapshot.events.single.latitude, closeTo(21.1, 1e-9));
      expect(snapshot.events.single.freshness, "current");
      expect(snapshot.events.single.providerId, "GDACS");
      expect(snapshot.incidents.last.isDemo, isTrue);
      expect(snapshot.incidents.first.estimatedRisk, "elevated");
    });

    test("normalizes unknown values and bounds text", () {
      final snapshot = buildPublicEventsSnapshot(
        revision: 1,
        events: [
          _event(
            freshness: "unexpected",
            title: "T" * 400,
            hazardLabel: "",
          ),
        ],
        incidents: [
          _incident(verificationStatus: "not-a-status", estimatedRisk: ""),
        ],
      );
      final event = snapshot.events.single;
      expect(event.freshness, "unknown");
      expect(event.title.length, maxGlobeTitleLength);
      expect(event.hazardLabel, isNotEmpty);
      final incident = snapshot.incidents.single;
      expect(incident.verificationStatus, "unknown");
      expect(incident.estimatedRisk, isNull);
    });

    test("caps events and incidents at the contract limits", () {
      final snapshot = buildPublicEventsSnapshot(
        revision: 1,
        events: List.generate(
          maxGlobeEvents + 5,
          (index) => _event(id: "evt-$index"),
        ),
        incidents: List.generate(
          maxGlobeIncidents + 5,
          (index) => _incident(id: "inc-$index"),
        ),
      );
      expect(snapshot.events.length, maxGlobeEvents);
      expect(snapshot.incidents.length, maxGlobeIncidents);
    });

    test("serializes the host envelope without credential fields", () {
      final snapshot = buildPublicEventsSnapshot(
        revision: 1,
        events: [_event()],
        incidents: [_incident()],
      );
      final json = snapshot.toJson();
      expect(json["type"], "public_events_snapshot");
      expect(json["protocolVersion"], globeProtocolVersion);
      final payload = json["payload"] as Map<String, Object?>;
      expect(payload["revision"], 1);
      expect((payload["events"] as List).length, 1);
      expect(_containsCredentialKey(json), isFalse);
    });

    test("snapshot constructor rejects invalid revisions and duplicates", () {
      expect(
        () => GlobePublicEventsSnapshot(
          revision: 0,
          events: const [],
          incidents: const [],
        ),
        throwsA(
          isA<GlobeContractException>().having(
            (error) => error.code,
            "code",
            "invalid_payload",
          ),
        ),
      );

      final duplicate = GlobeEventPayload(
        eventId: "evt-1",
        hazard: "flood",
        hazardLabel: "Flood",
        title: "Flood",
        latitude: 1,
        longitude: 1,
        freshness: "current",
        severity: null,
        providerId: "gdacs",
      );
      expect(
        () => GlobePublicEventsSnapshot(
          revision: 1,
          events: [duplicate, duplicate],
          incidents: const [],
        ),
        throwsA(
          isA<GlobeContractException>().having(
            (error) => error.code,
            "code",
            "duplicate_id",
          ),
        ),
      );
    });
  });
}

DisasterEvent _event({
  String id = "evt-1",
  double? latitude = 21.1,
  double? longitude = 78.2,
  String freshness = "current",
  String title = "Flood near the river",
  String hazardLabel = "Flood",
}) {
  final timestamp = DateTime.utc(2026, 10, 1, 12);
  return DisasterEvent(
    id: id,
    hazard: "flood",
    hazardLabel: hazardLabel,
    title: title,
    firstDetectedAt: timestamp,
    lastUpdatedAt: timestamp,
    verificationStatus: "unknown",
    freshness: freshness,
    sources: const [
      EventSourceInfo(providerName: "GDACS", isPrimary: true),
    ],
    latitude: latitude,
    longitude: longitude,
  );
}

PublicIncident _incident({
  String id = "inc-1",
  double? latitude = 19.1,
  double? longitude = 72.9,
  String verificationStatus = "unverified",
  String estimatedRisk = "elevated",
  bool isDemo = false,
}) {
  final timestamp = DateTime.utc(2026, 10, 1, 12);
  return PublicIncident(
    id: id,
    category: "flood",
    summary: "Water entering homes",
    locationLabel: "Approximate area",
    precision: "approximate",
    observedAt: timestamp,
    reportedAt: timestamp,
    observedStatus: "observed",
    estimatedRisk: estimatedRisk,
    verificationStatus: verificationStatus,
    dataClassification: isDemo
        ? PublicIncidentClassification.demo
        : PublicIncidentClassification.operational,
    latitude: latitude,
    longitude: longitude,
  );
}

bool _containsCredentialKey(Object? value) {
  if (value is Map) {
    for (final entry in value.entries) {
      final key = entry.key.toString().toLowerCase().replaceAll(
        RegExp(r"[^a-z0-9]"),
        "",
      );
      if (key.contains("token") ||
          key.contains("authorization") ||
          key.contains("password") ||
          key.contains("secret")) {
        return true;
      }
      if (_containsCredentialKey(entry.value)) {
        return true;
      }
    }
  } else if (value is List) {
    for (final item in value) {
      if (_containsCredentialKey(item)) {
        return true;
      }
    }
  }
  return false;
}
