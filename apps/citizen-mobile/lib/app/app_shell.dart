import "package:flutter/material.dart";
import "package:resqnet_citizen/app/theme.dart";
import "package:resqnet_citizen/features/alerts/alerts_screen.dart";
import "package:resqnet_citizen/features/auth/login_screen.dart";
import "package:resqnet_citizen/features/events/event_detail_screen.dart";
import "package:resqnet_citizen/features/events/events_screen.dart";
import "package:resqnet_citizen/features/globe/globe_screen.dart";
import "package:resqnet_citizen/features/home/emergency_info_screen.dart";
import "package:resqnet_citizen/features/home/home_screen.dart";
import "package:resqnet_citizen/features/incidents/incident_status_screen.dart";
import "package:resqnet_citizen/features/incidents/my_report_detail_screen.dart";
import "package:resqnet_citizen/features/incidents/my_reports_screen.dart";
import "package:resqnet_citizen/features/incidents/nearby_incidents_screen.dart";
import "package:resqnet_citizen/features/profile/profile_screen.dart";
import "package:resqnet_citizen/features/reporting/incident_report_screen.dart";
import "package:resqnet_citizen/features/shelters/shelters_screen.dart";
import "package:resqnet_citizen/globe/globe_location.dart";
import "package:resqnet_citizen/globe/globe_web_host.dart";
import "package:resqnet_citizen/models/owned_incident.dart";
import "package:resqnet_citizen/models/report.dart";
import "package:resqnet_citizen/services/camera_service.dart";
import "package:resqnet_citizen/services/alert_repository.dart";
import "package:resqnet_citizen/services/event_repository.dart";
import "package:resqnet_citizen/services/incident_evidence_repository.dart";
import "package:resqnet_citizen/services/incident_repository.dart";
import "package:resqnet_citizen/services/location_service.dart";
import "package:resqnet_citizen/services/report_sync_service.dart";
import "package:resqnet_citizen/services/session_manager.dart";
import "package:resqnet_citizen/services/shelter_repository.dart";

class AppShell extends StatefulWidget {
  const AppShell({
    super.key,
    required this.gateway,
    required this.sessionManager,
    required this.eventRepository,
    required this.incidentRepository,
    required this.evidenceRepository,
    this.alertRepository = const UnavailableAlertRepository(),
    this.shelterRepository = const UnavailableShelterRepository(),
    this.syncService,
    required this.locationService,
    required this.cameraService,
    required this.isDemo,
    this.apiBaseUrl,
    this.globeHostFactory = defaultGlobeWebHostFactory,
  });

  final ReportGateway gateway;
  final SessionManager sessionManager;
  final EventRepository eventRepository;
  final IncidentReadRepository incidentRepository;
  final IncidentEvidenceRepository evidenceRepository;
  final AlertRepository alertRepository;
  final ShelterReadRepository shelterRepository;
  final ReportSyncService? syncService;
  final LocationService locationService;
  final CameraService cameraService;
  final bool isDemo;
  final String? apiBaseUrl;
  final GlobeWebHostFactory globeHostFactory;

  @override
  State<AppShell> createState() => _AppShellState();
}

class _AppShellState extends State<AppShell> {
  int _index = 0;
  bool _pushing = false;

  /// A globe-selected point waiting for the report form to consume it. The
  /// form never submits on its own; this only prefills the latitude/longitude
  /// fields when the citizen confirms the sheet.
  final ValueNotifier<GlobeLocation?> _pendingReportLocation =
      ValueNotifier<GlobeLocation?>(null);

  /// Tabs are built on first visit and then kept alive by [IndexedStack], so
  /// read screens do not duplicate requests at startup and keep their state.
  final List<bool> _visited = [true, false, false, false, false];

  @override
  void dispose() {
    _pendingReportLocation.dispose();
    super.dispose();
  }

  void _openTab(int index) {
    if (index == _index) {
      return;
    }
    setState(() {
      _index = index;
      _visited[index] = true;
    });
  }

  void _push(Widget screen) {
    // Ignore taps while a route is already being pushed. The guard clears
    // once the push transition completes, so a pushed screen (for example
    // public status from nearby reports) can still open its own child.
    if (_pushing) {
      return;
    }
    _pushing = true;
    final route = MaterialPageRoute<void>(builder: (_) => screen);
    Navigator.of(context).push(route);
    // The route installs its animation synchronously during push, so the
    // listener must be attached afterwards.
    final animation = route.animation;
    if (animation == null) {
      _pushing = false;
      return;
    }
    animation.addStatusListener((status) {
      if (status == AnimationStatus.completed ||
          status == AnimationStatus.dismissed) {
        _pushing = false;
      }
    });
  }

  void _openNearby() {
    _push(
      NearbyIncidentsScreen(
        repository: widget.incidentRepository,
        isDemo: widget.isDemo,
        onOpenIncident: _openStatus,
      ),
    );
  }

  void _openEmergencyInfo() {
    _push(const EmergencyInfoScreen());
  }

  void _openGlobe() {
    _push(
      GlobeScreen(
        eventRepository: widget.eventRepository,
        incidentRepository: widget.incidentRepository,
        isDemo: widget.isDemo,
        hostFactory: widget.globeHostFactory,
        onOpenEvent: _openEvent,
        onOpenIncident: _openStatus,
        onUseLocation: _useGlobeLocation,
      ),
    );
  }

  void _openEvent(String eventId) {
    final id = eventId.trim();
    if (id.isEmpty) {
      return;
    }
    _push(
      EventDetailScreen(
        repository: widget.eventRepository,
        eventId: id,
        isDemo: widget.isDemo,
      ),
    );
  }

  void _useGlobeLocation(GlobeLocation location) {
    _pendingReportLocation.value = location;
    _openTab(2);
  }

  void _openStatus(String incidentId) {
    if (incidentId.trim().isEmpty) {
      return;
    }
    _push(
      IncidentStatusScreen(
        repository: widget.incidentRepository,
        incidentId: incidentId.trim(),
        isDemo: widget.isDemo,
      ),
    );
  }

  void _openOwnedReport(OwnedIncident incident) {
    _push(
      MyReportDetailScreen(
        incident: incident,
        evidenceRepository: widget.evidenceRepository,
        sessionManager: widget.sessionManager,
        isDemo: widget.isDemo,
      ),
    );
  }

  void _openAlerts() {
    _push(
      AlertsScreen(
        alertRepository: widget.alertRepository,
        sessionManager: widget.sessionManager,
        isDemo: widget.isDemo,
      ),
    );
  }

  void _openShelters() {
    _push(
      SheltersScreen(
        repository: widget.shelterRepository,
        isDemo: widget.isDemo,
      ),
    );
  }

  /// Live protected features keep their tab selected and show the sign-in
  /// prompt in place. Signing in rebuilds the same tab into the real feature,
  /// so the citizen lands exactly where they were going.
  Widget _protectedTab({
    required Key promptKey,
    required String title,
    required String introduction,
    required Widget Function() builder,
  }) {
    if (widget.isDemo) {
      return builder();
    }
    final manager = widget.sessionManager;
    if (manager.isAuthenticated) {
      return builder();
    }
    if (manager.status == SessionStatus.restoring) {
      return const _SessionRestoringView();
    }
    return LoginScreen(
      key: promptKey,
      sessionManager: manager,
      title: title,
      introduction: introduction,
      publicAccessMessage:
          "Public overview, official events, public reports and the 3D globe stay available without an account.",
      onBrowsePublic: () => _openTab(0),
    );
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: widget.sessionManager,
      builder: (context, _) => _buildScaffold(context),
    );
  }

  Widget _buildScaffold(BuildContext context) {
    final tabs = IndexedStack(
      index: _index,
      children: [
        HomeScreen(
          sessionManager: widget.sessionManager,
          eventRepository: widget.eventRepository,
          incidentRepository: widget.incidentRepository,
          isDemo: widget.isDemo,
          onOpenTab: _openTab,
          onOpenNearby: _openNearby,
          onOpenEmergencyInfo: _openEmergencyInfo,
          onOpenShelters: _openShelters,
          onOpenAlerts: _openAlerts,
          onOpenGlobe: _openGlobe,
          onViewStatus: _openStatus,
        ),
        if (_visited[1])
          EventsScreen(
            repository: widget.eventRepository,
            isDemo: widget.isDemo,
            onOpenEvent: _openEvent,
          )
        else
          const SizedBox.shrink(),
        if (_visited[2])
          _protectedTab(
            promptKey: const Key("reportAuthPrompt"),
            title: "Sign in to report an incident",
            introduction:
                "Citizen reports are tied to your account so you can follow their status and attach private photo evidence.",
            builder: () => IncidentReportScreen(
              gateway: widget.gateway,
              sessionManager: widget.sessionManager,
              locationService: widget.locationService,
              cameraService: widget.cameraService,
              evidenceRepository: widget.evidenceRepository,
              syncService: widget.syncService,
              onViewStatus: _openStatus,
              apiBaseUrl: widget.apiBaseUrl,
              pendingLocation: _pendingReportLocation,
            ),
          )
        else
          const SizedBox.shrink(),
        if (_visited[3])
          _protectedTab(
            promptKey: const Key("myReportsAuthPrompt"),
            title: "Sign in to view My Reports",
            introduction:
                "Your report history and private evidence are available only to the signed-in account that submitted them.",
            builder: () => MyReportsScreen(
              repository: widget.incidentRepository,
              sessionManager: widget.sessionManager,
              isDemo: widget.isDemo,
              syncService: widget.syncService,
              onViewStatus: _openStatus,
              onStartReport: () => _openTab(2),
              onOpenReport: _openOwnedReport,
            ),
          )
        else
          const SizedBox.shrink(),
        if (_visited[4])
          ProfileScreen(
            sessionManager: widget.sessionManager,
            isDemo: widget.isDemo,
          )
        else
          const SizedBox.shrink(),
      ],
    );

    return PopScope<Object?>(
      canPop: _index == 0,
      onPopInvokedWithResult: (didPop, result) {
        if (!didPop && _index != 0) {
          _openTab(0);
        }
      },
      child: Scaffold(
        body: widget.isDemo
            ? Column(
                children: [
                  const _DemoModeBanner(),
                  Expanded(
                    child: MediaQuery.removePadding(
                      context: context,
                      removeTop: true,
                      child: tabs,
                    ),
                  ),
                ],
              )
            : tabs,
        bottomNavigationBar: NavigationBar(
          selectedIndex: _index,
          onDestinationSelected: _openTab,
          destinations: const [
            NavigationDestination(
              key: Key("navHome"),
              icon: Icon(Icons.home_outlined),
              selectedIcon: Icon(Icons.home),
              label: "Home",
            ),
            NavigationDestination(
              key: Key("navEvents"),
              icon: Icon(Icons.public_outlined),
              selectedIcon: Icon(Icons.public),
              label: "Events",
            ),
            NavigationDestination(
              key: Key("navReport"),
              icon: Icon(Icons.add_alert_outlined),
              selectedIcon: Icon(Icons.add_alert),
              label: "Report",
            ),
            NavigationDestination(
              key: Key("navMyReports"),
              icon: Icon(Icons.assignment_outlined),
              selectedIcon: Icon(Icons.assignment),
              label: "My Reports",
            ),
            NavigationDestination(
              key: Key("navProfile"),
              icon: Icon(Icons.person_outline),
              selectedIcon: Icon(Icons.person),
              label: "Profile",
            ),
          ],
        ),
      ),
    );
  }
}

class _SessionRestoringView extends StatelessWidget {
  const _SessionRestoringView();

  @override
  Widget build(BuildContext context) {
    return const SafeArea(
      key: Key("sessionRestoring"),
      child: Center(
        child: Padding(
          padding: EdgeInsets.all(28),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              SizedBox(
                width: 22,
                height: 22,
                child: CircularProgressIndicator(strokeWidth: 2.4),
              ),
              SizedBox(height: 14),
              Text(
                "Checking the saved session…",
                textAlign: TextAlign.center,
                style: TextStyle(color: AppColors.textSecondary),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Persistent, non-dismissible reminder that this binary is not contacting
/// the RESQNET API. It is shown above every tab so Demo mode cannot be
/// mistaken for the Live application.
class _DemoModeBanner extends StatelessWidget {
  const _DemoModeBanner();

  @override
  Widget build(BuildContext context) {
    return SafeArea(
      bottom: false,
      child: Container(
        key: const Key("appDemoBanner"),
        width: double.infinity,
        color: const Color(0xFF4A3410),
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 7),
        child: const Text(
          "DEMO MODE — NOT LIVE · NO BACKEND CONNECTION",
          textAlign: TextAlign.center,
          style: TextStyle(
            color: AppColors.demo,
            fontSize: 11,
            fontWeight: FontWeight.w800,
            letterSpacing: 0.4,
          ),
        ),
      ),
    );
  }
}
