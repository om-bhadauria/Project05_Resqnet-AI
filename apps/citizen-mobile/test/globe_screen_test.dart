import "dart:convert";

import "package:flutter/material.dart";
import "package:flutter_test/flutter_test.dart";
import "package:resqnet_citizen/app/theme.dart";
import "package:resqnet_citizen/features/globe/globe_screen.dart";
import "package:resqnet_citizen/globe/globe_location.dart";
import "package:resqnet_citizen/globe/globe_web_host.dart";

import "support/fakes.dart";

const String _readyMessage =
    '{"type":"globe_ready","protocolVersion":1,'
    '"payload":{"mapLibreVersion":"6.16.0","webgl":true}}';
const String _requestMessage =
    '{"type":"request_public_events","protocolVersion":1,'
    '"payload":{"reason":"ready"}}';
const String _selectEventMessage =
    '{"type":"select_event","protocolVersion":1,'
    '"payload":{"eventId":"evt-1"}}';
const String _selectIncidentMessage =
    '{"type":"select_incident","protocolVersion":1,'
    '"payload":{"incidentId":"incident-1"}}';
const String _selectLocationMessage =
    '{"type":"select_location","protocolVersion":1,'
    '"payload":{"latitude":12.5,"longitude":77.25}}';

Widget _globe({
  required GlobeWebHostFactory hostFactory,
  bool isDemo = false,
  ValueChanged<String>? onOpenEvent,
  ValueChanged<String>? onOpenIncident,
  ValueChanged<GlobeLocation>? onUseLocation,
}) {
  return MaterialApp(
    theme: buildCitizenTheme(),
    home: GlobeScreen(
      eventRepository: FakeEventRepository(items: [sampleEvent()]),
      incidentRepository: FakeIncidentReadRepository(items: [sampleIncident()]),
      isDemo: isDemo,
      onOpenEvent: onOpenEvent ?? (_) {},
      onOpenIncident: onOpenIncident ?? (_) {},
      onUseLocation: onUseLocation ?? (_) {},
      hostFactory: hostFactory,
    ),
  );
}

class _GlobeLauncher extends StatelessWidget {
  const _GlobeLauncher({
    required this.hostFactory,
    required this.onUseLocation,
  });

  final GlobeWebHostFactory hostFactory;
  final ValueChanged<GlobeLocation> onUseLocation;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: Center(
        child: TextButton(
          key: const Key("openGlobe"),
          onPressed: () {
            Navigator.of(context).push(
              MaterialPageRoute<void>(
                builder: (_) => GlobeScreen(
                  eventRepository: FakeEventRepository(items: [sampleEvent()]),
                  incidentRepository: FakeIncidentReadRepository(
                    items: [sampleIncident()],
                  ),
                  isDemo: false,
                  onOpenEvent: (_) {},
                  onOpenIncident: (_) {},
                  onUseLocation: onUseLocation,
                  hostFactory: hostFactory,
                ),
              ),
            );
          },
          child: const Text("Open globe"),
        ),
      ),
    );
  }
}

Future<void> _pumpGlobe(
  WidgetTester tester, {
  required FakeGlobeHostFactory factory,
  bool isDemo = false,
  ValueChanged<String>? onOpenEvent,
  ValueChanged<String>? onOpenIncident,
  ValueChanged<GlobeLocation>? onUseLocation,
}) async {
  await tester.binding.setSurfaceSize(const Size(390, 844));
  addTearDown(() => tester.binding.setSurfaceSize(null));
  await tester.pumpWidget(
    _globe(
      hostFactory: factory.call,
      isDemo: isDemo,
      onOpenEvent: onOpenEvent,
      onOpenIncident: onOpenIncident,
      onUseLocation: onUseLocation,
    ),
  );
  await tester.pumpAndSettle();
}

void main() {
  testWidgets("loads the packaged page and shows readiness only after globe_ready", (
    tester,
  ) async {
    final factory = FakeGlobeHostFactory();
    await _pumpGlobe(tester, factory: factory);

    expect(factory.hosts, hasLength(1));
    expect(factory.last.loadCalls, 1);
    expect(find.byKey(const Key("fakeGlobeView")), findsOneWidget);
    expect(find.byKey(const Key("globeReadyBadge")), findsNothing);

    factory.last.onMessage(_readyMessage);
    await tester.pump();

    expect(find.byKey(const Key("globeReadyBadge")), findsOneWidget);
    expect(find.byKey(const Key("globeDataStatus")), findsOneWidget);
    expect(find.textContaining("0 official events"), findsOneWidget);
  });

  testWidgets("request_public_events delivers a validated snapshot to the host", (
    tester,
  ) async {
    final factory = FakeGlobeHostFactory();
    await _pumpGlobe(tester, factory: factory);

    factory.last.onMessage(_readyMessage);
    factory.last.onMessage(_requestMessage);
    await tester.pumpAndSettle();

    expect(factory.last.sent, hasLength(1));
    final decoded =
        jsonDecode(factory.last.sent.single) as Map<String, dynamic>;
    expect(decoded["type"], "public_events_snapshot");
    final payload = decoded["payload"] as Map<String, dynamic>;
    expect((payload["events"] as List), hasLength(1));
    expect((payload["incidents"] as List), hasLength(1));
    expect(find.text("1 official events · 1 public reports"), findsOneWidget);

    // The host receives a snapshot only; no credentials are ever included.
    final lower = factory.last.sent.single.toLowerCase();
    expect(lower, isNot(contains("token")));
    expect(lower, isNot(contains("authorization")));
  });

  testWidgets("event and incident selections open native detail", (tester) async {
    final factory = FakeGlobeHostFactory();
    final openedEvents = <String>[];
    final openedIncidents = <String>[];
    await _pumpGlobe(
      tester,
      factory: factory,
      onOpenEvent: openedEvents.add,
      onOpenIncident: openedIncidents.add,
    );

    factory.last.onMessage(_readyMessage);
    factory.last.onMessage(_selectEventMessage);
    factory.last.onMessage(_selectIncidentMessage);
    await tester.pump();

    expect(openedEvents, ["evt-1"]);
    expect(openedIncidents, ["incident-1"]);
  });

  testWidgets("malformed and credential-bearing messages are rejected", (
    tester,
  ) async {
    final factory = FakeGlobeHostFactory();
    final openedEvents = <String>[];
    await _pumpGlobe(tester, factory: factory, onOpenEvent: openedEvents.add);

    factory.last.onMessage(_readyMessage);
    factory.last.onMessage("{not json");
    factory.last.onMessage(
      jsonEncode({
        "type": "select_event",
        "protocolVersion": 1,
        "payload": {"eventId": "evt-1", "access_token": "secret"},
      }),
    );
    await tester.pump();

    expect(openedEvents, isEmpty);
    expect(find.byKey(const Key("globeDataNotice")), findsOneWidget);
    expect(
      find.textContaining("credential-like field"),
      findsOneWidget,
    );
  });

  testWidgets("a location selection is confirmed before it leaves the globe", (
    tester,
  ) async {
    final factory = FakeGlobeHostFactory();
    final locations = <GlobeLocation>[];
    await tester.binding.setSurfaceSize(const Size(390, 844));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(
      MaterialApp(
        theme: buildCitizenTheme(),
        home: _GlobeLauncher(
          hostFactory: factory.call,
          onUseLocation: locations.add,
        ),
      ),
    );

    await tester.tap(find.byKey(const Key("openGlobe")));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key("globeScreen")), findsOneWidget);

    factory.last.onMessage(_readyMessage);
    factory.last.onMessage(_selectLocationMessage);
    await tester.pumpAndSettle();

    expect(find.byKey(const Key("globeLocationSheet")), findsOneWidget);
    expect(find.textContaining("12.50000, 77.25000"), findsOneWidget);

    await tester.tap(find.byKey(const Key("globeCancelLocationButton")));
    await tester.pumpAndSettle();
    expect(locations, isEmpty);
    expect(find.byKey(const Key("globeScreen")), findsOneWidget);

    factory.last.onMessage(_selectLocationMessage);
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key("globeUseLocationButton")));
    await tester.pumpAndSettle();

    expect(locations.single.latitude, 12.5);
    expect(locations.single.longitude, 77.25);
    expect(find.byKey(const Key("globeScreen")), findsNothing);
  });

  testWidgets("invalid coordinates from the module never open the sheet", (
    tester,
  ) async {
    final factory = FakeGlobeHostFactory();
    await _pumpGlobe(tester, factory: factory);

    factory.last.onMessage(_readyMessage);
    factory.last.onMessage(
      '{"type":"select_location","protocolVersion":1,'
      '"payload":{"latitude":120,"longitude":0}}',
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const Key("globeLocationSheet")), findsNothing);
  });

  testWidgets("a native renderer failure shows a retry state that recreates the host", (
    tester,
  ) async {
    final factory = FakeGlobeHostFactory();
    await _pumpGlobe(tester, factory: factory);

    factory.last.onNativeEvent(
      const GlobeNativeEvent(type: GlobeNativeEventType.loadError, code: -2),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const Key("globeFailure")), findsOneWidget);
    expect(find.textContaining("WebView error -2"), findsOneWidget);

    await tester.tap(find.byKey(const Key("globeRetryButton")));
    await tester.pumpAndSettle();

    expect(factory.hosts, hasLength(2));
    expect(factory.hosts.first.disposeCalls, 1);
    expect(factory.last.loadCalls, 1);
    expect(find.byKey(const Key("globeFailure")), findsNothing);
  });

  testWidgets("no readiness before the timeout becomes an honest failure", (
    tester,
  ) async {
    final factory = FakeGlobeHostFactory();
    await _pumpGlobe(tester, factory: factory);

    await tester.pump(const Duration(seconds: 26));

    expect(find.byKey(const Key("globeFailure")), findsOneWidget);
    expect(find.textContaining("did not finish loading"), findsOneWidget);
  });

  testWidgets("demo mode never creates a WebView", (tester) async {
    final factory = FakeGlobeHostFactory();
    await _pumpGlobe(tester, factory: factory, isDemo: true);

    expect(factory.hosts, isEmpty);
    expect(find.byKey(const Key("globeDemoUnavailable")), findsOneWidget);
    expect(find.textContaining("DEMO MODE"), findsOneWidget);
  });
}
