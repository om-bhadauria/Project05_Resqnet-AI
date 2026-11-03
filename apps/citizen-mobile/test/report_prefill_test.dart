import "package:flutter/material.dart";
import "package:flutter_test/flutter_test.dart";
import "package:resqnet_citizen/features/reporting/incident_report_screen.dart";
import "package:resqnet_citizen/globe/globe_location.dart";
import "package:resqnet_citizen/services/session_manager.dart";
import "package:resqnet_citizen/services/session_store.dart";

import "support/fakes.dart";

const GlobeLocation _point = GlobeLocation(
  latitude: 12.9716,
  longitude: 77.5946,
);

String _fieldText(WidgetTester tester, String key) {
  return tester
      .widget<TextFormField>(find.byKey(Key(key)))
      .controller!
      .text;
}

Future<FakeReportGateway> _pumpForm(
  WidgetTester tester, {
  required ValueNotifier<GlobeLocation?> pending,
}) async {
  final gateway = FakeReportGateway();
  final manager = SessionManager(
    gateway: gateway,
    store: InMemorySessionStore(initial: sampleSession()),
    clock: () => testNow,
  );
  addTearDown(manager.dispose);
  await manager.restore();

  await tester.binding.setSurfaceSize(const Size(400, 1800));
  addTearDown(() => tester.binding.setSurfaceSize(null));
  await tester.pumpWidget(
    MaterialApp(
      home: Scaffold(
        body: IncidentReportScreen(
          gateway: gateway,
          sessionManager: manager,
          locationService: FakeLocationService(),
          cameraService: FakeCameraService(),
          evidenceRepository: FakeIncidentEvidenceRepository(),
          onViewStatus: (_) {},
          pendingLocation: pending,
        ),
      ),
    ),
  );
  await tester.pumpAndSettle();
  return gateway;
}

void main() {
  testWidgets("a confirmed globe point prefills empty coordinates without submitting", (
    tester,
  ) async {
    final pending = ValueNotifier<GlobeLocation?>(null);
    addTearDown(pending.dispose);
    final gateway = await _pumpForm(tester, pending: pending);

    pending.value = _point;
    await tester.pumpAndSettle();

    expect(_fieldText(tester, "latitudeField"), "12.97160");
    expect(_fieldText(tester, "longitudeField"), "77.59460");
    expect(find.byKey(const Key("reportGlobeLocationNotice")), findsOneWidget);
    expect(find.textContaining("nothing has been sent"), findsOneWidget);
    expect(pending.value, isNull);
    expect(gateway.submitCalls, 0);
  });

  testWidgets("the same point is reported again without a replace dialog", (
    tester,
  ) async {
    final pending = ValueNotifier<GlobeLocation?>(null);
    addTearDown(pending.dispose);
    await _pumpForm(tester, pending: pending);

    await tester.enterText(
      find.byKey(const Key("latitudeField")),
      "12.97160",
    );
    await tester.enterText(
      find.byKey(const Key("longitudeField")),
      "77.59460",
    );
    pending.value = _point;
    await tester.pumpAndSettle();

    expect(find.byKey(const Key("globeReplaceLocationDialog")), findsNothing);
    expect(find.byKey(const Key("reportGlobeLocationNotice")), findsOneWidget);
    expect(_fieldText(tester, "latitudeField"), "12.97160");
  });

  testWidgets("entered coordinates need confirmation before replacement", (
    tester,
  ) async {
    final pending = ValueNotifier<GlobeLocation?>(null);
    addTearDown(pending.dispose);
    await _pumpForm(tester, pending: pending);

    await tester.enterText(find.byKey(const Key("latitudeField")), "1.0");
    await tester.enterText(find.byKey(const Key("longitudeField")), "2.0");

    pending.value = _point;
    await tester.pumpAndSettle();
    expect(find.byKey(const Key("globeReplaceLocationDialog")), findsOneWidget);

    await tester.tap(find.byKey(const Key("globeKeepCoordinates")));
    await tester.pumpAndSettle();
    expect(_fieldText(tester, "latitudeField"), "1.0");
    expect(_fieldText(tester, "longitudeField"), "2.0");
    expect(find.byKey(const Key("reportGlobeLocationNotice")), findsNothing);

    pending.value = _point;
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key("globeReplaceCoordinates")));
    await tester.pumpAndSettle();

    expect(_fieldText(tester, "latitudeField"), "12.97160");
    expect(_fieldText(tester, "longitudeField"), "77.59460");
    expect(find.byKey(const Key("reportGlobeLocationNotice")), findsOneWidget);
  });

  testWidgets("submitting uses the prefilled point and clears the notice", (
    tester,
  ) async {
    final pending = ValueNotifier<GlobeLocation?>(null);
    addTearDown(pending.dispose);
    final gateway = await _pumpForm(tester, pending: pending);

    pending.value = _point;
    await tester.pumpAndSettle();
    await tester.enterText(
      find.byKey(const Key("descriptionField")),
      "Floodwater above the kerb near the underpass.",
    );
    await tester.tap(find.byKey(const Key("submitButton")));
    await tester.pumpAndSettle();

    expect(gateway.submitCalls, 1);
    expect(gateway.lastDraft?.latitude, 12.9716);
    expect(gateway.lastDraft?.longitude, 77.5946);
    expect(gateway.lastToken, "stored-token");
    expect(find.byKey(const Key("reportFeedback")), findsOneWidget);
    expect(find.textContaining("Operational report submitted"), findsOneWidget);
    expect(find.byKey(const Key("reportGlobeLocationNotice")), findsNothing);
    expect(_fieldText(tester, "latitudeField"), isEmpty);
    expect(_fieldText(tester, "longitudeField"), isEmpty);
  });
}
