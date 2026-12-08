import "package:flutter/material.dart";
import "package:resqnet_citizen/app/theme.dart";
import "package:resqnet_citizen/core/api_client.dart";
import "package:resqnet_citizen/models/disaster_event.dart";
import "package:resqnet_citizen/models/public_incident.dart";
import "package:resqnet_citizen/services/event_repository.dart";
import "package:resqnet_citizen/services/incident_repository.dart";
import "package:resqnet_citizen/services/session_manager.dart";
import "package:resqnet_citizen/shared/badges.dart";
import "package:resqnet_citizen/shared/state_views.dart";

class HomeScreen extends StatefulWidget {
  const HomeScreen({
    super.key,
    required this.sessionManager,
    required this.eventRepository,
    required this.incidentRepository,
    required this.isDemo,
    required this.onOpenTab,
    required this.onOpenNearby,
    required this.onOpenEmergencyInfo,
    this.onOpenShelters,
    this.onOpenAlerts,
    required this.onOpenGlobe,
    required this.onViewStatus,
  });

  final SessionManager sessionManager;
  final EventRepository eventRepository;
  final IncidentReadRepository incidentRepository;
  final bool isDemo;
  final ValueChanged<int> onOpenTab;
  final VoidCallback onOpenNearby;
  final VoidCallback onOpenEmergencyInfo;
  final VoidCallback? onOpenShelters;
  final VoidCallback? onOpenAlerts;
  final VoidCallback onOpenGlobe;
  final ValueChanged<String> onViewStatus;

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  static const _previewCount = 3;

  List<DisasterEvent> _events = const [];
  List<PublicIncident> _incidents = const [];
  int _eventsTotal = 0;
  bool _loadingEvents = false;
  bool _loadingIncidents = false;
  String? _eventsError;
  String? _incidentsError;

  @override
  void initState() {
    super.initState();
    if (!widget.isDemo) {
      _refresh();
    }
  }

  Future<void> _refresh() async {
    if (widget.isDemo) {
      return;
    }
    await Future.wait([_loadEvents(), _loadIncidents()]);
  }

  Future<void> _loadEvents() async {
    if (_loadingEvents) {
      return;
    }
    setState(() {
      _loadingEvents = true;
      _eventsError = null;
    });
    try {
      final page = await widget.eventRepository.fetchEvents(
        limit: _previewCount + 2,
      );
      if (!mounted) {
        return;
      }
      setState(() {
        _events = page.items;
        _eventsTotal = page.total;
      });
    } on ApiException catch (error) {
      _setEventsError(error.message);
    } on Exception {
      _setEventsError(
        "Official events could not be loaded. Check the connection and retry.",
      );
    } finally {
      if (mounted) {
        setState(() {
          _loadingEvents = false;
        });
      }
    }
  }

  Future<void> _loadIncidents() async {
    if (_loadingIncidents) {
      return;
    }
    setState(() {
      _loadingIncidents = true;
      _incidentsError = null;
    });
    try {
      final items = await widget.incidentRepository.fetchPublicIncidents();
      if (!mounted) {
        return;
      }
      setState(() {
        _incidents = items;
      });
    } on ApiException catch (error) {
      _setIncidentsError(error.message);
    } on Exception {
      _setIncidentsError(
        "Public reports could not be loaded. Check the connection and retry.",
      );
    } finally {
      if (mounted) {
        setState(() {
          _loadingIncidents = false;
        });
      }
    }
  }

  void _setEventsError(String message) {
    if (!mounted) {
      return;
    }
    setState(() {
      _eventsError = message;
    });
  }

  void _setIncidentsError(String message) {
    if (!mounted) {
      return;
    }
    setState(() {
      _incidentsError = message;
    });
  }

  void _notificationsUnavailable() {
    ScaffoldMessenger.of(context).showSnackBar(
      const SnackBar(
        content: Text(
          "Notifications are not available in this phase. They are a future capability.",
        ),
      ),
    );
  }

  String _summaryEventsValue() {
    if (widget.isDemo) {
      return "Unavailable";
    }
    if (_loadingEvents && _events.isEmpty) {
      return "…";
    }
    if (_eventsError != null && _events.isEmpty) {
      return "Unavailable";
    }
    return _eventsTotal.toString();
  }

  String _summaryIncidentsValue() {
    if (widget.isDemo) {
      return "Unavailable";
    }
    if (_loadingIncidents && _incidents.isEmpty) {
      return "…";
    }
    if (_incidentsError != null && _incidents.isEmpty) {
      return "Unavailable";
    }
    // The public feed is served as a bounded page, so do not claim a total.
    final suffix = _incidents.length >= 20 ? "+" : "";
    return "${_incidents.length}$suffix";
  }

  @override
  Widget build(BuildContext context) {
    return SafeArea(
      key: const Key("homeScreen"),
      child: PageWidth(
        child: RefreshIndicator(
          onRefresh: _refresh,
          child: ListView(
            key: const PageStorageKey("homeDashboard"),
            physics: const AlwaysScrollableScrollPhysics(),
            padding: const EdgeInsets.fromLTRB(18, 12, 18, 28),
            children: [
              _Header(
                sessionManager: widget.sessionManager,
                isDemo: widget.isDemo,
                onNotifications: _notificationsUnavailable,
                onProfile: () => widget.onOpenTab(4),
              ),
              const SizedBox(height: 14),
              _Greeting(
                sessionManager: widget.sessionManager,
                isDemo: widget.isDemo,
              ),
              const SizedBox(height: 10),
              if (widget.isDemo)
                const _DemoBanner()
              else
                const InlineNotice(
                  message:
                      "Prototype · reports start unverified and never trigger emergency dispatch.",
                ),
              if (!widget.isDemo) ...[
                const SizedBox(height: 12),
                _GlobeHero(onOpenGlobe: widget.onOpenGlobe),
                const SizedBox(height: 12),
                _SituationSummary(
                  eventsValue: _summaryEventsValue(),
                  incidentsValue: _summaryIncidentsValue(),
                ),
              ],
              const SizedBox(height: 20),
              AppSectionHeader(
                title: "Emergency status",
                subtitle:
                    "Official disaster events from registered providers. This is not an evacuation order.",
                actionLabel: widget.isDemo ? null : "Refresh",
                actionKey: const Key("homeEventsRefresh"),
                onAction: widget.isDemo ? null : _refresh,
              ),
              const SizedBox(height: 10),
              _buildEventsSection(),
              const SizedBox(height: 22),
              const AppSectionHeader(
                title: "Quick actions",
                subtitle: "Every action below opens an implemented screen.",
              ),
              const SizedBox(height: 10),
              _QuickActions(
                onReport: () => widget.onOpenTab(2),
                onNearby: widget.onOpenNearby,
                onEvents: () => widget.onOpenTab(1),
                onMyReports: () => widget.onOpenTab(3),
                onEmergencyInfo: widget.onOpenEmergencyInfo,
                onShelters: widget.onOpenShelters,
                onAlerts: widget.onOpenAlerts,
              ),
              const SizedBox(height: 22),
              AppSectionHeader(
                title: "Nearby public reports",
                subtitle:
                    "Privacy-reduced public records. No GPS or proximity filtering in this phase.",
                actionLabel: widget.isDemo ? null : "View all",
                onAction: widget.onOpenNearby,
              ),
              const SizedBox(height: 10),
              _buildIncidentsSection(),
              _LastReportCard(
                sessionManager: widget.sessionManager,
                onViewStatus: widget.onViewStatus,
              ),
              const SizedBox(height: 18),
              const Text(
                "Public reads only · an empty feed is not a safety signal · follow local authorities.",
                textAlign: TextAlign.center,
                style: TextStyle(
                  color: AppColors.muted,
                  fontSize: 11.5,
                  height: 1.45,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildEventsSection() {
    if (widget.isDemo) {
      return const SectionCard(
        key: Key("homeEventsUnavailable"),
        child: UnavailableState(
          title: "Official events unavailable in Demo mode",
          message:
              "The standalone Demo has no network access and never contacts the API.",
          icon: Icons.wifi_off_outlined,
        ),
      );
    }
    if (_loadingEvents && _events.isEmpty) {
      return const SectionCard(
        child: LoadingState(label: "Loading official events…"),
      );
    }
    if (_eventsError != null && _events.isEmpty) {
      return SectionCard(
        key: const Key("homeEventsError"),
        child: ErrorState(message: _eventsError!, onRetry: _loadEvents),
      );
    }
    if (_events.isEmpty) {
      return const SectionCard(
        key: Key("homeEventsEmpty"),
        child: MessageState(
          icon: Icons.public_off_outlined,
          title: "No official events reported",
          message:
              "The official feed is empty right now. This does not mean conditions are safe.",
          tone: AppColors.muted,
        ),
      );
    }

    final preview = _events.take(_previewCount).toList();
    return SectionCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (_eventsError != null) ...[
            InlineNotice(message: _eventsError!, tone: NoticeTone.danger),
            const SizedBox(height: 12),
          ],
          for (var index = 0; index < preview.length; index++) ...[
            if (index > 0) ...[
              const SizedBox(height: 10),
              const Divider(),
              const SizedBox(height: 10),
            ],
            _EventPreview(event: preview[index]),
          ],
          const SizedBox(height: 8),
          TextButton(
            key: const Key("homeViewAllEvents"),
            onPressed: () => widget.onOpenTab(1),
            child: const Text("View all official events"),
          ),
        ],
      ),
    );
  }

  Widget _buildIncidentsSection() {
    if (widget.isDemo) {
      return const SectionCard(
        key: Key("homeIncidentsUnavailable"),
        child: UnavailableState(
          title: "Public reports unavailable in Demo mode",
          message:
              "The standalone Demo has no network access and never contacts the API.",
          icon: Icons.wifi_off_outlined,
        ),
      );
    }
    if (_loadingIncidents && _incidents.isEmpty) {
      return const SectionCard(
        child: LoadingState(label: "Loading public reports…"),
      );
    }
    if (_incidentsError != null && _incidents.isEmpty) {
      return SectionCard(
        key: const Key("homeIncidentsError"),
        child: ErrorState(message: _incidentsError!, onRetry: _loadIncidents),
      );
    }
    if (_incidents.isEmpty) {
      return const SectionCard(
        key: Key("homeIncidentsEmpty"),
        child: MessageState(
          icon: Icons.inbox_outlined,
          title: "No public reports available",
          message:
              "There are no privacy-reduced public reports right now. This is not a safety signal.",
          tone: AppColors.muted,
        ),
      );
    }

    final preview = _incidents.take(_previewCount).toList();
    return SectionCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (_incidentsError != null) ...[
            InlineNotice(message: _incidentsError!, tone: NoticeTone.danger),
            const SizedBox(height: 12),
          ],
          for (var index = 0; index < preview.length; index++) ...[
            if (index > 0) ...[
              const SizedBox(height: 10),
              const Divider(),
              const SizedBox(height: 10),
            ],
            _IncidentPreview(incident: preview[index]),
          ],
          const SizedBox(height: 8),
          TextButton(
            key: const Key("homeViewAllIncidents"),
            onPressed: widget.onOpenNearby,
            child: const Text("View all public reports"),
          ),
        ],
      ),
    );
  }
}

class _Header extends StatelessWidget {
  const _Header({
    required this.sessionManager,
    required this.isDemo,
    required this.onNotifications,
    required this.onProfile,
  });

  final SessionManager sessionManager;
  final bool isDemo;
  final VoidCallback onNotifications;
  final VoidCallback onProfile;

  @override
  Widget build(BuildContext context) {
    return Row(
      children: [
        Container(
          width: 40,
          height: 40,
          decoration: BoxDecoration(
            color: const Color(0x1F68C4E2),
            borderRadius: BorderRadius.circular(12),
            border: Border.all(color: const Color(0x4068C4E2)),
          ),
          child: const Icon(
            Icons.crisis_alert,
            color: AppColors.accent,
            size: 22,
          ),
        ),
        const SizedBox(width: 10),
        const Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                "RESQNET AI",
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  fontSize: 16,
                  fontWeight: FontWeight.w900,
                  letterSpacing: 1.1,
                  color: AppColors.textPrimary,
                ),
              ),
              Text(
                "CITIZEN",
                style: TextStyle(
                  fontSize: 10,
                  fontWeight: FontWeight.w700,
                  letterSpacing: 1.6,
                  color: AppColors.muted,
                ),
              ),
            ],
          ),
        ),
        IconButton(
          key: const Key("homeNotificationsButton"),
          tooltip: "Notifications (not available in this phase)",
          onPressed: onNotifications,
          icon: const Icon(Icons.notifications_none, color: AppColors.textSecondary),
        ),
        const SizedBox(width: 2),
        _AccountChip(
          sessionManager: sessionManager,
          isDemo: isDemo,
          onTap: onProfile,
        ),
      ],
    );
  }
}

class _AccountChip extends StatelessWidget {
  const _AccountChip({
    required this.sessionManager,
    required this.isDemo,
    required this.onTap,
  });

  final SessionManager sessionManager;
  final bool isDemo;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: sessionManager,
      builder: (context, _) {
        final signedIn = !isDemo && sessionManager.isAuthenticated;
        final label = isDemo
            ? "DEMO"
            : signedIn
            ? "SIGNED IN"
            : "GUEST";
        final value = isDemo
            ? "No account"
            : signedIn
            ? sessionManager.email ?? "Citizen"
            : "Sign in";
        return InkWell(
          key: const Key("homeAccountButton"),
          borderRadius: BorderRadius.circular(12),
          onTap: onTap,
          child: Container(
            width: 104,
            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
            decoration: BoxDecoration(
              color: AppColors.surfaceInset,
              borderRadius: BorderRadius.circular(12),
              border: Border.all(
                color: signedIn ? const Color(0x405FB99C) : AppColors.border,
              ),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                Text(
                  label,
                  style: TextStyle(
                    fontSize: 9,
                    fontWeight: FontWeight.w800,
                    letterSpacing: 0.9,
                    color: isDemo
                        ? AppColors.demo
                        : signedIn
                        ? AppColors.success
                        : AppColors.accent,
                  ),
                ),
                const SizedBox(height: 1),
                Text(
                  value,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  textAlign: TextAlign.right,
                  style: const TextStyle(
                    fontSize: 11.5,
                    fontWeight: FontWeight.w700,
                    color: AppColors.textSecondary,
                  ),
                ),
              ],
            ),
          ),
        );
      },
    );
  }
}

class _Greeting extends StatelessWidget {
  const _Greeting({required this.sessionManager, required this.isDemo});

  final SessionManager sessionManager;
  final bool isDemo;

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: sessionManager,
      builder: (context, _) {
        final signedIn = !isDemo && sessionManager.isAuthenticated;
        return Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              signedIn ? "Hello, citizen" : "Welcome to RESQNET AI",
              style: const TextStyle(
                fontSize: 25,
                fontWeight: FontWeight.w900,
              ),
            ),
            const SizedBox(height: 4),
            Text(
              signedIn
                  ? "Official disaster activity and public reports, in one place."
                  : "Official events, public reports and an interactive 3D globe. Sign in only when you need to report.",
              style: const TextStyle(
                color: AppColors.textSecondary,
                fontSize: 13.5,
                height: 1.4,
              ),
            ),
          ],
        );
      },
    );
  }
}

class _GlobeHero extends StatelessWidget {
  const _GlobeHero({required this.onOpenGlobe});

  final VoidCallback onOpenGlobe;

  @override
  Widget build(BuildContext context) {
    return Container(
      key: const Key("homeGlobeHero"),
      width: double.infinity,
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        gradient: const LinearGradient(
          colors: [Color(0xFF0F263D), Color(0xFF091626)],
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
        ),
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: const Color(0x5568C4E2)),
        boxShadow: const [
          BoxShadow(
            color: Color(0x26000000),
            blurRadius: 14,
            offset: Offset(0, 3),
          ),
        ],
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Row(
            children: [
              Icon(Icons.travel_explore, color: AppColors.accent, size: 24),
              SizedBox(width: 8),
              Expanded(
                child: Text(
                  "Interactive 3D globe",
                  style: TextStyle(fontSize: 17, fontWeight: FontWeight.w900),
                ),
              ),
              StatusBadge(label: "PUBLIC MARKERS", tone: BadgeTone.accent),
            ],
          ),
          const SizedBox(height: 8),
          const Text(
            "Explore official disaster events and privacy-reduced public reports on a MapLibre globe.",
            style: TextStyle(
              color: AppColors.textSecondary,
              fontSize: 13,
              height: 1.4,
            ),
          ),
          const SizedBox(height: 5),
          const Text(
            "The map renders in a restricted viewer and receives public data only. No bearer token is shared with it.",
            style: TextStyle(
              color: AppColors.muted,
              fontSize: 11.5,
              height: 1.4,
            ),
          ),
          const SizedBox(height: 12),
          FilledButton.icon(
            key: const Key("quickGlobe"),
            onPressed: onOpenGlobe,
            icon: const Icon(Icons.public, size: 18),
            label: const Text("Open 3D globe"),
            style: FilledButton.styleFrom(
              backgroundColor: AppColors.accent,
              foregroundColor: AppColors.scaffold,
              textStyle: const TextStyle(
                fontWeight: FontWeight.w800,
                letterSpacing: 0.3,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _SituationSummary extends StatelessWidget {
  const _SituationSummary({
    required this.eventsValue,
    required this.incidentsValue,
  });

  final String eventsValue;
  final String incidentsValue;

  @override
  Widget build(BuildContext context) {
    return SectionCard(
      key: const Key("homeSummaryCard"),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const AppSectionHeader(
            title: "Public situation summary",
            subtitle: "Real-time telemetry and incident metrics",
          ),
          const SizedBox(height: 12),
          Row(
            children: [
              Expanded(
                child: _SummaryMetric(
                  key: const Key("homeSummaryEvents"),
                  value: eventsValue,
                  label: "Official events",
                ),
              ),
              Container(
                width: 1,
                height: 48,
                color: AppColors.border,
              ),
              Expanded(
                child: _SummaryMetric(
                  key: const Key("homeSummaryIncidents"),
                  value: incidentsValue,
                  label: "Public reports",
                ),
              ),
            ],
          ),
          const SizedBox(height: 12),
          const Text(
            "Counts are read from the public API. They are not a risk score, and an empty feed is not a safety signal.",
            style: TextStyle(
              color: AppColors.muted,
              fontSize: 11.5,
              height: 1.45,
            ),
          ),
        ],
      ),
    );
  }
}

class _SummaryMetric extends StatelessWidget {
  const _SummaryMetric({
    super.key,
    required this.value,
    required this.label,
  });

  final String value;
  final String label;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            value,
            style: const TextStyle(
              fontSize: 26,
              fontWeight: FontWeight.w900,
              color: AppColors.accent,
              letterSpacing: -0.5,
            ),
          ),
          const SizedBox(height: 3),
          Text(
            label.toUpperCase(),
            style: const TextStyle(
              color: AppColors.muted,
              fontSize: 10.5,
              fontWeight: FontWeight.w800,
              letterSpacing: 0.8,
            ),
          ),
        ],
      ),
    );
  }
}

class _DemoBanner extends StatelessWidget {
  const _DemoBanner();

  @override
  Widget build(BuildContext context) {
    return Container(
      key: const Key("homeDemoBanner"),
      width: double.infinity,
      padding: const EdgeInsets.all(13),
      decoration: BoxDecoration(
        color: const Color(0x1AFFB84D),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: const Color(0xFF7A5420)),
      ),
      child: const Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            "DEMO MODE · NO SIGN-IN REQUIRED",
            style: TextStyle(
              color: AppColors.demo,
              fontWeight: FontWeight.w800,
              fontSize: 12,
              letterSpacing: 0.4,
            ),
          ),
          SizedBox(height: 5),
          Text(
            "Local simulation mode: no backend connection. Simulated submissions are never sent and no emergency service is contacted.",
            style: TextStyle(
              color: AppColors.demo,
              fontSize: 12,
              height: 1.45,
            ),
          ),
        ],
      ),
    );
  }
}

class _QuickActions extends StatelessWidget {
  const _QuickActions({
    required this.onReport,
    required this.onNearby,
    required this.onEvents,
    required this.onMyReports,
    required this.onEmergencyInfo,
    this.onShelters,
    this.onAlerts,
  });

  final VoidCallback onReport;
  final VoidCallback onNearby;
  final VoidCallback onEvents;
  final VoidCallback onMyReports;
  final VoidCallback onEmergencyInfo;
  final VoidCallback? onShelters;
  final VoidCallback? onAlerts;

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, constraints) {
        const spacing = 10.0;
        final tileWidth = (constraints.maxWidth - spacing) / 2;
        return Wrap(
          spacing: spacing,
          runSpacing: spacing,
          children: [
            _ActionTile(
              width: tileWidth,
              key: const Key("quickReport"),
              icon: Icons.add_alert_outlined,
              label: "Report an incident",
              onTap: onReport,
            ),
            _ActionTile(
              width: tileWidth,
              key: const Key("quickNearby"),
              icon: Icons.near_me_outlined,
              label: "Nearby incidents",
              onTap: onNearby,
            ),
            _ActionTile(
              width: tileWidth,
              key: const Key("quickEvents"),
              icon: Icons.public,
              label: "Disaster events",
              onTap: onEvents,
            ),
            _ActionTile(
              width: tileWidth,
              key: const Key("quickMyReports"),
              icon: Icons.assignment_outlined,
              label: "My reports",
              onTap: onMyReports,
            ),
            _ActionTile(
              width: tileWidth,
              key: const Key("quickEmergencyInfo"),
              icon: Icons.health_and_safety_outlined,
              label: "Emergency info",
              onTap: onEmergencyInfo,
              tone: AppColors.warning,
            ),
            if (onShelters != null)
              _ActionTile(
                width: tileWidth,
                key: const Key("quickShelters"),
                icon: Icons.night_shelter_outlined,
                label: "Shelters & safe zones",
                onTap: onShelters!,
                tone: AppColors.accent,
              ),
            if (onAlerts != null)
              _ActionTile(
                width: tileWidth,
                key: const Key("quickGeoAlerts"),
                icon: Icons.crisis_alert_outlined,
                label: "Disaster alerts",
                onTap: onAlerts!,
                tone: AppColors.error,
              ),
          ],
        );
      },
    );
  }
}

class _ActionTile extends StatelessWidget {
  const _ActionTile({
    super.key,
    required this.width,
    required this.icon,
    required this.label,
    required this.onTap,
    this.tone = AppColors.accent,
  });

  final double width;
  final IconData icon;
  final String label;
  final VoidCallback onTap;
  final Color tone;

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      width: width,
      height: 106,
      child: SectionCard(
        onTap: onTap,
        padding: const EdgeInsets.all(13),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Container(
              width: 32,
              height: 32,
              decoration: BoxDecoration(
                color: tone.withValues(alpha: 0.12),
                borderRadius: BorderRadius.circular(8),
                border: Border.all(color: tone.withValues(alpha: 0.25)),
              ),
              child: Icon(icon, color: tone, size: 18),
            ),
            const Spacer(),
            Text(
              label,
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(
                fontSize: 13,
                fontWeight: FontWeight.w800,
                height: 1.25,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _EventPreview extends StatelessWidget {
  const _EventPreview({required this.event});

  final DisasterEvent event;

  @override
  Widget build(BuildContext context) {
    final source = event.sourceName;
    return Column(
      key: Key("homeEvent-${event.id}"),
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Wrap(
          spacing: 6,
          runSpacing: 6,
          children: [
            StatusBadge(label: event.hazardLabel, tone: BadgeTone.accent),
            verificationBadge(event.verificationStatus),
            freshnessBadge(event.freshness),
          ],
        ),
        const SizedBox(height: 8),
        Text(
          event.title,
          maxLines: 2,
          overflow: TextOverflow.ellipsis,
          style: const TextStyle(
            fontSize: 14.5,
            fontWeight: FontWeight.w700,
            height: 1.35,
          ),
        ),
        const SizedBox(height: 6),
        Text(
          event.severityLabel,
          style: const TextStyle(
            color: AppColors.textSecondary,
            fontSize: 12,
          ),
        ),
        const SizedBox(height: 4),
        Text(
          source == null
              ? event.timeLabel
              : "${event.timeLabel} · Source: $source",
          maxLines: 2,
          overflow: TextOverflow.ellipsis,
          style: const TextStyle(
            color: AppColors.muted,
            fontSize: 11.5,
            height: 1.4,
          ),
        ),
      ],
    );
  }
}

class _IncidentPreview extends StatelessWidget {
  const _IncidentPreview({required this.incident});

  final PublicIncident incident;

  @override
  Widget build(BuildContext context) {
    return Column(
      key: Key("homeIncident-${incident.id}"),
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Wrap(
          spacing: 6,
          runSpacing: 6,
          children: [
            StatusBadge(
              label: incident.categoryLabel,
              tone: BadgeTone.accent,
            ),
            if (incident.isDemo) const DemoBadge(),
            verificationBadge(incident.verificationStatus),
          ],
        ),
        const SizedBox(height: 8),
        Text(
          incident.summary,
          maxLines: 2,
          overflow: TextOverflow.ellipsis,
          style: const TextStyle(
            color: AppColors.textPrimary,
            fontSize: 13.5,
            height: 1.4,
          ),
        ),
        const SizedBox(height: 6),
        Text(
          incident.locationSummary,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: const TextStyle(
            color: AppColors.muted,
            fontSize: 11.5,
          ),
        ),
        const SizedBox(height: 8),
        Wrap(
          spacing: 6,
          runSpacing: 6,
          children: [riskBadge(incident.estimatedRisk)],
        ),
      ],
    );
  }
}

class _LastReportCard extends StatelessWidget {
  const _LastReportCard({
    required this.sessionManager,
    required this.onViewStatus,
  });

  final SessionManager sessionManager;
  final ValueChanged<String> onViewStatus;

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: sessionManager,
      builder: (context, _) {
        final reference = sessionManager.lastSubmissionReference;
        if (reference == null) {
          return const SizedBox.shrink();
        }
        return Padding(
          padding: const EdgeInsets.only(top: 12),
          child: SectionCard(
            key: const Key("homeLastReport"),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const AppSectionHeader(title: "Last report in this session"),
                const SizedBox(height: 8),
                InfoRow(label: "Reference", value: reference),
                Align(
                  alignment: Alignment.centerLeft,
                  child: TextButton(
                    key: const Key("homeLastReportStatus"),
                    onPressed: () => onViewStatus(reference),
                    child: const Text("View public status"),
                  ),
                ),
              ],
            ),
          ),
        );
      },
    );
  }
}
