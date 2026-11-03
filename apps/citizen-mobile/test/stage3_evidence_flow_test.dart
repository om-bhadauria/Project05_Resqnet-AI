import "dart:async";

import "package:flutter/material.dart";
import "package:flutter_test/flutter_test.dart";
import "package:resqnet_citizen/core/api_client.dart";
import "package:resqnet_citizen/models/incident_evidence.dart";
import "package:resqnet_citizen/models/report.dart";
import "package:resqnet_citizen/services/camera_service.dart";
import "package:resqnet_citizen/services/location_service.dart";
import "package:resqnet_citizen/services/session_manager.dart";
import "package:resqnet_citizen/services/session_store.dart";
import "package:resqnet_citizen/services/simulated_report_gateway.dart";

import "support/fakes.dart";

Future<void> _openLiveReport(
  WidgetTester tester, {
  required FakeReportGateway gateway,
  FakeLocationService? location,
  FakeCameraService? camera,
  FakeIncidentEvidenceRepository? evidence,
}) async {
  await pumpCitizenApp(
    tester,
    gateway: gateway,
    sessionStore: InMemorySessionStore(initial: sampleSession()),
    locationService: location ?? FakeLocationService(),
    cameraService: camera ?? FakeCameraService(),
    evidenceRepository: evidence ?? FakeIncidentEvidenceRepository(),
    size: const Size(390, 1500),
    clock: () => testNow,
  );
  await openTab(tester, "navReport");
}

Future<void> _enterDescription(WidgetTester tester) async {
  final field = find.byKey(const Key("descriptionField"));
  await tester.ensureVisible(field);
  await tester.pumpAndSettle();
  await tester.enterText(
    field,
    "Floodwater above the kerb near the underpass.",
  );
  await tester.pump();
}

Future<void> _tapKey(WidgetTester tester, String key) async {
  final finder = find.byKey(Key(key));
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

String _fieldText(WidgetTester tester, String key) {
  return tester
      .widget<TextFormField>(find.byKey(Key(key)))
      .controller!
      .text;
}

class _BlockingEvidenceRepository extends FakeIncidentEvidenceRepository {
  final Completer<IncidentEvidence> pendingUpload = Completer<IncidentEvidence>();

  @override
  Future<IncidentEvidence> uploadEvidence({
    required String incidentId,
    required String accessToken,
    required List<int> bytes,
    required String contentType,
    void Function(int sent, int total)? onProgress,
  }) {
    uploadCalls += 1;
    lastIncidentId = incidentId;
    lastAccessToken = accessToken;
    lastUploadBytes = bytes;
    lastContentType = contentType;
    onProgress?.call(bytes.length ~/ 2, bytes.length);
    return pendingUpload.future;
  }
}

Future<SessionManager> _openMyReportDetail(
  WidgetTester tester, {
  required FakeIncidentEvidenceRepository evidence,
  required InMemorySessionStore store,
}) async {
  final manager = SessionManager(
    gateway: FakeReportGateway(),
    store: store,
    clock: () => testNow,
  );
  addTearDown(manager.dispose);
  await pumpCitizenApp(
    tester,
    gateway: FakeReportGateway(),
    sessionStore: store,
    incidentRepository: FakeIncidentReadRepository(
      myItems: [sampleOwnedIncident(id: "incident-1")],
    ),
    evidenceRepository: evidence,
    sessionManager: manager,
    size: const Size(390, 1400),
    clock: () => testNow,
  );
  await tester.tap(find.byKey(const Key("navMyReports")));
  await tester.pumpAndSettle();
  final incidentCard = find.byKey(const Key("myReportCard-incident-1"));
  await tester.ensureVisible(incidentCard);
  await tester.pumpAndSettle();
  await tester.tap(incidentCard);
  await tester.pumpAndSettle();
  return manager;
}

void main() {
  group("GPS capture", () {
    testWidgets("current location is applied only after an explicit request", (
      tester,
    ) async {
      final gateway = FakeReportGateway();
      final location = FakeLocationService();
      await _openLiveReport(tester, gateway: gateway, location: location);

      expect(location.calls, 0);
      expect(_fieldText(tester, "latitudeField"), isEmpty);
      expect(_fieldText(tester, "longitudeField"), isEmpty);

      await _tapKey(tester, "useCurrentLocationButton");

      expect(location.calls, 1);
      expect(_fieldText(tester, "latitudeField"), "12.97160");
      expect(_fieldText(tester, "longitudeField"), "77.59460");
      expect(find.byKey(const Key("gpsAcquiredNotice")), findsOneWidget);
      expect(find.textContaining("nothing has been sent"), findsOneWidget);
      expect(gateway.submitCalls, 0);
    });

    testWidgets("a denied permission is reported and manual entry still works", (
      tester,
    ) async {
      final gateway = FakeReportGateway();
      final location = FakeLocationService(
        error: const LocationException(
          LocationFailureReason.permissionDenied,
          "Location permission was not granted. You can retry, or enter coordinates manually.",
        ),
      );
      await _openLiveReport(tester, gateway: gateway, location: location);

      await _tapKey(tester, "useCurrentLocationButton");

      expect(find.byKey(const Key("locationErrorNotice")), findsOneWidget);
      expect(
        find.textContaining("Location permission was not granted"),
        findsOneWidget,
      );
      expect(_fieldText(tester, "latitudeField"), isEmpty);

      await _enterDescription(tester);
      await tester.enterText(
        find.byKey(const Key("latitudeField")),
        "12.9716",
      );
      await tester.enterText(
        find.byKey(const Key("longitudeField")),
        "77.5946",
      );
      await _tapKey(tester, "submitButton");

      expect(gateway.submitCalls, 1);
      expect(gateway.lastDraft?.latitude, 12.9716);
      expect(gateway.lastDraft?.longitude, 77.5946);
    });

    testWidgets("permanent denial and disabled services get distinct guidance", (
      tester,
    ) async {
      final location = FakeLocationService(
        error: const LocationException(
          LocationFailureReason.permissionDeniedForever,
          "Location permission is permanently denied. Enable it in Android app settings, or enter coordinates manually.",
        ),
      );
      await _openLiveReport(tester, gateway: FakeReportGateway(), location: location);

      await _tapKey(tester, "useCurrentLocationButton");
      expect(find.textContaining("permanently denied"), findsOneWidget);

      location.error = const LocationException(
        LocationFailureReason.serviceDisabled,
        "Location services are turned off on this device. Turn them on and try again.",
      );
      await _tapKey(tester, "useCurrentLocationButton");
      expect(find.textContaining("turned off"), findsOneWidget);
      expect(location.calls, 2);
    });

    testWidgets("a timeout can be retried successfully", (tester) async {
      final location = FakeLocationService(
        error: const LocationException(
          LocationFailureReason.timeout,
          "Getting the current location timed out. Move to an open area and retry.",
        ),
      );
      await _openLiveReport(tester, gateway: FakeReportGateway(), location: location);

      await _tapKey(tester, "useCurrentLocationButton");
      expect(find.textContaining("timed out"), findsOneWidget);
      expect(find.byKey(const Key("gpsAcquiredNotice")), findsNothing);

      location.error = null;
      location.fix = sampleLocationFix(latitude: 18.5204, longitude: 73.8567);
      await _tapKey(tester, "useCurrentLocationButton");

      expect(location.calls, 2);
      expect(find.byKey(const Key("locationErrorNotice")), findsNothing);
      expect(find.byKey(const Key("gpsAcquiredNotice")), findsOneWidget);
      expect(_fieldText(tester, "latitudeField"), "18.52040");
      expect(_fieldText(tester, "longitudeField"), "73.85670");
    });

    testWidgets("GPS replacement needs confirmation and manual edits clear it", (
      tester,
    ) async {
      await _openLiveReport(tester, gateway: FakeReportGateway());

      await tester.enterText(find.byKey(const Key("latitudeField")), "1.0");
      await tester.enterText(find.byKey(const Key("longitudeField")), "2.0");

      final useLocation = find.byKey(const Key("useCurrentLocationButton"));
      await tester.ensureVisible(useLocation);
      await tester.pumpAndSettle();
      await tester.tap(useLocation);
      // The locating indicator animates while the dialog waits for a decision,
      // so pump fixed frames instead of waiting for the tree to settle.
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 300));
      expect(
        find.byKey(const Key("globeReplaceLocationDialog")),
        findsOneWidget,
      );
      await tester.tap(find.byKey(const Key("globeReplaceCoordinates")));
      await tester.pumpAndSettle();

      expect(_fieldText(tester, "latitudeField"), "12.97160");
      expect(_fieldText(tester, "longitudeField"), "77.59460");
      expect(find.byKey(const Key("gpsAcquiredNotice")), findsOneWidget);

      await tester.enterText(find.byKey(const Key("latitudeField")), "13.0");
      await tester.pumpAndSettle();
      expect(find.byKey(const Key("gpsAcquiredNotice")), findsNothing);
    });
  });

  group("Camera evidence", () {
    testWidgets("camera denial is reported and submission remains possible", (
      tester,
    ) async {
      final gateway = FakeReportGateway();
      final camera = FakeCameraService(
        error: const CameraCaptureException(
          CameraFailureReason.permissionDenied,
          "Camera permission was not granted. Enable it in Android app settings, or submit without a photo.",
        ),
      );
      await _openLiveReport(tester, gateway: gateway, camera: camera);

      await _tapKey(tester, "captureEvidenceButton");
      expect(find.byKey(const Key("evidenceCaptureError")), findsOneWidget);
      expect(find.textContaining("Camera permission was not granted"), findsOneWidget);
      expect(find.byKey(const Key("evidencePreview")), findsNothing);

      await _enterDescription(tester);
      await _tapKey(tester, "submitButton");
      expect(gateway.submitCalls, 1);
    });

    testWidgets("a captured photo previews, can be retaken, and removed", (
      tester,
    ) async {
      final camera = FakeCameraService(result: sampleCapturedEvidence());
      await _openLiveReport(
        tester,
        gateway: FakeReportGateway(),
        camera: camera,
      );

      await _tapKey(tester, "captureEvidenceButton");
      expect(camera.calls, 1);
      expect(find.byKey(const Key("evidencePreview")), findsOneWidget);
      expect(find.byKey(const Key("retakeEvidenceButton")), findsOneWidget);
      expect(find.byKey(const Key("removeEvidenceButton")), findsOneWidget);

      await _tapKey(tester, "retakeEvidenceButton");
      expect(camera.calls, 2);
      expect(find.byKey(const Key("evidencePreview")), findsOneWidget);

      await _tapKey(tester, "removeEvidenceButton");
      expect(find.byKey(const Key("evidencePreview")), findsNothing);
      expect(find.byKey(const Key("captureEvidenceButton")), findsOneWidget);
    });

    testWidgets("oversized and unsupported captures are rejected before upload", (
      tester,
    ) async {
      final camera = FakeCameraService(
        error: const CameraCaptureException(
          CameraFailureReason.tooLarge,
          "The photo is larger than 5.0 MB. Retake it at a lower resolution.",
        ),
      );
      await _openLiveReport(tester, gateway: FakeReportGateway(), camera: camera);

      await _tapKey(tester, "captureEvidenceButton");
      expect(find.textContaining("larger than 5.0 MB"), findsOneWidget);

      camera.error = const CameraCaptureException(
        CameraFailureReason.unsupportedFormat,
        "The camera returned an unsupported image format. Only JPEG and PNG photos are accepted.",
      );
      await _tapKey(tester, "captureEvidenceButton");
      expect(
        find.textContaining("unsupported image format"),
        findsOneWidget,
      );

      camera.error = null;
      camera.result = sampleCapturedEvidence();
      await _tapKey(tester, "captureEvidenceButton");
      expect(find.byKey(const Key("evidenceCaptureError")), findsNothing);
      expect(find.byKey(const Key("evidencePreview")), findsOneWidget);
    });
  });

  group("Evidence upload", () {
    testWidgets("an accepted report uploads the photo to its reference", (
      tester,
    ) async {
      final gateway = FakeReportGateway(submissionReference: "incident-abc");
      final evidence = FakeIncidentEvidenceRepository();
      final camera = FakeCameraService(result: sampleCapturedEvidence());
      await _openLiveReport(
        tester,
        gateway: gateway,
        camera: camera,
        evidence: evidence,
      );

      await _enterDescription(tester);
      await _tapKey(tester, "captureEvidenceButton");
      await _tapKey(tester, "submitButton");

      expect(gateway.submitCalls, 1);
      expect(evidence.uploadCalls, 1);
      expect(evidence.lastIncidentId, "incident-abc");
      expect(evidence.lastAccessToken, "stored-token");
      expect(evidence.lastContentType, "image/png");
      expect(evidence.lastUploadBytes, samplePngBytes);
      expect(find.textContaining("uploaded and attached"), findsOneWidget);
      expect(find.byKey(const Key("evidencePreview")), findsNothing);
      expect(find.byKey(const Key("viewStatusButton")), findsOneWidget);
    });

    testWidgets("photo capture stays usable for a report submitted next", (
      tester,
    ) async {
      final gateway = FakeReportGateway(submissionReference: "incident-abc");
      final camera = FakeCameraService(result: sampleCapturedEvidence());
      await _openLiveReport(tester, gateway: gateway, camera: camera);

      await _enterDescription(tester);
      await _tapKey(tester, "submitButton");
      expect(gateway.submitCalls, 1);
      expect(find.byKey(const Key("viewStatusButton")), findsOneWidget);

      await _tapKey(tester, "captureEvidenceButton");
      expect(camera.calls, 1);
      expect(find.byKey(const Key("evidencePreview")), findsOneWidget);
      expect(find.byKey(const Key("retakeEvidenceButton")), findsOneWidget);
      expect(find.byKey(const Key("removeEvidenceButton")), findsOneWidget);
      expect(
        find.textContaining("uploaded only if you submit another report"),
        findsOneWidget,
      );

      await _tapKey(tester, "removeEvidenceButton");
      expect(find.byKey(const Key("evidencePreview")), findsNothing);
      expect(find.byKey(const Key("captureEvidenceButton")), findsOneWidget);
    });

    testWidgets("progress is shown and success is claimed only after confirmation", (
      tester,
    ) async {
      final gateway = FakeReportGateway(submissionReference: "incident-abc");
      final evidence = _BlockingEvidenceRepository();
      final camera = FakeCameraService(result: sampleCapturedEvidence());
      await _openLiveReport(
        tester,
        gateway: gateway,
        camera: camera,
        evidence: evidence,
      );

      await _enterDescription(tester);
      await _tapKey(tester, "captureEvidenceButton");
      await _tapKey(tester, "submitButton");

      expect(
        find.byKey(const Key("evidenceUploadProgress")),
        findsOneWidget,
      );
      expect(find.textContaining("50% uploaded"), findsOneWidget);
      expect(find.textContaining("Uploading photo evidence"), findsOneWidget);
      expect(find.textContaining("uploaded and attached"), findsNothing);

      evidence.pendingUpload.complete(
        sampleIncidentEvidence(incidentId: "incident-abc"),
      );
      await tester.pumpAndSettle();

      expect(find.byKey(const Key("evidenceUploadProgress")), findsNothing);
      expect(find.textContaining("uploaded and attached"), findsOneWidget);
    });

    testWidgets("evidence failure keeps the report and retries the upload only", (
      tester,
    ) async {
      final gateway = FakeReportGateway(submissionReference: "incident-abc");
      final evidence = FakeIncidentEvidenceRepository(
        uploadError: const ApiException(
          "Evidence storage is temporarily unavailable.",
          statusCode: 500,
        ),
      );
      final camera = FakeCameraService(result: sampleCapturedEvidence());
      await _openLiveReport(
        tester,
        gateway: gateway,
        camera: camera,
        evidence: evidence,
      );

      await _enterDescription(tester);
      await _tapKey(tester, "captureEvidenceButton");
      await _tapKey(tester, "submitButton");

      expect(gateway.submitCalls, 1);
      expect(evidence.uploadCalls, 1);
      expect(find.textContaining("NOT uploaded"), findsOneWidget);
      expect(find.textContaining("retry the photo upload only"), findsOneWidget);
      expect(
        find.byKey(const Key("retryEvidenceUploadButton")),
        findsOneWidget,
      );
      expect(
        find.byKey(const Key("discardPendingEvidenceButton")),
        findsOneWidget,
      );

      evidence.uploadError = null;
      await _tapKey(tester, "retryEvidenceUploadButton");

      expect(gateway.submitCalls, 1);
      expect(evidence.uploadCalls, 2);
      expect(find.textContaining("uploaded and attached"), findsOneWidget);
      expect(
        find.byKey(const Key("retryEvidenceUploadButton")),
        findsNothing,
      );
      expect(find.byKey(const Key("incidentStatusDetail")), findsNothing);
    });

    testWidgets("a pending photo blocks a second report submission", (
      tester,
    ) async {
      final gateway = FakeReportGateway(submissionReference: "incident-abc");
      final evidence = FakeIncidentEvidenceRepository(
        uploadError: const ApiException(
          "Evidence storage is temporarily unavailable.",
          statusCode: 500,
        ),
      );
      final camera = FakeCameraService(result: sampleCapturedEvidence());
      await _openLiveReport(
        tester,
        gateway: gateway,
        camera: camera,
        evidence: evidence,
      );

      await _enterDescription(tester);
      await _tapKey(tester, "captureEvidenceButton");
      await _tapKey(tester, "submitButton");
      expect(gateway.submitCalls, 1);

      await _enterDescription(tester);
      await _tapKey(tester, "submitButton");

      expect(gateway.submitCalls, 1);
      expect(
        find.textContaining("previous report's photo is still pending"),
        findsOneWidget,
      );
    });

    testWidgets("a duplicate 409 uploads evidence to the preserved reference", (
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
      final evidence = FakeIncidentEvidenceRepository();
      final camera = FakeCameraService(result: sampleCapturedEvidence());
      await _openLiveReport(
        tester,
        gateway: gateway,
        camera: camera,
        evidence: evidence,
      );

      await _enterDescription(tester);
      await _tapKey(tester, "captureEvidenceButton");
      await _tapKey(tester, "submitButton");

      expect(gateway.submitCalls, 1);
      expect(evidence.uploadCalls, 1);
      expect(evidence.lastIncidentId, "incident-existing");
      expect(find.textContaining("uploaded and attached"), findsOneWidget);
    });

    testWidgets("Demo mode offers no GPS or camera controls", (tester) async {
      final location = FakeLocationService();
      final camera = FakeCameraService();
      await pumpCitizenApp(
        tester,
        gateway: SimulatedReportGateway(),
        sessionStore: InMemorySessionStore(),
        locationService: location,
        cameraService: camera,
        size: const Size(390, 1500),
        clock: () => testNow,
      );
      await openTab(tester, "navReport");

      expect(find.byKey(const Key("demoCaptureNotice")), findsOneWidget);
      expect(
        find.byKey(const Key("useCurrentLocationButton")),
        findsNothing,
      );
      expect(find.byKey(const Key("captureEvidenceButton")), findsNothing);
      expect(find.text("Photo evidence is unavailable in Demo mode."), findsOneWidget);
      expect(location.calls, 0);
      expect(camera.calls, 0);
    });
  });

  group("My report evidence", () {
    testWidgets("authorized metadata and content are rendered for the owner", (
      tester,
    ) async {
      final evidence = FakeIncidentEvidenceRepository(
        evidence: sampleIncidentEvidence(),
      );
      await _openMyReportDetail(
        tester,
        evidence: evidence,
        store: InMemorySessionStore(initial: sampleSession()),
      );

      expect(find.byKey(const Key("myReportEvidenceSection")), findsOneWidget);
      expect(find.byKey(const Key("myReportEvidenceImage")), findsOneWidget);
      expect(find.text("PNG"), findsOneWidget);
      expect(find.text("68 B"), findsOneWidget);
      expect(
        find.textContaining("available only to your signed-in account"),
        findsOneWidget,
      );
      expect(evidence.fetchCalls, 1);
      expect(evidence.contentCalls, 1);
      expect(evidence.lastIncidentId, "incident-1");
      expect(evidence.lastEvidenceId, "evidence-1");
      expect(evidence.lastAccessToken, "stored-token");
    });

    testWidgets("no attached evidence is stated honestly", (tester) async {
      final evidence = FakeIncidentEvidenceRepository();
      await _openMyReportDetail(
        tester,
        evidence: evidence,
        store: InMemorySessionStore(initial: sampleSession()),
      );

      expect(find.byKey(const Key("myReportEvidenceEmpty")), findsOneWidget);
      expect(
        find.text("No photo evidence is attached to this report."),
        findsOneWidget,
      );
      expect(evidence.contentCalls, 0);
    });

    testWidgets("an evidence read error is retryable", (tester) async {
      final evidence = FakeIncidentEvidenceRepository(
        fetchError: const ApiException(
          "Evidence could not be loaded.",
          statusCode: 500,
        ),
      );
      await _openMyReportDetail(
        tester,
        evidence: evidence,
        store: InMemorySessionStore(initial: sampleSession()),
      );

      expect(find.byKey(const Key("myReportEvidenceError")), findsOneWidget);
      expect(find.textContaining("Evidence could not be loaded."), findsOneWidget);

      evidence.fetchError = null;
      evidence.evidence = sampleIncidentEvidence();
      await tester.tap(find.text("Retry"));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key("myReportEvidenceImage")), findsOneWidget);
      expect(evidence.fetchCalls, 2);
    });

    testWidgets("an unauthorized evidence read clears the session", (
      tester,
    ) async {
      final store = InMemorySessionStore(initial: sampleSession());
      final evidence = FakeIncidentEvidenceRepository(
        evidence: sampleIncidentEvidence(),
        contentError: const ApiException(
          "Authentication is required or the session has expired.",
          statusCode: 401,
        ),
      );
      final manager = await _openMyReportDetail(
        tester,
        evidence: evidence,
        store: store,
      );

      expect(find.byKey(const Key("emailField")), findsOneWidget);
      expect(find.textContaining("session expired or was rejected"), findsOneWidget);
      expect(manager.status, SessionStatus.signedOut);
      expect(store.current, isNull);
    });
  });
}
