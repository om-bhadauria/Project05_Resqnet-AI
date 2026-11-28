import "package:flutter/material.dart";
import "package:flutter_test/flutter_test.dart";
import "package:resqnet_citizen/models/offline_report.dart";
import "package:resqnet_citizen/models/report.dart";
import "package:resqnet_citizen/services/offline_report_store.dart";
import "package:resqnet_citizen/services/report_sync_service.dart";
import "package:resqnet_citizen/services/session_manager.dart";
import "package:resqnet_citizen/services/session_store.dart";

import "support/fakes.dart";

void main() {
  group("ReportSyncService Offline Resilience", () {
    late InMemoryOfflineReportStore store;
    late FakeReportGateway gateway;
    late InMemorySessionStore sessionStore;
    late SessionManager sessionManager;
    late FakeIncidentEvidenceRepository evidenceRepo;
    late ReportSyncService syncService;

    setUp(() async {
      store = InMemoryOfflineReportStore();
      gateway = FakeReportGateway(submissionReference: "incident-test-1");
      sessionStore = InMemorySessionStore(initial: sampleSession());
      sessionManager = SessionManager(
        gateway: gateway,
        store: sessionStore,
        clock: () => testNow,
      );
      await sessionManager.restore();
      evidenceRepo = FakeIncidentEvidenceRepository();
      syncService = ReportSyncService(
        store: store,
        gateway: gateway,
        sessionManager: sessionManager,
        evidenceRepository: evidenceRepo,
      );
      await syncService.initialize();
    });

    tearDown(() {
      sessionManager.dispose();
      syncService.dispose();
    });

    test("saves draft locally and restores across store reload", () async {
      const draft = ReportDraft(
        category: "urban_waterlogging",
        description: "Waterlogging at railway underpass",
        locationText: "East Station",
        latitude: 12.9716,
        longitude: 77.5946,
      );

      final saved = await syncService.saveDraft(draft: draft);
      expect(saved.status, OfflineReportStatus.draft);
      expect(saved.description, "Waterlogging at railway underpass");
      expect(syncService.drafts.length, 1);
      expect(syncService.pendingCount, 0);

      // Verify persistence by reloading from store
      final newStoreService = ReportSyncService(
        store: store,
        gateway: gateway,
        sessionManager: sessionManager,
        evidenceRepository: evidenceRepo,
      );
      await newStoreService.initialize();
      expect(newStoreService.drafts.length, 1);
      expect(newStoreService.drafts.first.id, saved.id);
      expect(newStoreService.drafts.first.locationText, "East Station");
    });

    test("enqueues report for sync and submits when online", () async {
      const draft = ReportDraft(
        category: "flood",
        description: "Severe road flooding up to waist height",
        locationText: "Main Avenue",
        latitude: 12.9716,
        longitude: 77.5946,
      );

      final photo = sampleCapturedEvidence();
      final report = await syncService.enqueueForSync(
        draft: draft,
        evidence: photo,
        autoSync: false,
      );

      expect(report.status, OfflineReportStatus.pendingSync);
      expect(report.hasPhoto, isTrue);
      expect(syncService.pendingCount, 1);

      // Run synchronization
      final success = await syncService.syncReport(report.id);
      expect(success, isTrue);

      final synced = syncService.getReport(report.id)!;
      expect(synced.status, OfflineReportStatus.submitted);
      expect(synced.serverReference, "incident-test-1");
      expect(synced.photoStatus, OfflinePhotoStatus.uploaded);
      expect(gateway.submitCalls, 1);
      expect(evidenceRepo.uploadCalls, 1);
    });

    test("handles network outage during sync, increments retryCount, and recovers", () async {
      const draft = ReportDraft(
        category: "flood",
        description: "Flood water encroaching onto homes",
        locationText: "Riverbank Sector 4",
      );

      // Simulate network connection failure (statusCode: null)
      gateway.submitError = const ReportGatewayException(
        "Network connection failed",
        statusCode: null,
      );

      final report = await syncService.enqueueForSync(
        draft: draft,
        autoSync: true,
      );

      // Wait a tick for autoSync future
      await Future<void>.delayed(Duration.zero);

      final failed = syncService.getReport(report.id)!;
      expect(failed.status, OfflineReportStatus.failedSync);
      expect(failed.syncError, "Network connection failed");
      expect(failed.retryCount, 1);

      // Network restored
      gateway.submitError = null;
      await syncService.retryReport(report.id);

      final recovered = syncService.getReport(report.id)!;
      expect(recovered.status, OfflineReportStatus.submitted);
      expect(recovered.serverReference, "incident-test-1");
      expect(recovered.syncError, isNull);
    });

    test("handles duplicate submission 409 preserving existing reference", () async {
      const draft = ReportDraft(
        category: "urban_waterlogging",
        description: "Duplicate report description",
        locationText: "South Ring",
      );

      // 409 duplicate submission
      gateway.submitError = const ReportGatewayException(
        "An identical report was submitted recently.",
        statusCode: 409,
        code: "duplicate_submission",
        incidentId: "existing-uuid-999",
      );

      final report = await syncService.enqueueForSync(
        draft: draft,
        autoSync: false,
      );

      final success = await syncService.syncReport(report.id);
      expect(success, isTrue);

      final updated = syncService.getReport(report.id)!;
      expect(updated.status, OfflineReportStatus.submitted);
      expect(updated.serverReference, "existing-uuid-999");
      expect(sessionManager.lastSubmissionReference, "existing-uuid-999");
    });

    test("handles token expiration 401 and signs out gracefully", () async {
      const draft = ReportDraft(
        category: "flood",
        description: "Flooding near school",
        locationText: "School Road",
      );

      // 401 Unauthorized
      gateway.submitError = const ReportGatewayException(
        "Session expired",
        statusCode: 401,
      );

      final report = await syncService.enqueueForSync(
        draft: draft,
        autoSync: false,
      );

      final success = await syncService.syncReport(report.id);
      expect(success, isFalse);

      final updated = syncService.getReport(report.id)!;
      expect(updated.status, OfflineReportStatus.failedSync);
      expect(updated.syncError, contains("session expired"));
      expect(sessionManager.isAuthenticated, isFalse);
    });

    test("retries photo upload independently when initial upload fails", () async {
      const draft = ReportDraft(
        category: "flood",
        description: "Waterlogging with photo",
        locationText: "Bridge Pier",
      );

      final photo = sampleCapturedEvidence();
      evidenceRepo.uploadError = StateError("Upload timeout");

      final report = await syncService.enqueueForSync(
        draft: draft,
        evidence: photo,
        autoSync: false,
      );

      await syncService.syncReport(report.id);

      final submittedWithPhotoFail = syncService.getReport(report.id)!;
      expect(submittedWithPhotoFail.status, OfflineReportStatus.submitted);
      expect(submittedWithPhotoFail.photoStatus, OfflinePhotoStatus.failed);
      expect(submittedWithPhotoFail.serverReference, "incident-test-1");

      // Now photo upload works
      evidenceRepo.uploadError = null;
      await syncService.retryReport(report.id);

      final fullyUploaded = syncService.getReport(report.id)!;
      expect(fullyUploaded.status, OfflineReportStatus.submitted);
      expect(fullyUploaded.photoStatus, OfflinePhotoStatus.uploaded);
    });
  });

  group("Offline UI Reporting Flow", () {
    testWidgets("renders save as draft button and offline sync banner", (tester) async {
      final gateway = FakeReportGateway();
      final store = InMemoryOfflineReportStore();
      final sessionStore = InMemorySessionStore(initial: sampleSession());
      final sessionManager = SessionManager(
        gateway: gateway,
        store: sessionStore,
        clock: () => testNow,
      );
      await sessionManager.restore();

      final syncService = ReportSyncService(
        store: store,
        gateway: gateway,
        sessionManager: sessionManager,
        evidenceRepository: FakeIncidentEvidenceRepository(),
      );
      await syncService.initialize();

      // Enqueue a pending report so the banner displays
      await syncService.enqueueForSync(
        draft: const ReportDraft(
          category: "flood",
          description: "Pending item in queue",
          locationText: "Loc 1",
        ),
        autoSync: false,
      );

      await pumpCitizenApp(
        tester,
        gateway: gateway,
        sessionStore: sessionStore,
        sessionManager: sessionManager,
        offlineReportStore: store,
        syncService: syncService,
        eventRepository: FakeEventRepository(),
        incidentRepository: FakeIncidentReadRepository(),
      );

      await openTab(tester, "navReport");
      expect(find.byKey(const Key("saveDraftButton")), findsOneWidget);
      expect(find.byKey(const Key("offlineSyncQueueBanner")), findsOneWidget);
      expect(find.text("1 report(s) pending synchronization"), findsOneWidget);

      // Tap "Save as draft" with valid description
      await tester.enterText(
        find.byKey(const Key("descriptionField")),
        "Testing offline draft save functionality",
      );
      final saveDraftBtn = find.byKey(const Key("saveDraftButton"));
      await tester.ensureVisible(saveDraftBtn);
      await tester.pumpAndSettle();
      await tester.tap(saveDraftBtn);
      await tester.pumpAndSettle();

      expect(find.text("Report draft saved locally with status: Draft."), findsOneWidget);
      expect(syncService.drafts.length, 1);
    });
  });
}
