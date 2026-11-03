import "package:flutter_test/flutter_test.dart";
import "package:resqnet_citizen/globe/globe_bridge.dart";
import "package:resqnet_citizen/globe/globe_contract.dart";

GlobePublicEventsSnapshot _snapshot({int revision = 1}) => GlobePublicEventsSnapshot(
  revision: revision,
  events: const [
    GlobeEventPayload(
      eventId: "evt-1",
      hazard: "flood",
      hazardLabel: "Flood",
      title: "Flood near the river",
      latitude: 21.1,
      longitude: 78.2,
      freshness: "current",
      severity: "Orange",
      providerId: "gdacs",
    ),
  ],
  incidents: const [
    GlobeIncidentPayload(
      incidentId: "inc-1",
      category: "flood",
      summary: "Water entering homes",
      latitude: 19.1,
      longitude: 72.9,
      verificationStatus: "unverified",
      estimatedRisk: "elevated",
      isDemo: false,
    ),
  ],
);

void main() {
  test("dispatches validated module messages and rejects unknown types", () {
    final received = <GlobeModuleMessage>[];
    final rejections = <GlobeContractException>[];
    final bridge = GlobeBridge(
      send: (_) {},
      onMessage: received.add,
      onRejected: rejections.add,
    );

    expect(
      bridge.handleIncoming({
        "type": "select_event",
        "protocolVersion": 1,
        "payload": {"eventId": "evt-1"},
      }),
      isTrue,
    );
    expect(received.single, isA<GlobeSelectEventMessage>());

    expect(
      bridge.handleIncoming({
        "type": "call_any_method",
        "protocolVersion": 1,
        "payload": {},
      }),
      isFalse,
    );
    expect(rejections.single.code, "unknown_type");
    expect(received.length, 1);
  });

  test("rejects invalid coordinates and credentials from the module", () {
    final received = <GlobeModuleMessage>[];
    final rejections = <GlobeContractException>[];
    final bridge = GlobeBridge(
      send: (_) {},
      onMessage: received.add,
      onRejected: rejections.add,
    );

    expect(
      bridge.handleIncoming(
        '{"type":"select_location","protocolVersion":1,'
        '"payload":{"latitude":120,"longitude":0}}',
      ),
      isFalse,
    );
    expect(rejections.last.code, "invalid_coordinates");

    expect(
      bridge.handleIncoming({
        "type": "select_event",
        "protocolVersion": 1,
        "payload": {"eventId": "evt-1", "access_token": "secret"},
      }),
      isFalse,
    );
    expect(rejections.last.code, "credential_field");
    expect(received, isEmpty);
  });

  test("serializes validated snapshots and never emits credential fields", () {
    final sent = <String>[];
    final bridge = GlobeBridge(send: sent.add);

    expect(bridge.sendMessage(_snapshot(revision: 4)), isTrue);
    expect(sent.length, 1);
    expect(sent.single, contains('"type":"public_events_snapshot"'));
    expect(sent.single, contains('"protocolVersion":1'));
    expect(sent.single, contains('"revision":4'));
    expect(sent.single, contains('"incidentId":"inc-1"'));
    expect(sent.single.toLowerCase(), isNot(contains("token")));
    expect(sent.single.toLowerCase(), isNot(contains("authorization")));
  });

  test("a rejected module message is never dispatched", () {
    final received = <GlobeModuleMessage>[];
    final bridge = GlobeBridge(send: (_) {}, onMessage: received.add);

    expect(bridge.handleIncoming("{not json"), isFalse);
    expect(bridge.handleIncoming({"type": "globe_ready"}), isFalse);
    expect(received, isEmpty);
  });

  test("dispose stops inbound and outbound traffic", () {
    final sent = <String>[];
    final received = <GlobeModuleMessage>[];
    final bridge = GlobeBridge(send: sent.add, onMessage: received.add);

    bridge.dispose();

    expect(
      bridge.handleIncoming({
        "type": "select_event",
        "protocolVersion": 1,
        "payload": {"eventId": "evt-1"},
      }),
      isFalse,
    );
    expect(bridge.sendMessage(_snapshot()), isFalse);
    expect(sent, isEmpty);
    expect(received, isEmpty);
    expect(bridge.isDisposed, isTrue);
  });
}
