import "dart:io";

import "package:flutter/material.dart";
import "package:flutter_test/flutter_test.dart";
import "package:resqnet_citizen/app/app.dart";
import "package:resqnet_citizen/core/network_guard.dart";
import "package:resqnet_citizen/services/session_store.dart";
import "package:resqnet_citizen/services/simulated_report_gateway.dart";

/// Fails the test if the Demo variant ever constructs an HTTP client.
class _ForbiddenHttpOverrides extends HttpOverrides {
  int created = 0;

  @override
  HttpClient createHttpClient(SecurityContext? context) {
    created += 1;
    throw StateError("Demo mode must never create an HTTP client.");
  }
}

Future<_ForbiddenHttpOverrides> _pumpDemo(WidgetTester tester) async {
  final overrides = _ForbiddenHttpOverrides();
  final previous = HttpOverrides.current;
  HttpOverrides.global = overrides;
  addTearDown(() {
    HttpOverrides.global = previous;
    NetworkGuard.exitDemoMode();
  });

  await tester.binding.setSurfaceSize(const Size(390, 844));
  addTearDown(() => tester.binding.setSurfaceSize(null));

  await tester.pumpWidget(
    ResqnetCitizenApp(
      gateway: SimulatedReportGateway(),
      sessionStore: InMemorySessionStore(),
    ),
  );
  await tester.pumpAndSettle();
  return overrides;
}

Future<void> _fillDemoReport(WidgetTester tester, String description) async {
  final reportList = find.descendant(
    of: find.byKey(const Key("reportScreen")),
    matching: find.byType(ListView),
  );
  await tester.ensureVisible(find.byKey(const Key("descriptionField")));
  await tester.pumpAndSettle();
  await tester.enterText(
    find.byKey(const Key("descriptionField")),
    description,
  );
  await tester.ensureVisible(find.byKey(const Key("submitButton")));
  await tester.pumpAndSettle();
  // The form is taller than the viewport; scroll it clear of the nav bar.
  await tester.drag(reportList, const Offset(0, -140));
  await tester.pumpAndSettle();
  await tester.tap(find.byKey(const Key("submitButton")));
  await tester.pumpAndSettle();
  await tester.dragUntilVisible(
    find.byKey(const Key("reportFeedback")),
    reportList,
    const Offset(0, -240),
  );
  await tester.pumpAndSettle();
}

Future<void> _scrollScreenTo(
  WidgetTester tester,
  String screenKey,
  Finder target,
) async {
  final list = find.descendant(
    of: find.byKey(Key(screenKey)),
    matching: find.byType(ListView),
  );
  await tester.dragUntilVisible(target, list, const Offset(0, -240));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets("Demo opens without sign-in and labels every simulated surface", (
    tester,
  ) async {
    final overrides = await _pumpDemo(tester);

    expect(find.byKey(const Key("homeScreen")), findsOneWidget);
    expect(find.byKey(const Key("emailField")), findsNothing);
    expect(find.byKey(const Key("appDemoBanner")), findsOneWidget);
    expect(
      find.textContaining("DEMO MODE — NOT LIVE"),
      findsOneWidget,
    );
    expect(find.byKey(const Key("homeDemoBanner")), findsOneWidget);
    expect(find.textContaining("NO SIGN-IN REQUIRED"), findsOneWidget);
    expect(find.textContaining("no backend connection"), findsOneWidget);

    expect(find.byKey(const Key("homeEventsUnavailable")), findsOneWidget);
    expect(find.textContaining("Official events unavailable in Demo mode"), findsOneWidget);

    await _scrollScreenTo(
      tester,
      "homeScreen",
      find.byKey(const Key("homeIncidentsUnavailable")),
    );
    expect(find.byKey(const Key("homeIncidentsUnavailable")), findsOneWidget);

    expect(overrides.created, 0);
  });

  testWidgets("Demo simulates submissions locally and never contacts the API", (
    tester,
  ) async {
    final overrides = await _pumpDemo(tester);

    await tester.tap(find.byKey(const Key("navReport")));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key("reportScreen")), findsOneWidget);
    expect(find.textContaining("STANDALONE DEMO"), findsOneWidget);
    expect(find.text("Simulate report submission"), findsOneWidget);

    await _fillDemoReport(tester, "Water rising over the underpass steps.");

    expect(find.textContaining("SIMULATION — NOT SENT"), findsOneWidget);
    expect(find.textContaining("DEMO-0001"), findsOneWidget);
    expect(find.byKey(const Key("viewStatusButton")), findsNothing);

    await _fillDemoReport(tester, "Second simulated observation near the park.");

    expect(find.textContaining("DEMO-0002"), findsOneWidget);
    expect(find.textContaining("DEMO-0001"), findsNothing);

    await tester.tap(find.byKey(const Key("navHome")));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key("homeLastReport")), findsNothing);
    expect(overrides.created, 0);
  });

  testWidgets("Demo read surfaces stay honestly unavailable", (tester) async {
    final overrides = await _pumpDemo(tester);

    await tester.tap(find.byKey(const Key("navEvents")));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key("eventsUnavailable")), findsOneWidget);
    expect(find.textContaining("Events unavailable in Demo mode"), findsOneWidget);

    await tester.tap(find.byKey(const Key("navMyReports")));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key("myReportsUnavailable")), findsNothing);
    expect(
      find.textContaining("Simulated submissions are never sent"),
      findsOneWidget,
    );
    expect(
      find.text("No operational report has been submitted in this session. This is not a record of your full history."),
      findsOneWidget,
    );

    await tester.tap(find.byKey(const Key("navProfile")));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key("profileScreen")), findsOneWidget);
    expect(find.text("Standalone Demo"), findsOneWidget);
    expect(
      find.text("Demo mode · no persisted credentials"),
      findsOneWidget,
    );
    expect(find.byKey(const Key("profileSignOutButton")), findsNothing);
    await _scrollScreenTo(
      tester,
      "profileScreen",
      find.textContaining("The Demo variant never signs in"),
    );
    expect(
      find.textContaining("The Demo variant never signs in"),
      findsOneWidget,
    );

    expect(overrides.created, 0);
  });
}
