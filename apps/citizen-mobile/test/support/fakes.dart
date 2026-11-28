import "dart:async";
import "dart:convert";
import "dart:typed_data";

import "package:flutter/material.dart";
import "package:flutter_test/flutter_test.dart";
import "package:resqnet_citizen/app/app.dart";
import "package:resqnet_citizen/core/api_client.dart";
import "package:resqnet_citizen/globe/globe_web_host.dart";
import "package:resqnet_citizen/models/captured_evidence.dart";
import "package:resqnet_citizen/models/disaster_event.dart";
import "package:resqnet_citizen/models/incident_evidence.dart";
import "package:resqnet_citizen/models/owned_incident.dart";
import "package:resqnet_citizen/models/public_incident.dart";
import "package:resqnet_citizen/models/report.dart";
import "package:resqnet_citizen/models/session.dart";
import "package:resqnet_citizen/services/camera_service.dart";
import "package:resqnet_citizen/services/event_repository.dart";
import "package:resqnet_citizen/services/incident_evidence_repository.dart";
import "package:resqnet_citizen/services/incident_repository.dart";
import "package:resqnet_citizen/services/location_service.dart";
import "package:resqnet_citizen/services/offline_report_store.dart";
import "package:resqnet_citizen/services/report_sync_service.dart";
import "package:resqnet_citizen/services/session_manager.dart";
import "package:resqnet_citizen/services/session_store.dart";

final DateTime testNow = DateTime.utc(2026, 11, 2, 12);

final Uint8List samplePngBytes = base64Decode(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==",
);

LocationFix sampleLocationFix({
  double latitude = 12.9716,
  double longitude = 77.5946,
  double? accuracyMeters = 8,
}) {
  return LocationFix(
    latitude: latitude,
    longitude: longitude,
    accuracyMeters: accuracyMeters,
    capturedAt: testNow,
  );
}

CapturedEvidence sampleCapturedEvidence({Uint8List? bytes}) {
  return CapturedEvidence(
    bytes: bytes ?? samplePngBytes,
    mediaType: EvidenceMediaType.png,
    capturedAt: testNow,
  );
}

IncidentEvidence sampleIncidentEvidence({
  String id = "evidence-1",
  String incidentId = "incident-1",
  String mediaType = "image/png",
  int byteSize = 68,
}) {
  return IncidentEvidence(
    id: id,
    incidentId: incidentId,
    mediaType: mediaType,
    byteSize: byteSize,
    uploadedAt: testNow,
  );
}

CitizenSession sampleSession({DateTime? expiresAt}) {
  return CitizenSession(
    accessToken: "stored-token",
    email: "citizen@example.test",
    role: "citizen",
    expiresAt: expiresAt ?? testNow.add(const Duration(hours: 1)),
  );
}

Map<String, dynamic> sampleEventJson({
  String id = "evt-1",
  String? sourceSeverity = "red",
}) {
  return {
    "id": id,
    "hazard": "flood",
    "hazard_label": "Flood",
    "title": "Severe flooding in Central District",
    "description": "River levels are above the warning threshold.",
    "location": {
      "label": "Central District",
      "latitude": 12.9716,
      "longitude": 77.5946,
    },
    "occurrence_at": "2026-11-02T06:00:00Z",
    "first_detected_at": "2026-11-02T06:10:00Z",
    "last_updated_at": "2026-11-02T08:30:00Z",
    "verification_status": "verified",
    "freshness": "current",
    "source_severity": sourceSeverity,
    "source_status": "active",
    "sources": [
      {
        "provider_name": "GDACS",
        "is_primary": true,
        "attribution": "Global Disaster Alert and Coordination System",
        "source_url": "https://www.gdacs.org/",
        "retrieved_at": "2026-11-02T08:30:00Z",
        "source_severity": sourceSeverity,
      },
    ],
  };
}

Map<String, dynamic> sampleIncidentJson({
  String id = "incident-1",
  bool isDemo = false,
}) {
  return {
    "id": id,
    "category": "flood",
    "summary": "Flooding reported near a public underpass in Central District.",
    "location": {
      "label": "Central District",
      "latitude": 12.97,
      "longitude": 77.59,
      "precision": "2dp",
      "precision_meters": 1100,
    },
    "observed_at": "2026-11-02T07:00:00Z",
    "reported_at": "2026-11-02T07:05:00Z",
    "observed_status": "active",
    "estimated_risk": "high",
    "verification_status": "unverified",
    "is_demo": isDemo,
    "data_classification": isDemo ? "demo" : "operational",
  };
}

Map<String, dynamic> sampleOwnedIncidentJson({
  String id = "incident-1",
  String description = "Floodwater is blocking the underpass steps.",
  String verificationStatus = "unverified",
  String observedStatus = "reported",
  bool isDemo = false,
}) {
  return {
    "id": id,
    "category": "flood",
    "description": description,
    "location": {
      "label": "Central District underpass",
      "latitude": 12.9716,
      "longitude": 77.5946,
    },
    "observed_at": "2026-11-02T07:00:00Z",
    "reported_at": "2026-11-02T07:05:00Z",
    "observed_status": observedStatus,
    "estimated_risk": "unknown",
    "verification_status": verificationStatus,
    "source": "citizen_report",
    "is_demo": isDemo,
  };
}

DisasterEvent sampleEvent({String id = "evt-1", String? sourceSeverity = "red"}) {
  return DisasterEvent.fromJson(
    sampleEventJson(id: id, sourceSeverity: sourceSeverity),
  );
}

PublicIncident sampleIncident({String id = "incident-1", bool isDemo = false}) {
  return PublicIncident.fromJson(
    sampleIncidentJson(id: id, isDemo: isDemo),
  );
}

OwnedIncident sampleOwnedIncident({
  String id = "incident-1",
  String description = "Floodwater is blocking the underpass steps.",
  String verificationStatus = "unverified",
  String observedStatus = "reported",
  bool isDemo = false,
}) {
  return OwnedIncident.fromJson(
    sampleOwnedIncidentJson(
      id: id,
      description: description,
      verificationStatus: verificationStatus,
      observedStatus: observedStatus,
      isDemo: isDemo,
    ),
  );
}

class FakeReportGateway implements ReportGateway {
  FakeReportGateway({
    this.role = "citizen",
    this.loginError,
    this.submitError,
    this.submissionReference = "incident-abc",
  });

  final String role;
  Object? loginError;
  Object? submitError;
  String submissionReference;

  int loginCalls = 0;
  int submitCalls = 0;
  ReportDraft? lastDraft;
  String? lastToken;

  @override
  GatewayMode get mode => GatewayMode.live;

  @override
  bool get requiresAuthentication => true;

  @override
  Future<LoginResult> login({
    required String email,
    required String password,
  }) async {
    loginCalls += 1;
    final error = loginError;
    if (error != null) {
      throw error;
    }
    return LoginResult(
      accessToken: "token-1",
      role: role,
      email: email,
      expiresIn: 3600,
    );
  }

  @override
  Future<SubmissionResult> submit({
    required ReportDraft draft,
    String? accessToken,
  }) async {
    submitCalls += 1;
    lastDraft = draft;
    lastToken = accessToken;
    final error = submitError;
    if (error != null) {
      throw error;
    }
    return SubmissionResult(
      reference: submissionReference,
      simulated: false,
    );
  }
}

class BlockingLoginGateway extends FakeReportGateway {
  final Completer<LoginResult> pendingLogin = Completer<LoginResult>();

  @override
  Future<LoginResult> login({
    required String email,
    required String password,
  }) {
    loginCalls += 1;
    return pendingLogin.future;
  }
}

class FakeEventRepository implements EventRepository {
  FakeEventRepository({List<DisasterEvent>? items, this.error, this.detailError})
    : items = items ?? const [];

  List<DisasterEvent> items;
  Object? error;
  Object? detailError;
  int calls = 0;
  int detailCalls = 0;
  int? lastLimit;
  int? lastOffset;
  String? lastHazard;
  String? lastEventId;

  @override
  Future<EventFeedPage> fetchEvents({
    int limit = 20,
    int offset = 0,
    String? hazard,
  }) async {
    calls += 1;
    lastLimit = limit;
    lastOffset = offset;
    lastHazard = hazard;
    final failure = error;
    if (failure != null) {
      throw failure;
    }
    final matching = hazard == null
        ? items
        : items.where((event) => event.hazard == hazard).toList();
    final page = offset >= matching.length
        ? <DisasterEvent>[]
        : matching.skip(offset).take(limit).toList();
    return EventFeedPage(
      items: page,
      total: matching.length,
      limit: limit,
      offset: offset,
    );
  }

  @override
  Future<DisasterEvent> fetchEvent(String eventId) async {
    detailCalls += 1;
    lastEventId = eventId;
    final failure = detailError;
    if (failure != null) {
      throw failure;
    }
    for (final event in items) {
      if (event.id == eventId) {
        return event;
      }
    }
    throw const ApiException(
      "The requested record was not found.",
      statusCode: 404,
    );
  }
}

class FakeIncidentReadRepository implements IncidentReadRepository {
  FakeIncidentReadRepository({
    List<PublicIncident>? items,
    List<OwnedIncident>? myItems,
    this.listError,
    this.detailError,
    this.myListError,
  }) : items = items ?? const [],
       myItems = myItems ?? const [];

  List<PublicIncident> items;
  List<OwnedIncident> myItems;
  Object? listError;
  Object? detailError;
  Object? myListError;
  int listCalls = 0;
  int detailCalls = 0;
  int myListCalls = 0;
  String? lastIncidentId;
  String? lastAccessToken;
  int? lastLimit;
  int? lastOffset;

  @override
  Future<List<PublicIncident>> fetchPublicIncidents() async {
    listCalls += 1;
    final failure = listError;
    if (failure != null) {
      throw failure;
    }
    return items;
  }

  @override
  Future<PublicIncident> fetchPublicIncident(String incidentId) async {
    detailCalls += 1;
    lastIncidentId = incidentId;
    final failure = detailError;
    if (failure != null) {
      throw failure;
    }
    for (final incident in items) {
      if (incident.id == incidentId) {
        return incident;
      }
    }
    throw const ApiException("The requested record was not found.", statusCode: 404);
  }

  @override
  Future<OwnedIncidentPage> fetchMyIncidents({
    required String accessToken,
    int limit = 20,
    int offset = 0,
  }) async {
    myListCalls += 1;
    lastAccessToken = accessToken;
    lastLimit = limit;
    lastOffset = offset;
    final failure = myListError;
    if (failure != null) {
      throw failure;
    }
    final page = offset >= myItems.length
        ? <OwnedIncident>[]
        : myItems.skip(offset).take(limit).toList();
    return OwnedIncidentPage(
      items: page,
      total: myItems.length,
      limit: limit,
      offset: offset,
    );
  }
}

class FakeLocationService implements LocationService {
  FakeLocationService({this.fix, this.error});

  LocationFix? fix;
  Object? error;
  int calls = 0;

  @override
  Future<LocationFix> currentLocation() async {
    calls += 1;
    final failure = error;
    if (failure != null) {
      throw failure;
    }
    return fix ?? sampleLocationFix();
  }
}

class FakeCameraService implements CameraService {
  FakeCameraService({this.result, this.error});

  CapturedEvidence? result;
  Object? error;
  int calls = 0;

  @override
  Future<CapturedEvidence?> capturePhoto() async {
    calls += 1;
    final failure = error;
    if (failure != null) {
      throw failure;
    }
    return result;
  }
}

class FakeIncidentEvidenceRepository implements IncidentEvidenceRepository {
  FakeIncidentEvidenceRepository({
    this.evidence,
    Uint8List? content,
    this.fetchError,
    this.uploadError,
    this.contentError,
  }) : content = content ?? samplePngBytes;

  IncidentEvidence? evidence;
  Uint8List content;
  Object? fetchError;
  Object? uploadError;
  Object? contentError;

  int fetchCalls = 0;
  int uploadCalls = 0;
  int contentCalls = 0;
  String? lastIncidentId;
  String? lastEvidenceId;
  String? lastAccessToken;
  List<int>? lastUploadBytes;
  String? lastContentType;

  @override
  Future<IncidentEvidence?> fetchEvidence({
    required String incidentId,
    required String accessToken,
  }) async {
    fetchCalls += 1;
    lastIncidentId = incidentId;
    lastAccessToken = accessToken;
    final failure = fetchError;
    if (failure != null) {
      throw failure;
    }
    return evidence;
  }

  @override
  Future<IncidentEvidence> uploadEvidence({
    required String incidentId,
    required String accessToken,
    required List<int> bytes,
    required String contentType,
    void Function(int sent, int total)? onProgress,
  }) async {
    uploadCalls += 1;
    lastIncidentId = incidentId;
    lastAccessToken = accessToken;
    lastUploadBytes = bytes;
    lastContentType = contentType;
    onProgress?.call(bytes.length, bytes.length);
    final failure = uploadError;
    if (failure != null) {
      throw failure;
    }
    final stored = evidence ?? sampleIncidentEvidence(incidentId: incidentId);
    evidence = stored;
    return stored;
  }

  @override
  Future<Uint8List> fetchEvidenceContent({
    required String incidentId,
    required String evidenceId,
    required String accessToken,
  }) async {
    contentCalls += 1;
    lastIncidentId = incidentId;
    lastEvidenceId = evidenceId;
    lastAccessToken = accessToken;
    final failure = contentError;
    if (failure != null) {
      throw failure;
    }
    return content;
  }
}

class DelayedSessionStore implements SessionStore {
  DelayedSessionStore({this.initial});

  CitizenSession? initial;
  final Completer<CitizenSession?> readCompleter = Completer<CitizenSession?>();

  @override
  Future<CitizenSession?> read() => readCompleter.future;

  @override
  Future<void> write(CitizenSession session) async {
    initial = session;
  }

  @override
  Future<void> clear() async {
    initial = null;
  }
}

class FailingWriteSessionStore extends InMemorySessionStore {
  FailingWriteSessionStore({super.initial});

  @override
  Future<void> write(CitizenSession session) async {
    throw StateError("Secure storage unavailable in this test.");
  }
}

class FakeGlobeHost implements GlobeWebHost {
  FakeGlobeHost(this.onMessage, this.onNativeEvent);

  final void Function(String rawMessage) onMessage;
  final void Function(GlobeNativeEvent event) onNativeEvent;
  final List<String> sent = [];
  int loadCalls = 0;
  int disposeCalls = 0;

  @override
  Widget buildView() =>
      const ColoredBox(key: Key("fakeGlobeView"), color: Colors.black);

  @override
  Future<void> load() async {
    loadCalls += 1;
  }

  @override
  Future<void> postMessage(String serialized) async {
    sent.add(serialized);
  }

  @override
  Future<void> dispose() async {
    disposeCalls += 1;
  }
}

class FakeGlobeHostFactory {
  final List<FakeGlobeHost> hosts = [];

  FakeGlobeHost get last => hosts.last;

  Future<GlobeWebHost> call({
    required void Function(String rawMessage) onMessage,
    required void Function(GlobeNativeEvent event) onNativeEvent,
  }) async {
    final host = FakeGlobeHost(onMessage, onNativeEvent);
    hosts.add(host);
    return host;
  }
}

Future<void> pumpCitizenApp(
  WidgetTester tester, {
  required ReportGateway gateway,
  SessionStore? sessionStore,
  OfflineReportStore? offlineReportStore,
  ReportSyncService? syncService,
  EventRepository? eventRepository,
  IncidentReadRepository? incidentRepository,
  IncidentEvidenceRepository? evidenceRepository,
  LocationService? locationService,
  CameraService? cameraService,
  SessionManager? sessionManager,
  Size size = const Size(390, 844),
  DateTime Function()? clock,
  GlobeWebHostFactory globeHostFactory = defaultGlobeWebHostFactory,
}) async {
  await tester.binding.setSurfaceSize(size);
  addTearDown(() => tester.binding.setSurfaceSize(null));
  final events = eventRepository ?? FakeEventRepository();
  final incidents = incidentRepository ?? FakeIncidentReadRepository();
  await tester.pumpWidget(
    ResqnetCitizenApp(
      gateway: gateway,
      apiBaseUrl: "http://10.0.2.2:8000/api/v1",
      sessionStore: sessionStore,
      offlineReportStore: offlineReportStore,
      syncService: syncService,
      eventRepository: events,
      incidentRepository: incidents,
      evidenceRepository:
          evidenceRepository ?? FakeIncidentEvidenceRepository(),
      locationService: locationService ?? FakeLocationService(),
      cameraService: cameraService ?? FakeCameraService(),
      sessionManager: sessionManager,
      clock: clock ?? () => testNow,
      globeHostFactory: globeHostFactory,
    ),
  );
  await tester.pumpAndSettle();
}

Future<void> signInThroughForm(WidgetTester tester) async {
  await tester.enterText(
    find.byKey(const Key("emailField")),
    "citizen@example.test",
  );
  await tester.enterText(
    find.byKey(const Key("passwordField")),
    "correct-horse-battery",
  );
  await tester.tap(find.byKey(const Key("signInButton")));
  await tester.pumpAndSettle();
}

Future<void> openTab(WidgetTester tester, String navKey) async {
  await tester.tap(find.byKey(Key(navKey)));
  await tester.pumpAndSettle();
}

int selectedTab(WidgetTester tester) {
  final bar = tester.widget<NavigationBar>(find.byType(NavigationBar));
  return bar.selectedIndex;
}
