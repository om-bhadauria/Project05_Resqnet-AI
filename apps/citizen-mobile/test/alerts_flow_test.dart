import "package:flutter/material.dart";
import "package:flutter_test/flutter_test.dart";
import "package:resqnet_citizen/features/alerts/alerts_screen.dart";
import "package:resqnet_citizen/models/received_alert_notification.dart";
import "package:resqnet_citizen/services/alert_repository.dart";
import "package:resqnet_citizen/services/local_notification_service.dart";
import "package:resqnet_citizen/services/notification_history_store.dart";
import "package:resqnet_citizen/services/session_manager.dart";
import "package:resqnet_citizen/services/session_store.dart";

import "support/fakes.dart";

void main() {
  group("GeoAlert and Notification Preferences", () {
    test("SimulatedAlertRepository returns demo alerts with severity and simulation flags", () async {
      final repo = SimulatedAlertRepository();
      final alerts = await repo.fetchAlerts();

      expect(alerts.length, 2);
      expect(alerts.first.severity, "critical");
      expect(alerts.first.isSimulation, isTrue);
      expect(alerts.first.channels, contains("sms"));
      expect(alerts.first.channels, contains("push"));
      expect(alerts.first.targetZone, contains("Riverside"));
    });

    test("SimulatedAlertRepository updates notification preferences", () async {
      final repo = SimulatedAlertRepository();
      final initial = await repo.fetchPreferences();
      expect(initial?.smsConsent, isTrue);

      final updated = await repo.updatePreferences(
        smsConsent: false,
        pushConsent: true,
        monitoringRadiusKm: 25.0,
      );

      expect(updated.smsConsent, isFalse);
      expect(updated.pushConsent, isTrue);
      expect(updated.monitoringRadiusKm, 25.0);
    });

    testWidgets("AlertsScreen renders emergency alerts, severity badges and simulation marker", (tester) async {
      final repo = SimulatedAlertRepository();
      final gateway = FakeReportGateway();
      final store = InMemorySessionStore(initial: sampleSession());
      final sessionManager = SessionManager(gateway: gateway, store: store);
      addTearDown(sessionManager.dispose);

      await tester.pumpWidget(
        MaterialApp(
          home: AlertsScreen(
            alertRepository: repo,
            sessionManager: sessionManager,
            isDemo: false,
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text("Emergency GeoAlerts"), findsOneWidget);
      expect(find.text("Active Disaster Advisories"), findsOneWidget);
      expect(find.text("CRITICAL"), findsOneWidget);
      expect(find.text("SIMULATION"), findsNWidgets(2));
      expect(find.textContaining("Flash Flood Emergency Warning"), findsOneWidget);
      expect(find.textContaining("Riverside Ward 4"), findsNWidgets(2));
      expect(find.text("Radius: 5.0 km"), findsOneWidget);
      expect(find.text("SMS, PUSH"), findsOneWidget);
    });

    test("InMemoryNotificationHistoryStore stores, reads, marks read, and clears", () async {
      final store = InMemoryNotificationHistoryStore();
      final n1 = ReceivedAlertNotification(
        id: "notif-1",
        alertId: "alert-1",
        title: "Test Warning",
        message: "Test message",
        severity: "warning",
        receivedAt: DateTime.now().toUtc(),
        isRead: false,
      );
      final n2 = ReceivedAlertNotification(
        id: "notif-2",
        alertId: "alert-2",
        title: "Test Critical",
        message: "Test critical message",
        severity: "critical",
        receivedAt: DateTime.now().toUtc().add(const Duration(minutes: 1)),
        isRead: false,
      );

      await store.save(n1);
      await store.save(n2);

      var history = await store.getHistory();
      expect(history.length, 2);
      expect(history.first.id, "notif-2"); // Sorted descending

      await store.markAsRead("notif-2");
      history = await store.getHistory();
      expect(history.first.isRead, isTrue);
      expect(history.last.isRead, isFalse);

      await store.markAllAsRead();
      history = await store.getHistory();
      expect(history.every((n) => n.isRead), isTrue);

      await store.clear();
      history = await store.getHistory();
      expect(history.isEmpty, isTrue);
    });

    testWidgets("Permission banner appears when notifications disabled, triggers permission request", (tester) async {
      final repo = SimulatedAlertRepository();
      final gateway = FakeReportGateway();
      final store = InMemorySessionStore(initial: sampleSession());
      final sessionManager = SessionManager(gateway: gateway, store: store);
      addTearDown(sessionManager.dispose);

      final fakeNotificationService = FakeLocalNotificationService(hasPermission: false);

      await tester.pumpWidget(
        MaterialApp(
          home: AlertsScreen(
            alertRepository: repo,
            sessionManager: sessionManager,
            isDemo: false,
            notificationService: fakeNotificationService,
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text("Notifications Disabled"), findsOneWidget);
      expect(find.byKey(const Key("btnEnableNotifications")), findsOneWidget);

      await tester.tap(find.byKey(const Key("btnEnableNotifications")));
      await tester.pumpAndSettle();

      expect(fakeNotificationService.hasPermission, isTrue);
      expect(find.text("Notifications Disabled"), findsNothing);
    });

    testWidgets("User-initiated SMS Intent flow opens preview dialog and launches intent honestly", (tester) async {
      tester.view.physicalSize = const Size(800, 1000);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      final repo = SimulatedAlertRepository();
      final gateway = FakeReportGateway();
      final store = InMemorySessionStore(initial: sampleSession());
      final sessionManager = SessionManager(gateway: gateway, store: store);
      addTearDown(sessionManager.dispose);

      final fakeNotificationService = FakeLocalNotificationService();
      final fakeHistoryStore = InMemoryNotificationHistoryStore();

      await tester.pumpWidget(
        MaterialApp(
          home: AlertsScreen(
            alertRepository: repo,
            sessionManager: sessionManager,
            isDemo: false,
            notificationService: fakeNotificationService,
            historyStore: fakeHistoryStore,
          ),
        ),
      );
      await tester.pumpAndSettle();

      // Tap 'Share SMS' button on the first alert
      final shareBtn = find.byKey(const Key("btnShareSms_sim-alert-001"));
      expect(shareBtn, findsOneWidget);
      await tester.tap(shareBtn);
      await tester.pumpAndSettle();

      // Verify preview dialog content
      expect(find.text("Share Disaster Advisory via SMS"), findsOneWidget);
      expect(find.textContaining("[RESQNET-AI EMERGENCY ADVISORY]"), findsOneWidget);
      expect(find.textContaining("Flash Flood Emergency Warning"), findsNWidgets(2));
      expect(find.textContaining("Transparency Protocol"), findsOneWidget);

      // Confirm intent launch
      await tester.enterText(find.byType(TextField).last, "+919876543210");
      final confirmBtn = find.byKey(const Key("btnConfirmOpenSms"));
      expect(confirmBtn, findsOneWidget);
      await tester.tap(confirmBtn);
      await tester.pumpAndSettle();

      // Verify intent was launched
      expect(fakeNotificationService.launchedSmsIntents.length, 1);
      expect(fakeNotificationService.launchedSmsIntents.first["phoneNumber"], "+919876543210");
      expect(fakeNotificationService.launchedSmsIntents.first["message"], contains("[RESQNET-AI EMERGENCY ADVISORY]"));

      // Verify repository recorded intent status update as messaging_app_opened
      expect(repo.recordedIntentUpdates.length, 1);
      expect(repo.recordedIntentUpdates.first["status"], "messaging_app_opened");
      expect(repo.recordedIntentUpdates.first["alert_id"], "sim-alert-001");
    });

    testWidgets("User-initiated SMS Intent cancellation records cancelled status", (tester) async {
      tester.view.physicalSize = const Size(800, 1000);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      final repo = SimulatedAlertRepository();
      final gateway = FakeReportGateway();
      final store = InMemorySessionStore(initial: sampleSession());
      final sessionManager = SessionManager(gateway: gateway, store: store);
      addTearDown(sessionManager.dispose);

      final fakeNotificationService = FakeLocalNotificationService();

      await tester.pumpWidget(
        MaterialApp(
          home: AlertsScreen(
            alertRepository: repo,
            sessionManager: sessionManager,
            isDemo: false,
            notificationService: fakeNotificationService,
          ),
        ),
      );
      await tester.pumpAndSettle();

      final shareBtn = find.byKey(const Key("btnShareSms_sim-alert-001"));
      await tester.tap(shareBtn);
      await tester.pumpAndSettle();

      // Tap Cancel
      await tester.tap(find.text("Cancel").last);
      await tester.pumpAndSettle();

      expect(fakeNotificationService.launchedSmsIntents.isEmpty, isTrue);
      expect(repo.recordedIntentUpdates.length, 1);
      expect(repo.recordedIntentUpdates.first["status"], "cancelled");
      expect(repo.recordedIntentUpdates.first["failure_code"], "user_cancelled");
    });

    testWidgets("Local alert simulation adds to history and triggers notification service", (tester) async {
      tester.view.physicalSize = const Size(800, 1000);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      final repo = SimulatedAlertRepository();
      final gateway = FakeReportGateway();
      final store = InMemorySessionStore(initial: sampleSession());
      final sessionManager = SessionManager(gateway: gateway, store: store);
      addTearDown(sessionManager.dispose);

      final fakeNotificationService = FakeLocalNotificationService();
      final fakeHistoryStore = InMemoryNotificationHistoryStore();

      final screen = AlertsScreen(
        alertRepository: repo,
        sessionManager: sessionManager,
        isDemo: true,
        notificationService: fakeNotificationService,
        historyStore: fakeHistoryStore,
      );

      await tester.pumpWidget(MaterialApp(home: screen));
      await tester.pumpAndSettle();

      // Trigger local notification via simulated method
      final alert = (await repo.fetchAlerts()).first;
      await fakeNotificationService.showNotification(
        id: 1234,
        title: alert.title,
        message: alert.message,
        severity: alert.severity,
        alertId: alert.id,
      );
      await fakeHistoryStore.save(ReceivedAlertNotification(
        id: "notif-1234",
        alertId: alert.id,
        title: alert.title,
        message: alert.message,
        severity: alert.severity,
        receivedAt: DateTime.now().toUtc(),
      ));

      // Toggle to History tab
      await tester.tap(find.byKey(const Key("tabAlertHistory")));
      await tester.pumpAndSettle();

      expect(find.text("Local Notification Archive"), findsOneWidget);
      expect(find.textContaining("Simulation: Flash Flood Emergency Warning"), findsOneWidget);

      // Tap Mark All Read
      await tester.tap(find.byKey(const Key("btnMarkAllRead")));
      await tester.pumpAndSettle();

      final history = await fakeHistoryStore.getHistory();
      expect(history.first.isRead, isTrue);
    });
  });
}
