import "dart:async";

import "package:flutter/material.dart";
import "package:flutter_test/flutter_test.dart";
import "package:resqnet_citizen/core/api_client.dart";
import "package:resqnet_citizen/services/incident_repository.dart";
import "package:resqnet_citizen/services/session_manager.dart";
import "package:resqnet_citizen/services/session_store.dart";

import "support/fakes.dart";

class _BlockingMyReportsRepository extends FakeIncidentReadRepository {
  final Completer<OwnedIncidentPage> pending = Completer<OwnedIncidentPage>();

  @override
  Future<OwnedIncidentPage> fetchMyIncidents({
    required String accessToken,
    int limit = 20,
    int offset = 0,
  }) {
    myListCalls += 1;
    lastAccessToken = accessToken;
    lastLimit = limit;
    lastOffset = offset;
    return pending.future;
  }
}

Future<void> _openMyReports(
  WidgetTester tester,
  FakeIncidentReadRepository incidents, {
  SessionManager? sessionManager,
}) async {
  await pumpCitizenApp(
    tester,
    gateway: FakeReportGateway(),
    sessionStore: InMemorySessionStore(initial: sampleSession()),
    incidentRepository: incidents,
    sessionManager: sessionManager,
    clock: () => testNow,
  );
  await tester.tap(find.byKey(const Key("navMyReports")));
  await tester.pumpAndSettle();
}

Future<void> _scrollTo(WidgetTester tester, Finder target) async {
  await tester.dragUntilVisible(
    target,
    find.byKey(const Key("myReportsList")),
    const Offset(0, -260),
  );
  await tester.pumpAndSettle();
}

void main() {
  testWidgets("shows a loading state until the own-history page arrives", (
    tester,
  ) async {
    final incidents = _BlockingMyReportsRepository();
    await pumpCitizenApp(
      tester,
      gateway: FakeReportGateway(),
      sessionStore: InMemorySessionStore(initial: sampleSession()),
      incidentRepository: incidents,
      clock: () => testNow,
    );

    await tester.tap(find.byKey(const Key("navMyReports")));
    await tester.pump();

    expect(find.byKey(const Key("myReportsLoading")), findsOneWidget);
    expect(incidents.lastAccessToken, "stored-token");
    expect(incidents.lastLimit, 20);
    expect(incidents.lastOffset, 0);

    incidents.pending.complete(
      OwnedIncidentPage(
        items: [sampleOwnedIncident()],
        total: 1,
        limit: 20,
        offset: 0,
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const Key("myReportsLoading")), findsNothing);
    expect(find.byKey(const Key("myReportCard-incident-1")), findsOneWidget);
  });

  testWidgets("renders real server records with status and opens details", (
    tester,
  ) async {
    final incidents = FakeIncidentReadRepository(
      myItems: [
        sampleOwnedIncident(
          id: "incident-1",
          description: "Water is rising over the underpass steps.",
        ),
        sampleOwnedIncident(
          id: "incident-2",
          description: "Standing water near the market entrance.",
          verificationStatus: "corroborated",
          observedStatus: "active",
        ),
      ],
    );

    await _openMyReports(tester, incidents);

    expect(incidents.myListCalls, 1);
    expect(incidents.lastAccessToken, "stored-token");
    final firstCard = find.byKey(const Key("myReportCard-incident-1"));
    final secondCard = find.byKey(const Key("myReportCard-incident-2"));
    expect(firstCard, findsOneWidget);
    expect(secondCard, findsOneWidget);
    expect(
      find.descendant(of: firstCard, matching: find.text("Unverified")),
      findsOneWidget,
    );
    expect(
      find.descendant(of: firstCard, matching: find.text("Reported")),
      findsOneWidget,
    );
    expect(
      find.descendant(of: secondCard, matching: find.text("Corroborated")),
      findsOneWidget,
    );
    expect(
      find.descendant(of: secondCard, matching: find.text("Active")),
      findsOneWidget,
    );

    await tester.ensureVisible(firstCard);
    await tester.pumpAndSettle();
    await tester.tap(firstCard);
    await tester.pumpAndSettle();

    expect(find.byKey(const Key("myReportDetailScreen")), findsOneWidget);
    expect(
      find.text("Water is rising over the underpass steps."),
      findsOneWidget,
    );
    expect(find.text("12.97160, 77.59460"), findsOneWidget);
    expect(find.text("citizen_report"), findsNothing);
  });

  testWidgets("shows an honest empty state for a valid empty history", (
    tester,
  ) async {
    final incidents = FakeIncidentReadRepository(myItems: const []);

    await _openMyReports(tester, incidents);

    expect(find.byKey(const Key("myReportsEmpty")), findsOneWidget);
    expect(find.text("No reports submitted yet"), findsOneWidget);
    expect(incidents.myListCalls, 1);
  });

  testWidgets("shows an API error and recovers through retry", (tester) async {
    final incidents = FakeIncidentReadRepository(
      myItems: [sampleOwnedIncident()],
      myListError: const ApiException(
        "Your report history could not be loaded.",
        statusCode: 500,
      ),
    );

    await _openMyReports(tester, incidents);

    expect(find.byKey(const Key("myReportsError")), findsOneWidget);
    expect(
      find.text("Your report history could not be loaded."),
      findsOneWidget,
    );

    incidents.myListError = null;
    await tester.tap(find.text("Retry"));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key("myReportsError")), findsNothing);
    expect(find.byKey(const Key("myReportCard-incident-1")), findsOneWidget);
    expect(incidents.myListCalls, 2);
  });

  testWidgets("an unauthorized response clears the session and returns to login", (
    tester,
  ) async {
    final store = InMemorySessionStore(initial: sampleSession());
    final manager = SessionManager(
      gateway: FakeReportGateway(),
      store: store,
      clock: () => testNow,
    );
    addTearDown(manager.dispose);
    final incidents = FakeIncidentReadRepository(
      myListError: const ApiException(
        "Authentication is required or the session has expired.",
        statusCode: 401,
      ),
    );

    await _openMyReports(tester, incidents, sessionManager: manager);

    expect(find.byKey(const Key("emailField")), findsOneWidget);
    expect(manager.status, SessionStatus.signedOut);
    expect(
      find.textContaining("session expired or was rejected"),
      findsOneWidget,
    );
    expect(store.current, isNull);
  });

  testWidgets("loads additional pages without duplicating records", (
    tester,
  ) async {
    final incidents = FakeIncidentReadRepository(
      myItems: [
        for (var index = 1; index <= 25; index += 1)
          sampleOwnedIncident(
            id: "incident-$index",
            description: "Own history report number $index.",
          ),
      ],
    );

    await _openMyReports(tester, incidents);

    expect(incidents.lastOffset, 0);
    expect(find.byKey(const Key("myReportCard-incident-1")), findsOneWidget);
    expect(find.byKey(const Key("myReportCard-incident-21")), findsNothing);

    final loadMore = find.byKey(const Key("myReportsLoadMore"));
    await _scrollTo(tester, loadMore);
    expect(find.text("Load more (20 of 25)"), findsOneWidget);
    await tester.tap(loadMore);
    await tester.pumpAndSettle();

    expect(incidents.myListCalls, 2);
    expect(incidents.lastOffset, 20);
    await _scrollTo(tester, find.byKey(const Key("myReportCard-incident-25")));
    expect(find.byKey(const Key("myReportCard-incident-25")), findsOneWidget);
    expect(find.text("Showing 25 of 25 reports."), findsOneWidget);
  });

  testWidgets("refresh reloads the history from the first page", (tester) async {
    final incidents = FakeIncidentReadRepository(
      myItems: [sampleOwnedIncident(id: "incident-1")],
    );

    await _openMyReports(tester, incidents);
    expect(incidents.myListCalls, 1);
    expect(find.byKey(const Key("myReportCard-incident-1")), findsOneWidget);

    incidents.myItems = [
      sampleOwnedIncident(id: "incident-1"),
      sampleOwnedIncident(
        id: "incident-2",
        description: "A newer report from the same account.",
      ),
    ];
    await tester.tap(find.byKey(const Key("myReportsRefreshButton")));
    await tester.pumpAndSettle();

    expect(incidents.myListCalls, 2);
    expect(incidents.lastOffset, 0);
    expect(
      find.text("A newer report from the same account."),
      findsOneWidget,
    );
  });
}
