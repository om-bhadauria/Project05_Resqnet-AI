import "package:flutter/material.dart";
import "package:resqnet_citizen/app/app_shell.dart";
import "package:resqnet_citizen/app/auth_gate.dart";
import "package:resqnet_citizen/app/theme.dart";
import "package:resqnet_citizen/core/api_client.dart";
import "package:resqnet_citizen/core/network_guard.dart";
import "package:resqnet_citizen/globe/globe_web_host.dart";
import "package:resqnet_citizen/models/report.dart";
import "package:resqnet_citizen/services/camera_service.dart";
import "package:resqnet_citizen/services/alert_repository.dart";
import "package:resqnet_citizen/services/event_repository.dart";
import "package:resqnet_citizen/services/incident_evidence_repository.dart";
import "package:resqnet_citizen/services/incident_repository.dart";
import "package:resqnet_citizen/services/location_service.dart";
import "package:resqnet_citizen/services/offline_report_store.dart";
import "package:resqnet_citizen/services/report_sync_service.dart";
import "package:resqnet_citizen/services/session_manager.dart";
import "package:resqnet_citizen/services/session_store.dart";
import "package:resqnet_citizen/services/shelter_repository.dart";

class ResqnetCitizenApp extends StatefulWidget {
  const ResqnetCitizenApp({
    super.key,
    required this.gateway,
    this.apiBaseUrl,
    this.sessionStore,
    this.offlineReportStore,
    this.syncService,
    this.eventRepository,
    this.incidentRepository,
    this.evidenceRepository,
    this.alertRepository,
    this.shelterRepository,
    this.locationService,
    this.cameraService,
    this.sessionManager,
    this.clock,
    this.globeHostFactory = defaultGlobeWebHostFactory,
  });

  final ReportGateway gateway;
  final String? apiBaseUrl;
  final SessionStore? sessionStore;
  final OfflineReportStore? offlineReportStore;
  final ReportSyncService? syncService;
  final EventRepository? eventRepository;
  final IncidentReadRepository? incidentRepository;
  final IncidentEvidenceRepository? evidenceRepository;
  final AlertRepository? alertRepository;
  final ShelterReadRepository? shelterRepository;
  final LocationService? locationService;
  final CameraService? cameraService;
  final SessionManager? sessionManager;
  final DateTime Function()? clock;
  final GlobeWebHostFactory globeHostFactory;

  @override
  State<ResqnetCitizenApp> createState() => _ResqnetCitizenAppState();
}

class _ResqnetCitizenAppState extends State<ResqnetCitizenApp> {
  late final bool _isDemo;
  late final SessionManager _sessionManager;
  late final EventRepository _eventRepository;
  late final IncidentReadRepository _incidentRepository;
  late final IncidentEvidenceRepository _evidenceRepository;
  late final AlertRepository _alertRepository;
  late final ShelterReadRepository _shelterRepository;
  late final LocationService _locationService;
  late final CameraService _cameraService;
  late final ReportSyncService _syncService;
  late final bool _ownsSessionManager;
  late final bool _ownsSyncService;

  @override
  void initState() {
    super.initState();
    _isDemo = widget.gateway.mode == GatewayMode.simulated;
    if (_isDemo) {
      NetworkGuard.enterDemoMode();
    }
    _ownsSessionManager = widget.sessionManager == null;
    _sessionManager =
        widget.sessionManager ??
        SessionManager(
          gateway: widget.gateway,
          store:
              widget.sessionStore ??
              (_isDemo ? InMemorySessionStore() : SecureSessionStore()),
          clock: widget.clock,
        );

    ApiClient? client;
    final baseUrl = widget.apiBaseUrl?.trim() ?? "";
    if (!_isDemo && baseUrl.isNotEmpty) {
      client = ApiClient(apiBaseUrl: baseUrl);
    }
    _eventRepository =
        widget.eventRepository ??
        (client == null
            ? const UnavailableEventRepository()
            : HttpEventRepository(client));
    _incidentRepository =
        widget.incidentRepository ??
        (client == null
            ? const UnavailableIncidentReadRepository()
            : HttpIncidentReadRepository(client));
    _evidenceRepository =
        widget.evidenceRepository ??
        (client == null
            ? const UnavailableIncidentEvidenceRepository()
            : HttpIncidentEvidenceRepository(client));
    _alertRepository =
        widget.alertRepository ??
        (client == null
            ? (_isDemo ? SimulatedAlertRepository() : const UnavailableAlertRepository())
            : HttpAlertRepository(client, _sessionManager));
    _shelterRepository =
        widget.shelterRepository ??
        (client == null
            ? const UnavailableShelterRepository()
            : HttpShelterRepository(client));
    // Demo mode keeps its no-permission, no-network promises: the capture
    // controls are hidden and these services refuse if called anyway.
    _locationService =
        widget.locationService ??
        (_isDemo
            ? const UnavailableLocationService()
            : const GeolocatorLocationService());
    _cameraService =
        widget.cameraService ??
        (_isDemo
            ? const UnavailableCameraService()
            : ImagePickerCameraService());

    _ownsSyncService = widget.syncService == null;
    _syncService =
        widget.syncService ??
        ReportSyncService(
          store:
              widget.offlineReportStore ??
              (_isDemo
                  ? InMemoryOfflineReportStore()
                  : SecureOfflineReportStore()),
          gateway: widget.gateway,
          sessionManager: _sessionManager,
          evidenceRepository: _evidenceRepository,
        );
    _syncService.initialize();
  }

  @override
  void dispose() {
    if (_isDemo) {
      NetworkGuard.exitDemoMode();
    }
    if (_ownsSyncService) {
      _syncService.dispose();
    }
    if (_ownsSessionManager) {
      _sessionManager.dispose();
    }
    super.dispose();
  }

  Widget _buildShell() {
    return AppShell(
      gateway: widget.gateway,
      sessionManager: _sessionManager,
      eventRepository: _eventRepository,
      incidentRepository: _incidentRepository,
      evidenceRepository: _evidenceRepository,
      alertRepository: _alertRepository,
      shelterRepository: _shelterRepository,
      syncService: _syncService,
      locationService: _locationService,
      cameraService: _cameraService,
      isDemo: _isDemo,
      apiBaseUrl: widget.apiBaseUrl,
      globeHostFactory: widget.globeHostFactory,
    );
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: _isDemo ? "RESQNET Citizen Demo" : "RESQNET Citizen",
      debugShowCheckedModeBanner: false,
      theme: buildCitizenTheme(),
      // The shell is always the first screen. AuthGate only restores and
      // validates the saved session in the background; each protected
      // feature shows its own sign-in prompt when one is required.
      home: AuthGate(
        sessionManager: _sessionManager,
        child: _buildShell(),
      ),
    );
  }
}
