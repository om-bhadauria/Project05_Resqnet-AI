import "package:flutter_test/flutter_test.dart";
import "package:resqnet_citizen/core/formatters.dart";
import "package:resqnet_citizen/models/disaster_event.dart";
import "package:resqnet_citizen/models/public_incident.dart";
import "package:resqnet_citizen/models/session.dart";

import "support/fakes.dart";

void main() {
  group("CitizenSession", () {
    test("round-trips without exposing the token in toString", () {
      final session = sampleSession();

      final restored = CitizenSession.fromJson(session.toJson());

      expect(restored, isNotNull);
      expect(restored!.accessToken, "stored-token");
      expect(restored.email, "citizen@example.test");
      expect(restored.role, "citizen");
      expect(session.toString(), isNot(contains("stored-token")));
      expect(session.toString(), contains("citizen@example.test"));
    });

    test("rejects malformed, missing-token and non-citizen records", () {
      expect(CitizenSession.fromJson(const {}), isNull);
      expect(
        CitizenSession.fromJson(const {
          "access_token": "",
          "email": "a@b.test",
          "role": "citizen",
          "expires_at": "2030-01-01T00:00:00Z",
        }),
        isNull,
      );
      expect(
        CitizenSession.fromJson(const {
          "access_token": "token",
          "email": "a@b.test",
          "role": "verifier",
          "expires_at": "2030-01-01T00:00:00Z",
        }),
        isNull,
      );
      expect(
        CitizenSession.fromJson(const {
          "access_token": "token",
          "email": "a@b.test",
          "role": "citizen",
          "expires_at": "not-a-date",
        }),
        isNull,
      );
    });

    test("detects expiry at the boundary", () {
      final session = sampleSession();

      expect(session.isExpiredAt(testNow), isFalse);
      expect(
        session.isExpiredAt(session.expiresAt),
        isTrue,
      );
    });
  });

  group("PublicIncident", () {
    test("parses the privacy-reduced public projection", () {
      final incident = sampleIncident();

      expect(incident.id, "incident-1");
      expect(incident.categoryLabel, "Flood");
      expect(incident.verificationLabel, "Unverified");
      expect(incident.observedStatusLabel, "Active");
      expect(incident.riskLabel, "Estimated risk: High");
      expect(incident.locationSummary, contains("~1100 m precision"));
      expect(
        incident.dataClassification,
        PublicIncidentClassification.operational,
      );
      expect(incident.isDemo, isFalse);
      expect(incident.observedAt.isUtc, isTrue);
    });

    test("recognizes demo classification", () {
      final incident = PublicIncident.fromJson({
        ...sampleIncidentJson(),
        "is_demo": false,
        "data_classification": "demo",
      });

      expect(
        incident.dataClassification,
        PublicIncidentClassification.demo,
      );
      expect(incident.isDemo, isTrue);
    });

    test("parses an explicit operational classification", () {
      final incident = PublicIncident.fromJson({
        ...sampleIncidentJson(),
        "is_demo": false,
        "data_classification": "operational",
      });

      expect(
        incident.dataClassification,
        PublicIncidentClassification.operational,
      );
      expect(incident.isDemo, isFalse);
    });

    test("defaults a missing classification to demo", () {
      final json = sampleIncidentJson();
      json.remove("data_classification");

      final incident = PublicIncident.fromJson(json);

      expect(
        incident.dataClassification,
        PublicIncidentClassification.demo,
      );
      expect(incident.isDemo, isTrue);
    });

    test("defaults an invalid classification to demo", () {
      for (final value in <Object?>["live", "", " demo", 1, null]) {
        final incident = PublicIncident.fromJson({
          ...sampleIncidentJson(),
          "data_classification": value,
        });

        expect(
          incident.dataClassification,
          PublicIncidentClassification.demo,
          reason: "unexpected classification for $value",
        );
        expect(incident.isDemo, isTrue);
      }
    });

    test("is_demo true overrides a contradictory operational classification",
        () {
      final incident = PublicIncident.fromJson({
        ...sampleIncidentJson(),
        "is_demo": true,
        "data_classification": "operational",
      });

      expect(
        incident.dataClassification,
        PublicIncidentClassification.demo,
      );
      expect(incident.isDemo, isTrue);
    });

    test("rejects a record without a public location", () {
      final json = sampleIncidentJson();
      json.remove("location");

      expect(
        () => PublicIncident.fromJson(json),
        throwsA(isA<FormatException>()),
      );
    });
  });

  group("DisasterEvent", () {
    test("keeps source attribution and hazard labels", () {
      final event = sampleEvent();

      expect(event.hazardLabel, "Flood");
      expect(event.sourceName, "GDACS");
      expect(
        event.sourceAttribution,
        "Global Disaster Alert and Coordination System",
      );
      expect(event.severityLabel, "Source severity: Red");
      expect(event.locationLabel, "Central District");
      expect(event.timeLabel, contains("2026"));
    });

    test("does not invent a severity when the source omits it", () {
      final event = sampleEvent(sourceSeverity: null);

      expect(event.severityLabel, "Severity not reported");
    });

    test("computes pagination availability from meta total", () {
      const page = EventFeedPage(
        items: [],
        total: 40,
        limit: 20,
        offset: 0,
      );

      expect(page.hasMore, isTrue);
    });
  });

  test("titleCaseToken formats backend tokens", () {
    expect(titleCaseToken("under_review"), "Under Review");
    expect(titleCaseToken("flood"), "Flood");
  });
}
