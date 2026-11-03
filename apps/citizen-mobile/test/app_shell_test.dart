import "package:flutter/material.dart";
import "package:flutter_test/flutter_test.dart";
import "package:resqnet_citizen/app/app.dart";
import "package:resqnet_citizen/core/api_client.dart";
import "package:resqnet_citizen/globe/globe_web_host.dart";
import "package:resqnet_citizen/models/report.dart";
import "package:resqnet_citizen/services/session_manager.dart";
import "package:resqnet_citizen/services/session_store.dart";

import "support/fakes.dart";

const String _globeReadyMessage =
    '{"type":"globe_ready","protocolVersion":1,'
    '"payload":{"mapLibreVersion":"6.16.0","webgl":true}}';
const String _globeSelectEventMessage =
    '{"type":"select_event","protocolVersion":1,'
    '"payload":{"eventId":"evt-1"}}';
const String _globeSelectLocationMessage =
    '{"type":"select_location","protocolVersion":1,'
    '"payload":{"latitude":12.5,"longitude":77.25}}';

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

Future<void> _pumpSignedIn(
  WidgetTester tester, {
  FakeReportGateway? gateway,
  FakeEventRepository? events,
  FakeIncidentReadRepository? incidents,
  SessionManager? sessionManager,
  Size size = const Size(390, 844),
  GlobeWebHostFactory globeHostFactory = defaultGlobeWebHostFactory,
}) async {
  await pumpCitizenApp(
    tester,
    gateway: gateway ?? FakeReportGateway(),
    sessionStore: InMemorySessionStore(initial: sampleSession()),
    eventRepository: events ?? FakeEventRepository(),
    incidentRepository: incidents ?? FakeIncidentReadRepository(),
    sessionManager: sessionManager,
    size: size,
    globeHostFactory: globeHostFactory,
  );
}

Future<void> _pumpGuest(
  WidgetTester tester, {
  FakeReportGateway? gateway,
  FakeEventRepository? events,
  FakeIncidentReadRepository? incidents,
  Size size = const Size(390, 844),
  GlobeWebHostFactory globeHostFactory = defaultGlobeWebHostFactory,
}) async {
  await pumpCitizenApp(
    tester,
    gateway: gateway ?? FakeReportGateway(),
    sessionStore: InMemorySessionStore(),
    eventRepository: events ?? FakeEventRepository(),
    incidentRepository: incidents ?? FakeIncidentReadRepository(),
    size: size,
    globeHostFactory: globeHostFactory,
  );
}

void main() {
  group("Authentication gate", () {
    testWidgets("opens the guest dashboard while the saved session is restoring", (
      tester,
    ) async {
      await tester.binding.setSurfaceSize(const Size(390, 844));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final store = DelayedSessionStore();

      await tester.pumpWidget(
        ResqnetCitizenApp(
          gateway: FakeReportGateway(),
          sessionStore: store,
          eventRepository: FakeEventRepository(),
          incidentRepository: FakeIncidentReadRepository(),
          clock: () => testNow,
        ),
      );
      await tester.pump();

      expect(find.byKey(const Key("homeScreen")), findsOneWidget);
      expect(find.text("Welcome to RESQNET AI"), findsOneWidget);
      expect(find.byKey(const Key("emailField")), findsNothing);

      // A protected tab reports that the stored session is still being read
      // instead of guessing that the visitor is signed out. The restoring
      // spinner never settles, so pump a fixed frame instead of settling.
      await tester.tap(find.byKey(const Key("navMyReports")));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 500));
      expect(find.byKey(const Key("sessionRestoring")), findsOneWidget);
      expect(find.byKey(const Key("emailField")), findsNothing);

      store.readCompleter.complete(null);
      await tester.pumpAndSettle();

      expect(find.byKey(const Key("myReportsAuthPrompt")), findsOneWidget);
      expect(find.text("Sign in to view My Reports"), findsOneWidget);
      expect(find.byKey(const Key("emailField")), findsOneWidget);
    });

    testWidgets("restores a valid session without asking for credentials", (
      tester,
    ) async {
      final gateway = FakeReportGateway();
      final store = InMemorySessionStore(initial: sampleSession());

      await pumpCitizenApp(
        tester,
        gateway: gateway,
        sessionStore: store,
        eventRepository: FakeEventRepository(),
        incidentRepository: FakeIncidentReadRepository(),
        clock: () => testNow,
      );

      expect(find.byKey(const Key("homeScreen")), findsOneWidget);
      expect(find.text("Hello, citizen"), findsOneWidget);
      expect(find.byKey(const Key("emailField")), findsNothing);
      expect(gateway.loginCalls, 0);
      expect(store.readCalls, 1);
    });

    testWidgets("an expired stored session starts as a guest and clears storage", (
      tester,
    ) async {
      final store = InMemorySessionStore(
        initial: sampleSession(
          expiresAt: testNow.subtract(const Duration(minutes: 5)),
        ),
      );

      await pumpCitizenApp(
        tester,
        gateway: FakeReportGateway(),
        sessionStore: store,
        eventRepository: FakeEventRepository(),
        incidentRepository: FakeIncidentReadRepository(),
        clock: () => testNow,
      );

      expect(find.byKey(const Key("homeScreen")), findsOneWidget);
      expect(find.text("Welcome to RESQNET AI"), findsOneWidget);
      expect(find.byKey(const Key("emailField")), findsNothing);
      expect(store.current, isNull);

      // The expiry notice appears where authentication is actually required.
      await openTab(tester, "navMyReports");
      expect(find.byKey(const Key("myReportsAuthPrompt")), findsOneWidget);
      expect(find.textContaining("expired"), findsOneWidget);
    });

    testWidgets("signing in from a protected tab lands in that feature", (
      tester,
    ) async {
      final gateway = FakeReportGateway();
      final store = InMemorySessionStore();

      await pumpCitizenApp(
        tester,
        gateway: gateway,
        sessionStore: store,
        eventRepository: FakeEventRepository(),
        incidentRepository: FakeIncidentReadRepository(),
        clock: () => testNow,
      );

      await openTab(tester, "navMyReports");
      expect(find.byKey(const Key("myReportsAuthPrompt")), findsOneWidget);
      await signInThroughForm(tester);

      expect(selectedTab(tester), 3);
      expect(find.byKey(const Key("myReportsScreen")), findsOneWidget);
      expect(find.byKey(const Key("emailField")), findsNothing);
      expect(gateway.loginCalls, 1);
      expect(store.current?.accessToken, "token-1");
    });

    testWidgets("invalid credentials show a safe message and stay on the prompt", (
      tester,
    ) async {
      final gateway = FakeReportGateway(
        loginError: const ReportGatewayException(
          "Email or password was not accepted.",
          statusCode: 401,
        ),
      );
      final store = InMemorySessionStore();

      await pumpCitizenApp(
        tester,
        gateway: gateway,
        sessionStore: store,
        eventRepository: FakeEventRepository(),
        incidentRepository: FakeIncidentReadRepository(),
        clock: () => testNow,
      );
      await openTab(tester, "navMyReports");
      await signInThroughForm(tester);

      expect(find.text("Email or password was not accepted."), findsOneWidget);
      expect(find.byKey(const Key("emailField")), findsOneWidget);
      expect(find.byKey(const Key("myReportsAuthPrompt")), findsOneWidget);
      expect(selectedTab(tester), 3);
      expect(store.current, isNull);
    });

    testWidgets("network failure shows a safe message", (tester) async {
      final gateway = FakeReportGateway(
        loginError: const ReportGatewayException(
          "Unable to reach the RESQNET API. Check the connection and server address.",
        ),
      );

      await pumpCitizenApp(
        tester,
        gateway: gateway,
        sessionStore: InMemorySessionStore(),
        eventRepository: FakeEventRepository(),
        incidentRepository: FakeIncidentReadRepository(),
        clock: () => testNow,
      );
      await openTab(tester, "navMyReports");
      await signInThroughForm(tester);

      expect(find.textContaining("Unable to reach the RESQNET API"), findsOneWidget);
      expect(find.byKey(const Key("emailField")), findsOneWidget);
      expect(selectedTab(tester), 3);
    });

    testWidgets("a pending sign-in cannot be submitted twice", (tester) async {
      final gateway = BlockingLoginGateway();

      await pumpCitizenApp(
        tester,
        gateway: gateway,
        sessionStore: InMemorySessionStore(),
        eventRepository: FakeEventRepository(),
        incidentRepository: FakeIncidentReadRepository(),
        clock: () => testNow,
      );
      await openTab(tester, "navMyReports");
      await tester.enterText(
        find.byKey(const Key("emailField")),
        "citizen@example.test",
      );
      await tester.enterText(
        find.byKey(const Key("passwordField")),
        "correct-horse-battery",
      );
      await tester.tap(find.byKey(const Key("signInButton")));
      await tester.pump();

      expect(find.text("Signing in…"), findsOneWidget);
      await tester.tap(
        find.byKey(const Key("signInButton")),
        warnIfMissed: false,
      );
      await tester.pump();
      expect(gateway.loginCalls, 1);

      gateway.pendingLogin.complete(
        const LoginResult(
          accessToken: "token-1",
          role: "citizen",
          email: "citizen@example.test",
          expiresIn: 3600,
        ),
      );
      await tester.pumpAndSettle();

      expect(selectedTab(tester), 3);
      expect(find.byKey(const Key("myReportsScreen")), findsOneWidget);
      expect(gateway.loginCalls, 1);
    });

    testWidgets("client validation prevents a login request", (tester) async {
      final gateway = FakeReportGateway();

      await pumpCitizenApp(
        tester,
        gateway: gateway,
        sessionStore: InMemorySessionStore(),
        eventRepository: FakeEventRepository(),
        incidentRepository: FakeIncidentReadRepository(),
        clock: () => testNow,
      );
      await openTab(tester, "navReport");
      await tester.enterText(
        find.byKey(const Key("emailField")),
        "citizen@example.test",
      );
      await tester.enterText(
        find.byKey(const Key("passwordField")),
        "short",
      );
      await tester.tap(find.byKey(const Key("signInButton")));
      await tester.pumpAndSettle();

      expect(find.text("Enter at least 12 characters."), findsOneWidget);
      expect(gateway.loginCalls, 0);
      expect(find.byKey(const Key("reportAuthPrompt")), findsOneWidget);
    });
  });

  group("Navigation shell", () {
    testWidgets("bottom tabs and quick actions open their screens", (
      tester,
    ) async {
      await _pumpSignedIn(
        tester,
        events: FakeEventRepository(items: [sampleEvent()]),
        incidents: FakeIncidentReadRepository(items: [sampleIncident()]),
      );

      expect(selectedTab(tester), 0);
      await _scrollScreenTo(
        tester,
        "homeScreen",
        find.byKey(const Key("quickMyReports")),
      );
      await tester.tap(find.byKey(const Key("quickMyReports")));
      await tester.pumpAndSettle();
      expect(selectedTab(tester), 3);
      expect(find.byKey(const Key("myReportsEmpty")), findsOneWidget);

      await openTab(tester, "navEvents");
      expect(selectedTab(tester), 1);
      expect(find.byKey(const Key("eventCard-evt-1")), findsOneWidget);

      await openTab(tester, "navReport");
      expect(selectedTab(tester), 2);
      expect(find.text("Report an observed incident"), findsOneWidget);

      await openTab(tester, "navProfile");
      expect(selectedTab(tester), 4);
      expect(find.text("Citizen account"), findsOneWidget);

      await openTab(tester, "navHome");
      expect(selectedTab(tester), 0);
      // The home scroll position is preserved, so assert the screen rather
      // than requiring the greeting to be at the top of the viewport.
      expect(find.byKey(const Key("homeScreen")), findsOneWidget);
    });

    testWidgets("system back from a non-home tab returns to Home", (
      tester,
    ) async {
      await _pumpSignedIn(tester);

      await openTab(tester, "navEvents");
      expect(selectedTab(tester), 1);

      final handled = await tester.binding.handlePopRoute();
      await tester.pumpAndSettle();

      expect(handled, isTrue);
      expect(selectedTab(tester), 0);
    });

    testWidgets("nearby reports push, open public status, and pop back", (
      tester,
    ) async {
      await _pumpSignedIn(
        tester,
        incidents: FakeIncidentReadRepository(items: [sampleIncident()]),
      );

      await _scrollScreenTo(
        tester,
        "homeScreen",
        find.byKey(const Key("quickNearby")),
      );
      await tester.tap(find.byKey(const Key("quickNearby")));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key("nearbyIncidentsScreen")), findsOneWidget);
      expect(
        find.byKey(const Key("incidentCard-incident-1")),
        findsOneWidget,
      );

      await tester.tap(find.byKey(const Key("incidentCard-incident-1")));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key("incidentStatusScreen")), findsOneWidget);
      expect(find.byKey(const Key("incidentStatusDetail")), findsOneWidget);

      await tester.pageBack();
      await tester.pumpAndSettle();
      expect(find.byKey(const Key("nearbyIncidentsScreen")), findsOneWidget);

      await tester.pageBack();
      await tester.pumpAndSettle();
      expect(selectedTab(tester), 0);
    });

    testWidgets("emergency information opens from the quick actions", (
      tester,
    ) async {
      await _pumpSignedIn(tester);

      await _scrollScreenTo(
        tester,
        "homeScreen",
        find.byKey(const Key("quickEmergencyInfo")),
      );
      await tester.tap(find.byKey(const Key("quickEmergencyInfo")));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key("emergencyInfoScreen")), findsOneWidget);
      expect(find.text("Flood safety"), findsOneWidget);

      await tester.pageBack();
      await tester.pumpAndSettle();
      expect(selectedTab(tester), 0);
    });

    testWidgets("the live home opens the globe and fails safely off Android", (
      tester,
    ) async {
      await _pumpSignedIn(tester);

      await _scrollScreenTo(
        tester,
        "homeScreen",
        find.byKey(const Key("quickGlobe")),
      );
      await tester.tap(find.byKey(const Key("quickGlobe")));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key("globeScreen")), findsOneWidget);
      // The host environment here is not Android, so no WebView can be
      // created. The screen must say so instead of showing a blank map.
      expect(find.byKey(const Key("globeFailure")), findsOneWidget);
      expect(find.textContaining("Android"), findsWidgets);

      await tester.pageBack();
      await tester.pumpAndSettle();
      expect(selectedTab(tester), 0);
    });

    testWidgets("an official event card opens the native event detail", (
      tester,
    ) async {
      final events = FakeEventRepository(items: [sampleEvent()]);
      await _pumpSignedIn(tester, events: events);

      await openTab(tester, "navEvents");
      await tester.tap(find.byKey(const Key("eventCard-evt-1")));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key("eventDetailScreen")), findsOneWidget);
      expect(find.byKey(const Key("eventDetailContent")), findsOneWidget);
      expect(events.detailCalls, 1);
      expect(events.lastEventId, "evt-1");

      await tester.pageBack();
      await tester.pumpAndSettle();
      expect(selectedTab(tester), 1);
    });

    testWidgets("a globe event selection opens the native event detail", (
      tester,
    ) async {
      final factory = FakeGlobeHostFactory();
      final events = FakeEventRepository(items: [sampleEvent()]);
      await _pumpSignedIn(
        tester,
        events: events,
        globeHostFactory: factory.call,
      );

      await _scrollScreenTo(
        tester,
        "homeScreen",
        find.byKey(const Key("quickGlobe")),
      );
      await tester.tap(find.byKey(const Key("quickGlobe")));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key("globeScreen")), findsOneWidget);

      factory.last.onMessage(_globeReadyMessage);
      factory.last.onMessage(_globeSelectEventMessage);
      await tester.pumpAndSettle();

      expect(find.byKey(const Key("eventDetailScreen")), findsOneWidget);
      expect(find.byKey(const Key("eventDetailContent")), findsOneWidget);
      expect(events.detailCalls, 1);
      expect(events.lastEventId, "evt-1");

      await tester.pageBack();
      await tester.pumpAndSettle();
      expect(find.byKey(const Key("globeScreen")), findsOneWidget);
    });

    testWidgets("a confirmed globe location prefills the report form", (
      tester,
    ) async {
      final factory = FakeGlobeHostFactory();
      final gateway = FakeReportGateway();
      await _pumpSignedIn(
        tester,
        gateway: gateway,
        globeHostFactory: factory.call,
      );

      await _scrollScreenTo(
        tester,
        "homeScreen",
        find.byKey(const Key("quickGlobe")),
      );
      await tester.tap(find.byKey(const Key("quickGlobe")));
      await tester.pumpAndSettle();

      factory.last.onMessage(_globeReadyMessage);
      factory.last.onMessage(_globeSelectLocationMessage);
      await tester.pumpAndSettle();
      expect(find.byKey(const Key("globeLocationSheet")), findsOneWidget);

      await tester.tap(find.byKey(const Key("globeUseLocationButton")));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key("globeScreen")), findsNothing);
      expect(selectedTab(tester), 2);
      expect(find.byKey(const Key("reportScreen")), findsOneWidget);

      await _scrollScreenTo(
        tester,
        "reportScreen",
        find.byKey(const Key("latitudeField")),
      );
      final latitude = tester.widget<TextFormField>(
        find.byKey(const Key("latitudeField")),
      );
      final longitude = tester.widget<TextFormField>(
        find.byKey(const Key("longitudeField")),
      );
      expect(latitude.controller?.text, "12.50000");
      expect(longitude.controller?.text, "77.25000");
      expect(
        find.byKey(const Key("reportGlobeLocationNotice")),
        findsOneWidget,
      );
      // Prefilling is not a submission; nothing leaves the device.
      expect(gateway.submitCalls, 0);
    });

    testWidgets("notifications are labelled as a future capability", (
      tester,
    ) async {
      await _pumpSignedIn(tester);

      await tester.tap(find.byKey(const Key("homeNotificationsButton")));
      await tester.pump();

      expect(
        find.textContaining("Notifications are not available"),
        findsOneWidget,
      );
    });
  });

  group("Home and read surfaces", () {
    testWidgets("home shows loaded official events and public reports", (
      tester,
    ) async {
      await _pumpSignedIn(
        tester,
        events: FakeEventRepository(items: [sampleEvent()]),
        incidents: FakeIncidentReadRepository(items: [sampleIncident()]),
      );

      await _scrollScreenTo(
        tester,
        "homeScreen",
        find.byKey(const Key("homeEvent-evt-1")),
      );
      expect(find.byKey(const Key("homeEvent-evt-1")), findsOneWidget);
      expect(find.text("Severe flooding in Central District"), findsOneWidget);
      expect(find.text("Source severity: Red"), findsOneWidget);

      await _scrollScreenTo(
        tester,
        "homeScreen",
        find.byKey(const Key("homeIncident-incident-1")),
      );
      expect(find.byKey(const Key("homeIncident-incident-1")), findsOneWidget);
      expect(find.text("Risk: High"), findsWidgets);
      expect(find.textContaining("~1100 m precision"), findsOneWidget);
    });

    testWidgets("home shows honest empty states", (tester) async {
      await _pumpSignedIn(tester);

      await _scrollScreenTo(
        tester,
        "homeScreen",
        find.byKey(const Key("homeEventsEmpty")),
      );
      expect(find.byKey(const Key("homeEventsEmpty")), findsOneWidget);
      expect(find.text("No official events reported"), findsOneWidget);

      await _scrollScreenTo(
        tester,
        "homeScreen",
        find.byKey(const Key("homeIncidentsEmpty")),
      );
      expect(find.byKey(const Key("homeIncidentsEmpty")), findsOneWidget);
      expect(find.text("No public reports available"), findsOneWidget);
    });

    testWidgets("home shows official event failure with retry", (tester) async {
      final events = FakeEventRepository(
        error: const ApiException(
          "Unable to reach the RESQNET API. Check the connection and server address.",
        ),
      );
      await _pumpSignedIn(tester, events: events);

      await _scrollScreenTo(
        tester,
        "homeScreen",
        find.byKey(const Key("homeEventsError")),
      );
      expect(find.byKey(const Key("homeEventsError")), findsOneWidget);
      final before = events.calls;
      await tester.tap(
        find.descendant(
          of: find.byKey(const Key("homeEventsError")),
          matching: find.text("Retry"),
        ),
      );
      await tester.pumpAndSettle();

      expect(events.calls, greaterThan(before));
    });

    testWidgets("home shows public report failure with retry", (tester) async {
      final incidents = FakeIncidentReadRepository(
        listError: const ApiException(
          "The RESQNET API did not respond in time. Check the connection and try again.",
        ),
      );
      await _pumpSignedIn(tester, incidents: incidents);

      await _scrollScreenTo(
        tester,
        "homeScreen",
        find.byKey(const Key("homeIncidentsError")),
      );
      expect(find.byKey(const Key("homeIncidentsError")), findsOneWidget);
      final before = incidents.listCalls;
      await tester.tap(
        find.descendant(
          of: find.byKey(const Key("homeIncidentsError")),
          matching: find.text("Retry"),
        ),
      );
      await tester.pumpAndSettle();

      expect(incidents.listCalls, greaterThan(before));
    });

    testWidgets("events screen loads, refreshes, and shows source data", (
      tester,
    ) async {
      final events = FakeEventRepository(items: [sampleEvent()]);
      await _pumpSignedIn(tester, events: events);

      await openTab(tester, "navEvents");
      expect(find.byKey(const Key("eventCard-evt-1")), findsOneWidget);
      expect(find.textContaining("Source: GDACS"), findsOneWidget);
      expect(find.text("Source severity: Red"), findsWidgets);

      final before = events.calls;
      await tester.tap(find.byKey(const Key("eventsRefreshButton")));
      await tester.pumpAndSettle();

      expect(events.calls, greaterThan(before));
    });

    testWidgets("events screen shows empty and failure states", (tester) async {
      final events = FakeEventRepository();
      await _pumpSignedIn(tester, events: events);

      await openTab(tester, "navEvents");
      expect(find.byKey(const Key("eventsEmpty")), findsOneWidget);

      events.error = const ApiException(
        "Unable to reach the RESQNET API. Check the connection and server address.",
      );
      await tester.tap(find.byKey(const Key("eventsRefreshButton")));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key("eventsError")), findsOneWidget);
    });

    testWidgets("home refresh re-queries both read surfaces", (tester) async {
      final events = FakeEventRepository(items: [sampleEvent()]);
      final incidents = FakeIncidentReadRepository(items: [sampleIncident()]);
      await _pumpSignedIn(tester, events: events, incidents: incidents);

      final eventCalls = events.calls;
      final incidentCalls = incidents.listCalls;
      await _scrollScreenTo(
        tester,
        "homeScreen",
        find.byKey(const Key("homeEventsRefresh")),
      );
      await tester.tap(find.byKey(const Key("homeEventsRefresh")));
      await tester.pumpAndSettle();

      expect(events.calls, greaterThan(eventCalls));
      expect(incidents.listCalls, greaterThan(incidentCalls));
    });

    for (final width in [360.0, 390.0]) {
      testWidgets("layout is usable at ${width.toInt()} px width", (
        tester,
      ) async {
        await _pumpSignedIn(
          tester,
          events: FakeEventRepository(items: [sampleEvent()]),
          incidents: FakeIncidentReadRepository(items: [sampleIncident()]),
          size: Size(width, 800),
        );

        expect(find.byKey(const Key("homeScreen")), findsOneWidget);
        expect(tester.takeException(), isNull);

        await openTab(tester, "navEvents");
        expect(tester.takeException(), isNull);

        await openTab(tester, "navReport");
        expect(tester.takeException(), isNull);

        await openTab(tester, "navMyReports");
        expect(tester.takeException(), isNull);

        await openTab(tester, "navProfile");
        expect(tester.takeException(), isNull);
      });
    }
  });

  group("Guest access", () {
    testWidgets("a guest browses the dashboard, events and globe without signing in", (
      tester,
    ) async {
      final events = FakeEventRepository(items: [sampleEvent()]);
      await _pumpGuest(tester, events: events);

      expect(find.byKey(const Key("homeScreen")), findsOneWidget);
      expect(find.text("Welcome to RESQNET AI"), findsOneWidget);
      expect(find.byKey(const Key("emailField")), findsNothing);

      // The globe hero is part of the first screen for a guest.
      await tester.tap(find.byKey(const Key("quickGlobe")));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key("globeScreen")), findsOneWidget);
      expect(find.byKey(const Key("signInPrompt")), findsNothing);

      await tester.pageBack();
      await tester.pumpAndSettle();

      await _scrollScreenTo(
        tester,
        "homeScreen",
        find.byKey(const Key("homeSummaryCard")),
      );
      expect(find.byKey(const Key("homeSummaryCard")), findsOneWidget);
      expect(find.byKey(const Key("homeSummaryEvents")), findsOneWidget);
      expect(find.byKey(const Key("homeSummaryIncidents")), findsOneWidget);

      await openTab(tester, "navEvents");
      expect(find.byKey(const Key("eventCard-evt-1")), findsOneWidget);
      expect(find.byKey(const Key("emailField")), findsNothing);
    });

    testWidgets("Report asks a guest to sign in and opens the form in place", (
      tester,
    ) async {
      final gateway = FakeReportGateway();
      await _pumpGuest(tester, gateway: gateway);

      await openTab(tester, "navReport");
      expect(selectedTab(tester), 2);
      expect(find.byKey(const Key("reportAuthPrompt")), findsOneWidget);
      expect(find.byKey(const Key("signInPrompt")), findsOneWidget);
      expect(find.byKey(const Key("reportScreen")), findsNothing);
      expect(
        find.textContaining("stay available without an account"),
        findsOneWidget,
      );

      await signInThroughForm(tester);

      expect(selectedTab(tester), 2);
      expect(find.byKey(const Key("reportScreen")), findsOneWidget);
      expect(find.byKey(const Key("signInPrompt")), findsNothing);
      expect(gateway.loginCalls, 1);
    });

    testWidgets("the public dashboard button leaves the prompt for Home", (
      tester,
    ) async {
      await _pumpGuest(tester);

      await openTab(tester, "navMyReports");
      expect(find.byKey(const Key("myReportsAuthPrompt")), findsOneWidget);

      await _scrollScreenTo(
        tester,
        "signInPrompt",
        find.byKey(const Key("browsePublicButton")),
      );
      await tester.tap(find.byKey(const Key("browsePublicButton")));
      await tester.pumpAndSettle();

      expect(selectedTab(tester), 0);
      expect(find.byKey(const Key("homeScreen")), findsOneWidget);
    });

    testWidgets("official event filters query the selected hazard", (tester) async {
      final events = FakeEventRepository(items: [sampleEvent()]);
      await _pumpGuest(tester, events: events);

      await openTab(tester, "navEvents");
      expect(events.lastHazard, isNull);

      await tester.tap(find.byKey(const Key("eventFilter-urban_flood")));
      await tester.pumpAndSettle();
      expect(events.lastHazard, "urban_flood");
      expect(find.byKey(const Key("eventsEmpty")), findsOneWidget);
      expect(find.text("No events match this filter"), findsOneWidget);

      await tester.tap(find.byKey(const Key("eventFilter-flood")));
      await tester.pumpAndSettle();
      expect(events.lastHazard, "flood");
      expect(find.byKey(const Key("eventCard-evt-1")), findsOneWidget);

      await tester.tap(find.byKey(const Key("eventFilter-all")));
      await tester.pumpAndSettle();
      expect(events.lastHazard, isNull);
      expect(find.byKey(const Key("eventCard-evt-1")), findsOneWidget);
    });
  });

  group("Session and profile", () {
    testWidgets("profile shows the account and signs out locally", (
      tester,
    ) async {
      final store = InMemorySessionStore(initial: sampleSession());
      final gateway = FakeReportGateway();
      final manager = SessionManager(
        gateway: gateway,
        store: store,
        clock: () => testNow,
      );
      addTearDown(manager.dispose);

      await _pumpSignedIn(
        tester,
        gateway: gateway,
        sessionManager: manager,
      );

      await openTab(tester, "navProfile");
      expect(find.text("citizen@example.test"), findsOneWidget);
      expect(find.text("Android Keystore-backed encrypted storage"), findsOneWidget);

      await _scrollScreenTo(
        tester,
        "profileScreen",
        find.byKey(const Key("profileSignOutButton")),
      );
      await tester.tap(find.byKey(const Key("profileSignOutButton")));
      await tester.pumpAndSettle();
      expect(find.text("Sign out?"), findsOneWidget);
      expect(
        find.textContaining("server exposes no token revocation route"),
        findsOneWidget,
      );

      await tester.tap(find.byKey(const Key("confirmSignOutButton")));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key("emailField")), findsOneWidget);
      expect(manager.status, SessionStatus.signedOut);
      expect(manager.notice, contains("server session was not revoked"));
      expect(store.current, isNull);
    });

    testWidgets("my reports loads own history and keeps the session reference", (
      tester,
    ) async {
      final store = InMemorySessionStore(initial: sampleSession());
      final gateway = FakeReportGateway();
      final manager = SessionManager(
        gateway: gateway,
        store: store,
        clock: () => testNow,
      );
      addTearDown(manager.dispose);
      manager.recordSubmission("incident-1");
      final incidents = FakeIncidentReadRepository(
        items: [sampleIncident()],
        myItems: [
          sampleOwnedIncident(
            description: "Own history report from the server.",
          ),
        ],
      );

      await _pumpSignedIn(
        tester,
        gateway: gateway,
        sessionManager: manager,
        incidents: incidents,
      );

      await openTab(tester, "navMyReports");
      expect(find.byKey(const Key("myReportsEmpty")), findsNothing);
      expect(find.text("Own history report from the server."), findsOneWidget);
      expect(find.byKey(const Key("myReportCard-incident-1")), findsOneWidget);
      expect(incidents.lastAccessToken, "stored-token");

      await tester.tap(find.byKey(const Key("myReportCard-incident-1")));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key("myReportDetailScreen")), findsOneWidget);
      expect(find.byKey(const Key("myReportDetailDescription")), findsOneWidget);
      expect(
        find.text("Own history report from the server."),
        findsOneWidget,
      );
      await tester.pageBack();
      await tester.pumpAndSettle();

      expect(
        find.descendant(
          of: find.byKey(const Key("myReportsSessionCard")),
          matching: find.text("incident-1"),
        ),
        findsOneWidget,
      );

      await tester.ensureVisible(find.byKey(const Key("myReportsViewStatus")));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key("myReportsViewStatus")));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key("incidentStatusDetail")), findsOneWidget);
      expect(find.text("Public status only. Reporter identity, the private description, internal notes and exact coordinates are not exposed by the public API."), findsOneWidget);
    });
  });
}
