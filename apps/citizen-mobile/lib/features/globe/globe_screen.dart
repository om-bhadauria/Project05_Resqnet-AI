import "dart:async";

import "package:flutter/material.dart";
import "package:resqnet_citizen/app/theme.dart";
import "package:resqnet_citizen/globe/globe_bridge.dart";
import "package:resqnet_citizen/globe/globe_location.dart";
import "package:resqnet_citizen/globe/globe_session.dart";
import "package:resqnet_citizen/globe/globe_web_host.dart";
import "package:resqnet_citizen/services/event_repository.dart";
import "package:resqnet_citizen/services/incident_repository.dart";
import "package:resqnet_citizen/shared/state_views.dart";

/// Native shell around the renderer-only globe WebView.
///
/// Flutter keeps every credential and every API call. The WebView receives a
/// validated public snapshot only and can ask to open native event or incident
/// detail screens, or offer a WGS84 point to the report form.
class GlobeScreen extends StatefulWidget {
  const GlobeScreen({
    super.key,
    required this.eventRepository,
    required this.incidentRepository,
    required this.isDemo,
    required this.onOpenEvent,
    required this.onOpenIncident,
    required this.onUseLocation,
    this.hostFactory = defaultGlobeWebHostFactory,
  });

  final EventRepository eventRepository;
  final IncidentReadRepository incidentRepository;
  final bool isDemo;
  final ValueChanged<String> onOpenEvent;
  final ValueChanged<String> onOpenIncident;
  final ValueChanged<GlobeLocation> onUseLocation;
  final GlobeWebHostFactory hostFactory;

  @override
  State<GlobeScreen> createState() => _GlobeScreenState();
}

class _GlobeScreenState extends State<GlobeScreen> {
  static const Duration _readyTimeout = Duration(seconds: 25);

  GlobeWebHost? _host;
  GlobeSession? _session;
  Timer? _readyTimer;
  String? _startupFailure;
  bool _starting = false;
  bool _locationSheetOpen = false;
  int _generation = 0;

  @override
  void initState() {
    super.initState();
    if (!widget.isDemo) {
      unawaited(_start());
    }
  }

  @override
  void dispose() {
    _generation += 1;
    _readyTimer?.cancel();
    final session = _session;
    final host = _host;
    _session = null;
    _host = null;
    session?.removeListener(_onSessionChanged);
    session?.dispose();
    if (host != null) {
      unawaited(host.dispose());
    }
    super.dispose();
  }

  Future<void> _start() async {
    final generation = ++_generation;
    setState(() {
      _starting = true;
      _startupFailure = null;
    });

    late final GlobeBridge bridge;
    late final GlobeSession session;
    try {
      final host = await widget.hostFactory(
        onMessage: (raw) {
          if (!mounted || generation != _generation) {
            return;
          }
          bridge.handleIncoming(raw);
        },
        onNativeEvent: (event) {
          if (!mounted || generation != _generation) {
            return;
          }
          _handleNativeEvent(event);
        },
      );
      if (!mounted || generation != _generation) {
        await host.dispose();
        return;
      }

      bridge = GlobeBridge(
        send: (raw) {
          unawaited(host.postMessage(raw));
        },
        onMessage: (message) => session.handleMessage(message),
        onRejected: (error) => session.handleRejected(error),
      );
      session = GlobeSession(
        eventRepository: widget.eventRepository,
        incidentRepository: widget.incidentRepository,
        bridge: bridge,
        onOpenEvent: widget.onOpenEvent,
        onOpenIncident: widget.onOpenIncident,
        onSelectLocation: _offerLocation,
      );
      session.addListener(_onSessionChanged);

      setState(() {
        _host = host;
        _session = session;
        _starting = false;
      });

      await host.load();
      if (!mounted || generation != _generation) {
        return;
      }
      _readyTimer = Timer(_readyTimeout, _handleReadyTimeout);
    } on GlobeWebHostException catch (error) {
      _failStartup(error.message, generation);
    } on Object {
      _failStartup(
        "The 3D globe could not be started on this device.",
        generation,
      );
    }
  }

  void _failStartup(String message, int generation) {
    if (!mounted || generation != _generation) {
      return;
    }
    setState(() {
      _starting = false;
      _startupFailure = message;
    });
  }

  void _handleReadyTimeout() {
    if (!mounted) {
      return;
    }
    final session = _session;
    if (session == null) {
      setState(() {
        _startupFailure =
            "The 3D globe did not finish loading. WebView or WebGL may be unavailable on this device.";
      });
      return;
    }
    session.fail(
      "The 3D globe did not finish loading. WebView or WebGL may be unavailable on this device.",
    );
  }

  void _handleNativeEvent(GlobeNativeEvent event) {
    switch (event.type) {
      case GlobeNativeEventType.loadError:
        _failRender(
          "The globe page could not be loaded (WebView error ${event.code ?? "unknown"}).",
        );
      case GlobeNativeEventType.httpError:
        _failRender(
          "The packaged globe assets could not be served (HTTP ${event.code ?? "error"}).",
        );
      case GlobeNativeEventType.rendererGone:
        _failRender("The globe renderer stopped unexpectedly.");
      case GlobeNativeEventType.popupBlocked:
      case GlobeNativeEventType.permissionDenied:
        // Blocked by design; nothing to surface.
        break;
    }
  }

  void _failRender(String message) {
    final session = _session;
    if (session != null) {
      session.fail(message);
      return;
    }
    setState(() {
      _startupFailure = message;
    });
  }

  void _onSessionChanged() {
    if (!mounted) {
      return;
    }
    final session = _session;
    if (session == null || session.isReady || session.failureMessage != null) {
      _readyTimer?.cancel();
    }
    setState(() {});
  }

  Future<void> _retry() async {
    if (_starting) {
      return;
    }
    _readyTimer?.cancel();
    final oldSession = _session;
    final oldHost = _host;
    oldSession?.removeListener(_onSessionChanged);
    oldSession?.dispose();
    setState(() {
      _session = null;
      _host = null;
      _startupFailure = null;
      _starting = true;
    });
    if (oldHost != null) {
      await oldHost.dispose();
    }
    if (!mounted) {
      return;
    }
    await _start();
  }

  void _offerLocation(GlobeLocation location) {
    if (!mounted || _locationSheetOpen) {
      return;
    }
    _locationSheetOpen = true;
    showModalBottomSheet<bool>(
      context: context,
      isScrollControlled: true,
      backgroundColor: AppColors.surface,
      builder: (sheetContext) {
        return SafeArea(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(20, 20, 20, 24),
            child: Column(
              key: const Key("globeLocationSheet"),
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                const Text(
                  "Use this location?",
                  style: TextStyle(fontSize: 20, fontWeight: FontWeight.w800),
                ),
                const SizedBox(height: 8),
                Text(
                  "WGS84 coordinates selected on the globe: ${location.coordinateLabel}",
                  style: const TextStyle(
                    color: AppColors.textSecondary,
                    height: 1.45,
                  ),
                ),
                const SizedBox(height: 8),
                const Text(
                  "This only prefills the citizen report form. Nothing is submitted and no emergency service is contacted.",
                  style: TextStyle(
                    color: AppColors.muted,
                    fontSize: 12.5,
                    height: 1.45,
                  ),
                ),
                const SizedBox(height: 18),
                FilledButton(
                  key: const Key("globeUseLocationButton"),
                  onPressed: () => Navigator.of(sheetContext).pop(true),
                  child: const Text("Use this location"),
                ),
                const SizedBox(height: 8),
                TextButton(
                  key: const Key("globeCancelLocationButton"),
                  onPressed: () => Navigator.of(sheetContext).pop(false),
                  child: const Text("Cancel"),
                ),
              ],
            ),
          ),
        );
      },
    ).then((use) {
      _locationSheetOpen = false;
      if (use == true && mounted) {
        Navigator.of(context).pop();
        widget.onUseLocation(location);
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      key: const Key("globeScreen"),
      appBar: AppBar(
        title: const Text("3D disaster globe"),
        actions: [
          if (!widget.isDemo && _session != null)
            IconButton(
              key: const Key("globeRefreshData"),
              tooltip: "Refresh public map data",
              onPressed: _session!.isLoadingData
                  ? null
                  : () => _session!.requestSnapshot(),
              icon: const Icon(Icons.refresh),
            ),
        ],
      ),
      body: widget.isDemo ? const _GlobeDemoBody() : _buildLiveBody(),
    );
  }

  Widget _buildLiveBody() {
    final session = _session;
    final failure = _startupFailure ?? session?.failureMessage;

    return Stack(
      fit: StackFit.expand,
      children: [
        if (_host != null) _host!.buildView(),
        if (_starting || (_host == null && failure == null))
          const ColoredBox(
            color: AppColors.scaffold,
            child: Center(
              child: LoadingState(label: "Loading the 3D globe…"),
            ),
          ),
        if (!_starting && failure != null)
          _GlobeFailure(message: failure, onRetry: _retry),
        if (session != null && failure == null && session.isReady)
          Positioned(
            top: 12,
            left: 12,
            right: 12,
            child: _GlobeStatusStrip(session: session),
          ),
        if (session != null && failure == null && session.dataNotice != null)
          Positioned(
            left: 12,
            right: 12,
            bottom: 12,
            child: _GlobeDataNotice(
              message: session.dataNotice!,
              onRetry: session.requestSnapshot,
            ),
          ),
      ],
    );
  }
}

class _GlobeStatusStrip extends StatelessWidget {
  const _GlobeStatusStrip({required this.session});

  final GlobeSession session;

  @override
  Widget build(BuildContext context) {
    final dataLabel = session.isLoadingData
        ? "Loading public map data…"
        : "${session.snapshotEventCount} official events · "
              "${session.snapshotIncidentCount} public reports";
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
      decoration: BoxDecoration(
        color: const Color(0xE6101C2B),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: AppColors.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const Icon(
                Icons.public,
                color: AppColors.success,
                size: 16,
              ),
              const SizedBox(width: 7),
              const Text(
                "3D GLOBE READY",
                key: Key("globeReadyBadge"),
                style: TextStyle(
                  color: AppColors.success,
                  fontSize: 11,
                  fontWeight: FontWeight.w800,
                  letterSpacing: 0.6,
                ),
              ),
              const Spacer(),
              if (session.isLoadingData)
                const SizedBox(
                  width: 13,
                  height: 13,
                  child: CircularProgressIndicator(strokeWidth: 2),
                ),
            ],
          ),
          const SizedBox(height: 6),
          Text(
            dataLabel,
            key: const Key("globeDataStatus"),
            style: const TextStyle(
              color: AppColors.textSecondary,
              fontSize: 12,
              height: 1.35,
            ),
          ),
          const SizedBox(height: 4),
          const Text(
            "Long-press the globe to pick a report location. Official events and public reports stay separate.",
            style: TextStyle(
              color: AppColors.muted,
              fontSize: 11,
              height: 1.4,
            ),
          ),
        ],
      ),
    );
  }
}

class _GlobeDataNotice extends StatelessWidget {
  const _GlobeDataNotice({required this.message, required this.onRetry});

  final String message;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    return Container(
      key: const Key("globeDataNotice"),
      padding: const EdgeInsets.fromLTRB(12, 8, 8, 8),
      decoration: BoxDecoration(
        color: const Color(0xF21A2637),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: const Color(0xFF6A4A1C)),
      ),
      child: Row(
        children: [
          const Icon(
            Icons.warning_amber_outlined,
            color: AppColors.warning,
            size: 18,
          ),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              message,
              style: const TextStyle(
                color: AppColors.warning,
                fontSize: 12,
                height: 1.4,
              ),
            ),
          ),
          TextButton(
            key: const Key("globeDataRetry"),
            onPressed: onRetry,
            child: const Text("Retry data"),
          ),
        ],
      ),
    );
  }
}

class _GlobeFailure extends StatelessWidget {
  const _GlobeFailure({required this.message, required this.onRetry});

  final String message;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    return ColoredBox(
      color: AppColors.scaffold,
      child: Center(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(20),
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 440),
            child: SectionCard(
              key: const Key("globeFailure"),
              child: Column(
                children: [
                  const Icon(
                    Icons.public_off_outlined,
                    color: AppColors.error,
                    size: 36,
                  ),
                  const SizedBox(height: 10),
                  const Text(
                    "The 3D globe is unavailable",
                    textAlign: TextAlign.center,
                    style: TextStyle(
                      fontSize: 17,
                      fontWeight: FontWeight.w800,
                    ),
                  ),
                  const SizedBox(height: 6),
                  Text(
                    message,
                    textAlign: TextAlign.center,
                    style: const TextStyle(
                      color: AppColors.textSecondary,
                      height: 1.45,
                    ),
                  ),
                  const SizedBox(height: 8),
                  const Text(
                    "Official events and public reports are still available in the Events and Home tabs. An unavailable map is not a safety signal.",
                    textAlign: TextAlign.center,
                    style: TextStyle(
                      color: AppColors.muted,
                      fontSize: 12,
                      height: 1.45,
                    ),
                  ),
                  const SizedBox(height: 14),
                  OutlinedButton(
                    key: const Key("globeRetryButton"),
                    onPressed: onRetry,
                    child: const Text("Retry globe"),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _GlobeDemoBody extends StatelessWidget {
  const _GlobeDemoBody();

  @override
  Widget build(BuildContext context) {
    return SafeArea(
      child: PageWidth(
        child: ListView(
          padding: const EdgeInsets.fromLTRB(20, 16, 20, 32),
          children: const [
            InlineNotice(
              tone: NoticeTone.demo,
              message:
                  "DEMO MODE — NOT LIVE · NO BACKEND CONNECTION",
            ),
            SizedBox(height: 14),
            SectionCard(
              key: Key("globeDemoUnavailable"),
              child: UnavailableState(
                title: "3D globe unavailable in Demo mode",
                message:
                    "The globe loads live basemap imagery and public API data, so the standalone Demo cannot open it without breaking its no-network guarantee.",
                icon: Icons.wifi_off_outlined,
              ),
            ),
            SizedBox(height: 14),
            Text(
              "The 3D globe is a Live-only feature in this stage. Demo mode keeps its simulated reporting and never contacts the API.",
              style: TextStyle(
                color: AppColors.muted,
                fontSize: 12.5,
                height: 1.45,
              ),
            ),
          ],
        ),
      ),
    );
  }
}
