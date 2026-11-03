import "dart:convert";

import "package:flutter_test/flutter_test.dart";
import "package:resqnet_citizen/core/api_client.dart";
import "package:resqnet_citizen/globe/globe_bridge.dart";
import "package:resqnet_citizen/globe/globe_contract.dart";
import "package:resqnet_citizen/globe/globe_location.dart";
import "package:resqnet_citizen/globe/globe_session.dart";

import "support/fakes.dart";

class _Harness {
  _Harness({
    FakeEventRepository? events,
    FakeIncidentReadRepository? incidents,
  }) {
    session = GlobeSession(
      eventRepository: events ?? FakeEventRepository(items: [sampleEvent()]),
      incidentRepository:
          incidents ??
          FakeIncidentReadRepository(items: [sampleIncident()]),
      bridge: GlobeBridge(
        send: sent.add,
        onRejected: (error) => rejectedCodes.add(error.code),
      ),
      onOpenEvent: openedEvents.add,
      onOpenIncident: openedIncidents.add,
      onSelectLocation: locations.add,
    );
  }

  final List<String> sent = [];
  final List<String> rejectedCodes = [];
  final List<String> openedEvents = [];
  final List<String> openedIncidents = [];
  final List<GlobeLocation> locations = [];
  late final GlobeSession session;

  void dispose() => session.dispose();
}

void main() {
  test("globe_ready marks the session ready", () {
    final harness = _Harness();
    addTearDown(harness.dispose);

    expect(harness.session.isReady, isFalse);
    harness.session.handleMessage(
      const GlobeReadyMessage(mapLibreVersion: "6.16.0", webgl: true),
    );

    expect(harness.session.isReady, isTrue);
    expect(harness.session.failureMessage, isNull);
  });

  test("request_public_events sends one validated snapshot without credentials", () async {
    final harness = _Harness();
    addTearDown(harness.dispose);

    harness.session.handleMessage(
      const GlobeRequestPublicEventsMessage(reason: "ready"),
    );
    await pumpEventQueue();

    expect(harness.sent, hasLength(1));
    final decoded = jsonDecode(harness.sent.single) as Map<String, dynamic>;
    expect(decoded["type"], "public_events_snapshot");
    expect(decoded["protocolVersion"], globeProtocolVersion);
    final payload = decoded["payload"] as Map<String, dynamic>;
    expect(payload["revision"], 1);
    expect((payload["events"] as List), hasLength(1));
    expect((payload["incidents"] as List), hasLength(1));
    expect(harness.session.revision, 1);
    expect(harness.session.snapshotEventCount, 1);
    expect(harness.session.snapshotIncidentCount, 1);

    final lower = harness.sent.single.toLowerCase();
    expect(lower, isNot(contains("token")));
    expect(lower, isNot(contains("authorization")));
    expect(lower, isNot(contains("password")));
    expect(lower, isNot(contains("email")));
  });

  test("selection messages open native details and offer a location", () {
    final harness = _Harness();
    addTearDown(harness.dispose);

    harness.session.handleMessage(
      const GlobeSelectEventMessage(eventId: "evt-1"),
    );
    harness.session.handleMessage(
      const GlobeSelectIncidentMessage(incidentId: "incident-1"),
    );
    harness.session.handleMessage(
      const GlobeSelectLocationMessage(latitude: 12.5, longitude: 77.25),
    );

    expect(harness.openedEvents, ["evt-1"]);
    expect(harness.openedIncidents, ["incident-1"]);
    expect(harness.locations.single.latitude, 12.5);
    expect(harness.locations.single.longitude, 77.25);
    expect(harness.sent, isEmpty);
  });

  test("globe_error surfaces an honest renderer failure", () {
    final harness = _Harness();
    addTearDown(harness.dispose);

    harness.session.handleMessage(
      const GlobeErrorMessage(
        code: "webgl_unavailable",
        message: "WebGL is not available on this device.",
      ),
    );

    expect(
      harness.session.failureMessage,
      "WebGL is not available on this device.",
    );
  });

  test("a credential-key rejection is recorded and surfaced once", () {
    final harness = _Harness();
    addTearDown(harness.dispose);

    harness.session.handleRejected(
      const GlobeContractException(
        "credential_field",
        r"$.payload.access_token",
        "Credential-like fields are not allowed.",
      ),
    );

    expect(harness.session.lastRejectedCode, "credential_field");
    expect(harness.session.dataNotice, contains("credential-like field"));
  });

  test("both feeds failing sends no snapshot and shows a notice", () async {
    final events = FakeEventRepository(
      error: const ApiException("Unable to reach the RESQNET API."),
    );
    final incidents = FakeIncidentReadRepository(
      listError: const ApiException("Unable to reach the RESQNET API."),
    );
    final harness = _Harness(events: events, incidents: incidents);
    addTearDown(harness.dispose);

    await harness.session.requestSnapshot();

    expect(harness.sent, isEmpty);
    expect(harness.session.revision, 0);
    expect(harness.session.dataNotice, contains("could not be loaded"));
  });

  test("a partial failure still sends the available feed with a notice", () async {
    final events = FakeEventRepository(
      error: const ApiException("Unable to reach the RESQNET API."),
    );
    final harness = _Harness(events: events);
    addTearDown(harness.dispose);

    await harness.session.requestSnapshot();

    expect(harness.sent, hasLength(1));
    final payload =
        (jsonDecode(harness.sent.single) as Map<String, dynamic>)["payload"]
            as Map<String, dynamic>;
    expect(payload["events"], isEmpty);
    expect((payload["incidents"] as List), hasLength(1));
    expect(
      harness.session.dataNotice,
      "Official events could not be loaded. Public reports only.",
    );
  });

  test("an empty public feed still sends a snapshot and states it is empty", () async {
    final harness = _Harness(
      events: FakeEventRepository(items: []),
      incidents: FakeIncidentReadRepository(items: []),
    );
    addTearDown(harness.dispose);

    await harness.session.requestSnapshot();

    expect(harness.sent, hasLength(1));
    expect(harness.session.snapshotEventCount, 0);
    expect(harness.session.snapshotIncidentCount, 0);
    expect(
      harness.session.dataNotice,
      "No official events or public reports are available to display right now.",
    );
  });

  test("a failed renderer state is recorded only once", () {
    final harness = _Harness();
    addTearDown(harness.dispose);

    harness.session.fail("The globe renderer stopped unexpectedly.");
    harness.session.fail("A different message must not replace it.");

    expect(
      harness.session.failureMessage,
      "The globe renderer stopped unexpectedly.",
    );
  });

  test("a disposed session ignores further messages and sends nothing", () async {
    final harness = _Harness();
    harness.session.dispose();

    harness.session.handleMessage(
      const GlobeRequestPublicEventsMessage(reason: "refresh"),
    );
    await pumpEventQueue();

    expect(harness.sent, isEmpty);
  });
}
