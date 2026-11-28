import "dart:io";
import "dart:ui" as ui;

import "package:flutter/material.dart";
import "package:flutter/rendering.dart";
import "package:flutter/services.dart";
import "package:flutter_test/flutter_test.dart";
import "package:resqnet_citizen/app/app_shell.dart";
import "package:resqnet_citizen/app/theme.dart";
import "package:resqnet_citizen/features/auth/login_screen.dart";
import "package:resqnet_citizen/features/events/event_detail_screen.dart";
import "package:resqnet_citizen/features/events/events_screen.dart";
import "package:resqnet_citizen/features/incidents/incident_status_screen.dart";
import "package:resqnet_citizen/features/incidents/my_report_detail_screen.dart";
import "package:resqnet_citizen/features/incidents/my_reports_screen.dart";
import "package:resqnet_citizen/features/incidents/nearby_incidents_screen.dart";
import "package:resqnet_citizen/features/profile/profile_screen.dart";
import "package:resqnet_citizen/features/reporting/incident_report_screen.dart";
import "package:resqnet_citizen/models/owned_incident.dart";
import "package:resqnet_citizen/services/session_manager.dart";
import "package:resqnet_citizen/services/session_store.dart";
import "package:resqnet_citizen/services/simulated_report_gateway.dart";

import "support/fakes.dart";

Future<void> loadTestFonts() async {
  final fontFile = File(r"C:\Windows\Fonts\segoeui.ttf");
  if (fontFile.existsSync()) {
    final fontBytes = fontFile.readAsBytesSync();
    for (final name in ["Segoe UI", "Roboto", "sans-serif", "Inter", ""]) {
      final fontLoader = FontLoader(name);
      fontLoader.addFont(Future.value(ByteData.view(fontBytes.buffer)));
      await fontLoader.load();
    }
  }

  final iconFile = File(
    r"E:\project\RESQNET-AI\apps\citizen-mobile\build\unit_test_assets\fonts\MaterialIcons-Regular.otf",
  );
  if (iconFile.existsSync()) {
    final iconBytes = iconFile.readAsBytesSync();
    final iconLoader = FontLoader("MaterialIcons");
    iconLoader.addFont(Future.value(ByteData.view(iconBytes.buffer)));
    await iconLoader.load();
  }
}

void main() {
  const outputDir =
      r"C:\Users\ombha\.gemini\antigravity\brain\a89d61e9-b7f9-4b45-b6f2-3ad6b09f6d70\visual_qa";

  Future<void> saveScreenshot(WidgetTester tester, String filename) async {
    await tester.pump(const Duration(milliseconds: 300));
    final boundaryFinder = find.byKey(const Key("qaBoundary"));
    expect(boundaryFinder, findsOneWidget);
    final boundary = tester.renderObject<RenderRepaintBoundary>(boundaryFinder);
    final image =
        await tester.runAsync(() => boundary.toImage(pixelRatio: 2.0));
    final byteData = await tester.runAsync(
      () => image!.toByteData(format: ui.ImageByteFormat.png),
    );
    final file = File("$outputDir\\$filename");
    file.writeAsBytesSync(byteData!.buffer.asUint8List());
  }

  Widget wrapInApp(Widget child, {ThemeData? theme}) {
    return RepaintBoundary(
      key: const Key("qaBoundary"),
      child: MaterialApp(
        theme: theme ?? buildCitizenTheme(),
        debugShowCheckedModeBanner: false,
        home: child,
      ),
    );
  }

  testWidgets("Visual QA 01-05: Home Screen viewports and states", (tester) async {
    await loadTestFonts();

    final gateway = FakeReportGateway();
    final events = FakeEventRepository(items: [sampleEvent(id: "evt-1")]);
    final incidents = FakeIncidentReadRepository(items: [sampleIncident(id: "inc-1")]);

    // 01. Large tablet viewport (768 x 1024)
    await tester.binding.setSurfaceSize(const Size(768, 1024));
    final store = InMemorySessionStore();
    final manager = SessionManager(gateway: gateway, store: store, clock: () => testNow);
    await tester.pumpWidget(
      wrapInApp(
        AppShell(
          gateway: gateway,
          sessionManager: manager,
          eventRepository: events,
          incidentRepository: incidents,
          evidenceRepository: FakeIncidentEvidenceRepository(),
          locationService: FakeLocationService(),
          cameraService: FakeCameraService(),
          isDemo: false,
        ),
      ),
    );
    await saveScreenshot(tester, "01_home_screen_tablet_768x1024.png");

    // 02. Standard mobile viewport (390 x 844)
    await tester.binding.setSurfaceSize(const Size(390, 844));
    await tester.pumpWidget(
      wrapInApp(
        AppShell(
          gateway: gateway,
          sessionManager: manager,
          eventRepository: events,
          incidentRepository: incidents,
          evidenceRepository: FakeIncidentEvidenceRepository(),
          locationService: FakeLocationService(),
          cameraService: FakeCameraService(),
          isDemo: false,
        ),
      ),
    );
    await saveScreenshot(tester, "02_home_screen_mobile_standard_390x844.png");

    // 03. Compact mobile viewport (360 x 780)
    await tester.binding.setSurfaceSize(const Size(360, 780));
    await tester.pumpWidget(
      wrapInApp(
        AppShell(
          gateway: gateway,
          sessionManager: manager,
          eventRepository: events,
          incidentRepository: incidents,
          evidenceRepository: FakeIncidentEvidenceRepository(),
          locationService: FakeLocationService(),
          cameraService: FakeCameraService(),
          isDemo: false,
        ),
      ),
    );
    await saveScreenshot(tester, "03_home_screen_mobile_compact_360x780.png");

    // 04. Home signed in
    await tester.binding.setSurfaceSize(const Size(390, 844));
    final authStore = InMemorySessionStore(initial: sampleSession());
    final authManager = SessionManager(gateway: gateway, store: authStore, clock: () => testNow);
    await tester.pumpWidget(
      wrapInApp(
        AppShell(
          gateway: gateway,
          sessionManager: authManager,
          eventRepository: events,
          incidentRepository: incidents,
          evidenceRepository: FakeIncidentEvidenceRepository(),
          locationService: FakeLocationService(),
          cameraService: FakeCameraService(),
          isDemo: false,
        ),
      ),
    );
    await saveScreenshot(tester, "04_home_screen_signed_in_390x844.png");

    // 05. Home scrolled to Quick Actions and feeds
    await tester.drag(find.byKey(const Key("homeScreen")), const Offset(0, -320));
    await saveScreenshot(tester, "05_home_quick_actions_scrolled_390x844.png");
  });

  testWidgets("Visual QA 06-09: Incident Reporting Flow", (tester) async {
    await loadTestFonts();
    await tester.binding.setSurfaceSize(const Size(390, 844));

    final gateway = FakeReportGateway();
    final authStore = InMemorySessionStore(initial: sampleSession());
    final authManager = SessionManager(gateway: gateway, store: authStore, clock: () => testNow);
    final locationService = FakeLocationService();
    final cameraService = FakeCameraService();
    final evidenceRepo = FakeIncidentEvidenceRepository();

    // 06. Incident reporting initial empty state
    await tester.pumpWidget(
      wrapInApp(
        Scaffold(
          body: IncidentReportScreen(
            gateway: gateway,
            sessionManager: authManager,
            locationService: locationService,
            cameraService: cameraService,
            evidenceRepository: evidenceRepo,
            onViewStatus: (_) {},
            apiBaseUrl: "http://127.0.0.1:8000/api/v1",
          ),
        ),
      ),
    );
    await saveScreenshot(tester, "06_incident_report_screen_initial_390x844.png");

    // 07. Location GPS acquired
    final locBtn = find.byKey(const Key("useCurrentLocationButton"));
    await tester.ensureVisible(locBtn);
    await tester.tap(locBtn);
    await saveScreenshot(tester, "07_incident_report_location_gps_acquired_390x844.png");

    // 08. Photo evidence captured
    final camBtn = find.byKey(const Key("captureEvidenceButton"));
    await tester.ensureVisible(camBtn);
    await tester.tap(camBtn);
    await saveScreenshot(tester, "08_incident_report_with_photo_evidence_390x844.png");

    // 09. Submitted report with feedback card
    final descField = find.byKey(const Key("descriptionField"));
    await tester.ensureVisible(descField);
    await tester.enterText(
      descField,
      "Severe floodwater accumulation covering road kerb near junction.",
    );
    await tester.enterText(find.byKey(const Key("locationField")), "North Bypass");
    final subBtn = find.byKey(const Key("submitButton"));
    await tester.ensureVisible(subBtn);
    await tester.tap(subBtn);
    await saveScreenshot(tester, "09_incident_report_submitted_feedback_390x844.png");
  });

  testWidgets("Visual QA 10-15: Incidents & Events screens", (tester) async {
    await loadTestFonts();
    await tester.binding.setSurfaceSize(const Size(390, 844));

    final authStore = InMemorySessionStore(initial: sampleSession());
    final authManager = SessionManager(gateway: FakeReportGateway(), store: authStore, clock: () => testNow);
    final events = FakeEventRepository(items: [
      sampleEvent(id: "evt-1"),
      sampleEvent(id: "evt-2", sourceSeverity: "amber"),
    ]);
    final incidents = FakeIncidentReadRepository(items: [
      sampleIncident(id: "inc-1"),
      sampleIncident(id: "inc-2"),
    ]);
    final evidenceRepo = FakeIncidentEvidenceRepository();

    // 10. Nearby incidents
    await tester.pumpWidget(
      wrapInApp(
        NearbyIncidentsScreen(
          repository: incidents,
          isDemo: false,
          onOpenIncident: (_) {},
        ),
      ),
    );
    await saveScreenshot(tester, "10_nearby_incidents_screen_390x844.png");

    // 11. Incident status public projection
    await tester.pumpWidget(
      wrapInApp(
        IncidentStatusScreen(
          repository: incidents,
          incidentId: "inc-1",
          isDemo: false,
        ),
      ),
    );
    await saveScreenshot(tester, "11_incident_status_screen_390x844.png");

    // 12. Disaster events feed
    await tester.pumpWidget(
      wrapInApp(
        Scaffold(
          body: EventsScreen(
            repository: events,
            isDemo: false,
            onOpenEvent: (_) {},
          ),
        ),
      ),
    );
    await saveScreenshot(tester, "12_events_screen_390x844.png");

    // 13. Event detail
    await tester.pumpWidget(
      wrapInApp(
        EventDetailScreen(
          repository: events,
          eventId: "evt-1",
          isDemo: false,
        ),
      ),
    );
    await saveScreenshot(tester, "13_event_detail_screen_390x844.png");

    // 14. My Reports screen
    final ownedIncident = OwnedIncident.fromJson({
      "id": "inc-owned-1",
      "category": "flood",
      "category_label": "Riverine Flood",
      "description": "Rising riverbank water approaching perimeter walls.",
      "location": {
        "label": "Sector 4 Embankment",
        "latitude": 12.9716,
        "longitude": 77.5946,
      },
      "observed_at": "2026-11-02T10:00:00Z",
      "reported_at": "2026-11-02T10:15:00Z",
      "verification_status": "verified",
      "verification_label": "Verified",
      "observed_status": "active",
      "observed_status_label": "Active",
      "estimated_risk": "high",
      "risk_label": "High Risk",
      "is_demo": false,
    });
    final myIncidentsRepo = FakeIncidentReadRepository(
      myItems: [ownedIncident],
    );
    await tester.pumpWidget(
      wrapInApp(
        Scaffold(
          body: MyReportsScreen(
            repository: myIncidentsRepo,
            sessionManager: authManager,
            isDemo: false,
            onViewStatus: (_) {},
            onStartReport: () {},
          ),
        ),
      ),
    );
    await saveScreenshot(tester, "14_my_reports_screen_390x844.png");

    // 15. My Report detail with evidence photo
    await tester.pumpWidget(
      wrapInApp(
        MyReportDetailScreen(
          incident: ownedIncident,
          evidenceRepository: evidenceRepo,
          sessionManager: authManager,
          isDemo: false,
        ),
      ),
    );
    await saveScreenshot(tester, "15_my_report_detail_screen_390x844.png");
  });

  testWidgets("Visual QA 16-18: Profile, Login, and Demo mode", (tester) async {
    await loadTestFonts();
    await tester.binding.setSurfaceSize(const Size(390, 844));

    final authStore = InMemorySessionStore(initial: sampleSession());
    final authManager = SessionManager(gateway: FakeReportGateway(), store: authStore, clock: () => testNow);
    final guestStore = InMemorySessionStore();
    final guestManager = SessionManager(gateway: FakeReportGateway(), store: guestStore, clock: () => testNow);

    // 16. Profile authenticated
    await tester.pumpWidget(
      wrapInApp(
        Scaffold(
          body: ProfileScreen(
            sessionManager: authManager,
            isDemo: false,
          ),
        ),
      ),
    );
    await saveScreenshot(tester, "16_profile_screen_authenticated_390x844.png");

    // 17. Login form prompt
    await tester.pumpWidget(
      wrapInApp(
        Scaffold(
          body: LoginScreen(
            sessionManager: guestManager,
            title: "Citizen sign-in",
            introduction: "Sign in with a citizen account provisioned by the RESQNET operator.",
          ),
        ),
      ),
    );
    await saveScreenshot(tester, "17_login_screen_prompt_390x844.png");

    // 18. Standalone Demo Mode Home
    final simGateway = SimulatedReportGateway();
    final demoStore = InMemorySessionStore();
    final demoManager = SessionManager(gateway: simGateway, store: demoStore, clock: () => testNow);
    await tester.pumpWidget(
      wrapInApp(
        AppShell(
          gateway: simGateway,
          sessionManager: demoManager,
          eventRepository: FakeEventRepository(),
          incidentRepository: FakeIncidentReadRepository(),
          evidenceRepository: FakeIncidentEvidenceRepository(),
          locationService: FakeLocationService(),
          cameraService: FakeCameraService(),
          isDemo: true,
        ),
      ),
    );
    await saveScreenshot(tester, "18_demo_mode_home_390x844.png");
  });
}
