import "package:flutter/material.dart";
import "package:flutter_test/flutter_test.dart";
import "package:resqnet_citizen/app/theme.dart";
import "package:resqnet_citizen/core/api_client.dart";
import "package:resqnet_citizen/features/events/event_detail_screen.dart";

import "support/fakes.dart";

Future<void> _pumpDetail(
  WidgetTester tester, {
  required FakeEventRepository repository,
  String eventId = "evt-1",
  bool isDemo = false,
}) async {
  await tester.binding.setSurfaceSize(const Size(390, 844));
  addTearDown(() => tester.binding.setSurfaceSize(null));
  await tester.pumpWidget(
    MaterialApp(
      theme: buildCitizenTheme(),
      home: EventDetailScreen(
        repository: repository,
        eventId: eventId,
        isDemo: isDemo,
      ),
    ),
  );
  await tester.pumpAndSettle();
}

void main() {
  testWidgets("an official event opens with provider provenance", (tester) async {
    final repository = FakeEventRepository(items: [sampleEvent()]);
    await _pumpDetail(tester, repository: repository);

    expect(repository.detailCalls, 1);
    expect(repository.lastEventId, "evt-1");
    expect(find.byKey(const Key("eventDetailContent")), findsOneWidget);
    expect(find.byKey(const Key("eventDetailTitle")), findsOneWidget);
    expect(find.text("Severe flooding in Central District"), findsOneWidget);
    expect(find.text("12.97160, 77.59460 (WGS84)"), findsOneWidget);
    expect(find.text("GDACS"), findsOneWidget);
    expect(find.text("Global Disaster Alert and Coordination System"), findsOneWidget);
    expect(find.textContaining("not an evacuation order"), findsWidgets);
    // Only public provider fields are shown; no reporter or credential data.
    expect(find.textContaining("token"), findsNothing);
  });

  testWidgets("a missing event shows the not-found state", (tester) async {
    await _pumpDetail(
      tester,
      repository: FakeEventRepository(items: [sampleEvent()]),
      eventId: "evt-missing",
    );

    expect(find.byKey(const Key("eventDetailNotFound")), findsOneWidget);
    expect(find.byKey(const Key("eventDetailContent")), findsNothing);
  });

  testWidgets("a load failure offers retry and then renders the event", (
    tester,
  ) async {
    final repository = FakeEventRepository(
      items: [sampleEvent()],
      detailError: const ApiException(
        "Unable to reach the RESQNET API. Check the connection and server address.",
      ),
    );
    await _pumpDetail(tester, repository: repository);

    expect(find.byKey(const Key("eventDetailError")), findsOneWidget);

    repository.detailError = null;
    await tester.tap(find.text("Retry"));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key("eventDetailContent")), findsOneWidget);
    expect(repository.detailCalls, 2);
  });

  testWidgets("demo mode never reads the official feed", (tester) async {
    final repository = FakeEventRepository(items: [sampleEvent()]);
    await _pumpDetail(tester, repository: repository, isDemo: true);

    expect(repository.detailCalls, 0);
    expect(find.byKey(const Key("eventDetailUnavailable")), findsOneWidget);
  });
}
