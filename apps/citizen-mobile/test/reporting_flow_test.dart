import "package:flutter/material.dart";
import "package:flutter_test/flutter_test.dart";
import "package:resqnet_citizen/models/report.dart";
import "package:resqnet_citizen/services/session_manager.dart";
import "package:resqnet_citizen/services/session_store.dart";

import "support/fakes.dart";

Future<SessionManager> _pumpSignedInForReport(
  WidgetTester tester, {
  required FakeReportGateway gateway,
  required InMemorySessionStore store,
  IncidentRepositoryBundle? incidents,
}) async {
  final manager = SessionManager(
    gateway: gateway,
    store: store,
    clock: () => testNow,
  );
  addTearDown(manager.dispose);
  await pumpCitizenApp(
    tester,
    gateway: gateway,
    sessionStore: store,
    sessionManager: manager,
    eventRepository: FakeEventRepository(),
    incidentRepository:
        incidents?.repository ??
        FakeIncidentReadRepository(items: [sampleIncident(id: "incident-abc")]),
  );
  await openTab(tester, "navReport");
  return manager;
}

class IncidentRepositoryBundle {
  IncidentRepositoryBundle(this.repository);

  final FakeIncidentReadRepository repository;
}

Future<void> _fillReport(WidgetTester tester, {bool withCoordinates = false}) async {
  final description = find.byKey(const Key("descriptionField"));
  await tester.ensureVisible(description);
  await tester.enterText(
    description,
    "Floodwater above the kerb near the underpass.",
  );
  await tester.enterText(
    find.byKey(const Key("locationField")),
    "Central Underpass",
  );
  if (withCoordinates) {
    await tester.enterText(find.byKey(const Key("latitudeField")), "12.9716");
    await tester.enterText(find.byKey(const Key("longitudeField")), "77.5946");
  }
  await tester.ensureVisible(find.byKey(const Key("submitButton")));
  await tester.pumpAndSettle();
  await tester.tap(find.byKey(const Key("submitButton")));
  await tester.pumpAndSettle();
}

Future<void> _scrollReportTo(WidgetTester tester, Finder target) async {
  final list = find.descendant(
    of: find.byKey(const Key("reportScreen")),
    matching: find.byType(ListView),
  );
  await tester.dragUntilVisible(target, list, const Offset(0, -240));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets("client validation keeps the existing reporting form", (
    tester,
  ) async {
    final gateway = FakeReportGateway();
    await _pumpSignedInForReport(
      tester,
      gateway: gateway,
      store: InMemorySessionStore(initial: sampleSession()),
    );

    expect(find.byKey(const Key("reportScreen")), findsOneWidget);
    expect(find.text("Report an observed incident"), findsOneWidget);
    expect(find.text("AUTHENTICATED"), findsOneWidget);

    await tester.ensureVisible(find.byKey(const Key("submitButton")));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key("submitButton")));
    await tester.pumpAndSettle();

    expect(find.text("Enter at least 10 characters."), findsOneWidget);
    expect(gateway.submitCalls, 0);
  });

  testWidgets("a one-sided coordinate pair is rejected before submission", (
    tester,
  ) async {
    final gateway = FakeReportGateway();
    await _pumpSignedInForReport(
      tester,
      gateway: gateway,
      store: InMemorySessionStore(initial: sampleSession()),
    );

    final description = find.byKey(const Key("descriptionField"));
    await tester.ensureVisible(description);
    await tester.enterText(
      description,
      "Floodwater above the kerb near the underpass.",
    );
    await tester.enterText(find.byKey(const Key("latitudeField")), "12.9716");
    await tester.ensureVisible(find.byKey(const Key("submitButton")));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key("submitButton")));
    await tester.pumpAndSettle();

    expect(find.text("Required with lat"), findsOneWidget);
    expect(gateway.submitCalls, 0);
  });

  testWidgets("successful submission preserves the reference and opens status", (
    tester,
  ) async {
    final gateway = FakeReportGateway(submissionReference: "incident-abc");
    final manager = await _pumpSignedInForReport(
      tester,
      gateway: gateway,
      store: InMemorySessionStore(initial: sampleSession()),
    );

    await _fillReport(tester, withCoordinates: true);
    await _scrollReportTo(tester, find.byKey(const Key("viewStatusButton")));

    expect(gateway.submitCalls, 1);
    expect(gateway.lastToken, "stored-token");
    final draft = gateway.lastDraft!;
    expect(draft.category, "urban_waterlogging");
    expect(draft.description, "Floodwater above the kerb near the underpass.");
    expect(draft.locationText, "Central Underpass");
    expect(draft.latitude, 12.9716);
    expect(draft.longitude, 77.5946);
    expect(manager.lastSubmissionReference, "incident-abc");
    expect(
      find.textContaining("Operational report submitted"),
      findsOneWidget,
    );
    expect(find.textContaining("incident-abc"), findsWidgets);

    await tester.tap(find.byKey(const Key("viewStatusButton")));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key("incidentStatusDetail")), findsOneWidget);
    expect(find.text("Public status only. Reporter identity, the private description, internal notes and exact coordinates are not exposed by the public API."), findsOneWidget);
  });

  testWidgets("a duplicate 409 preserves the existing incident reference", (
    tester,
  ) async {
    final gateway = FakeReportGateway(
      submitError: const ReportGatewayException(
        "An identical report was submitted recently. Its existing reference was preserved.",
        statusCode: 409,
        code: "duplicate_submission",
        incidentId: "incident-existing",
      ),
    );
    final manager = await _pumpSignedInForReport(
      tester,
      gateway: gateway,
      store: InMemorySessionStore(initial: sampleSession()),
      incidents: IncidentRepositoryBundle(
        FakeIncidentReadRepository(
          items: [sampleIncident(id: "incident-existing")],
        ),
      ),
    );

    await _fillReport(tester);
    await _scrollReportTo(tester, find.byKey(const Key("viewStatusButton")));

    expect(gateway.submitCalls, 1);
    expect(manager.lastSubmissionReference, "incident-existing");
    expect(
      find.textContaining("existing report submitted recently"),
      findsOneWidget,
    );
    expect(find.textContaining("incident-existing"), findsWidgets);

    await tester.tap(find.byKey(const Key("viewStatusButton")));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key("incidentStatusDetail")), findsOneWidget);
  });

  testWidgets("a duplicate 409 without a reference offers no status link", (
    tester,
  ) async {
    final gateway = FakeReportGateway(
      submitError: const ReportGatewayException(
        "An identical report was submitted recently. Its existing reference was preserved.",
        statusCode: 409,
        code: "duplicate_submission",
      ),
    );
    await _pumpSignedInForReport(
      tester,
      gateway: gateway,
      store: InMemorySessionStore(initial: sampleSession()),
    );

    await _fillReport(tester);
    await _scrollReportTo(
      tester,
      find.textContaining("existing reference was not returned"),
    );

    expect(find.byKey(const Key("viewStatusButton")), findsNothing);
    expect(
      find.textContaining("existing reference was not returned"),
      findsOneWidget,
    );
  });

  testWidgets("a rejected token returns to login and clears the session", (
    tester,
  ) async {
    final store = InMemorySessionStore(initial: sampleSession());
    final gateway = FakeReportGateway(
      submitError: const ReportGatewayException(
        "Invalid or expired token.",
        statusCode: 401,
      ),
    );
    await _pumpSignedInForReport(tester, gateway: gateway, store: store);

    await _fillReport(tester);

    expect(find.byKey(const Key("emailField")), findsOneWidget);
    expect(find.textContaining("session expired or was rejected"), findsOneWidget);
    expect(find.byKey(const Key("reportScreen")), findsNothing);
    expect(store.current, isNull);
  });
}
