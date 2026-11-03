import "package:flutter/material.dart";
import "package:resqnet_citizen/app/theme.dart";
import "package:resqnet_citizen/core/api_client.dart";
import "package:resqnet_citizen/core/formatters.dart";
import "package:resqnet_citizen/models/public_incident.dart";
import "package:resqnet_citizen/services/incident_repository.dart";
import "package:resqnet_citizen/shared/badges.dart";
import "package:resqnet_citizen/shared/state_views.dart";

class NearbyIncidentsScreen extends StatefulWidget {
  const NearbyIncidentsScreen({
    super.key,
    required this.repository,
    required this.isDemo,
    this.onOpenIncident,
  });

  final IncidentReadRepository repository;
  final bool isDemo;
  final ValueChanged<String>? onOpenIncident;

  @override
  State<NearbyIncidentsScreen> createState() => _NearbyIncidentsScreenState();
}

class _NearbyIncidentsScreenState extends State<NearbyIncidentsScreen> {
  static const _displayLimit = 30;

  List<PublicIncident> _items = const [];
  bool _loading = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    if (!widget.isDemo) {
      _load();
    }
  }

  Future<void> _load() async {
    if (widget.isDemo || _loading) {
      return;
    }
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final items = await widget.repository.fetchPublicIncidents();
      if (!mounted) {
        return;
      }
      setState(() {
        _items = items;
      });
    } on ApiException catch (error) {
      _setError(error.message);
    } on Exception {
      _setError(
        "The public incident feed could not be loaded. Check the connection and retry.",
      );
    } finally {
      if (mounted) {
        setState(() {
          _loading = false;
        });
      }
    }
  }

  void _setError(String message) {
    if (!mounted) {
      return;
    }
    setState(() {
      _error = message;
    });
  }

  @override
  Widget build(BuildContext context) {
    final visible = _items.take(_displayLimit).toList();
    return Scaffold(
      appBar: AppBar(
        title: const Text("Nearby incidents"),
        actions: [
          IconButton(
            key: const Key("incidentsRefreshButton"),
            tooltip: "Refresh public reports",
            onPressed: widget.isDemo || _loading ? null : _load,
            icon: const Icon(Icons.refresh),
          ),
        ],
      ),
      body: SafeArea(
        key: const Key("nearbyIncidentsScreen"),
        child: PageWidth(
          child: RefreshIndicator(
            onRefresh: _load,
            child: ListView(
              physics: const AlwaysScrollableScrollPhysics(),
              padding: const EdgeInsets.fromLTRB(20, 12, 20, 32),
              children: [
                const Text(
                  "Public, privacy-reduced reports. Proximity filtering is not enabled in this phase.",
                  style: TextStyle(
                    color: AppColors.muted,
                    fontSize: 12.5,
                    height: 1.4,
                  ),
                ),
                const SizedBox(height: 12),
                const InlineNotice(
                  message:
                      "Approximate locations only. Descriptions, reporter identity and exact coordinates are withheld by the public API.",
                ),
                const SizedBox(height: 16),
                if (widget.isDemo)
                  const SectionCard(
                    key: Key("incidentsUnavailable"),
                    child: UnavailableState(
                      title: "Public reports unavailable in Demo mode",
                      message:
                          "The standalone Demo has no network access and never contacts the API.",
                      icon: Icons.wifi_off_outlined,
                    ),
                  )
                else if (_loading && _items.isEmpty)
                  const SectionCard(
                    child: LoadingState(label: "Loading public reports…"),
                  )
                else if (_error != null && _items.isEmpty)
                  SectionCard(
                    key: const Key("incidentsError"),
                    child: ErrorState(message: _error!, onRetry: _load),
                  )
                else if (_items.isEmpty)
                  const SectionCard(
                    key: Key("incidentsEmpty"),
                    child: MessageState(
                      icon: Icons.inbox_outlined,
                      title: "No public reports available",
                      message:
                          "No public reports are available right now. This is not a safety signal.",
                      tone: AppColors.muted,
                    ),
                  )
                else ...[
                  for (final incident in visible) ...[
                    _IncidentCard(
                      incident: incident,
                      onTap: widget.onOpenIncident == null
                          ? null
                          : () => widget.onOpenIncident!(incident.id),
                    ),
                    const SizedBox(height: 12),
                  ],
                  Text(
                    _items.length > visible.length
                        ? "Showing ${visible.length} of ${_items.length} public reports."
                        : "Showing ${visible.length} public ${visible.length == 1 ? "report" : "reports"}.",
                    textAlign: TextAlign.center,
                    style: const TextStyle(
                      color: AppColors.muted,
                      fontSize: 12,
                    ),
                  ),
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _IncidentCard extends StatelessWidget {
  const _IncidentCard({required this.incident, this.onTap});

  final PublicIncident incident;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    return SectionCard(
      key: Key("incidentCard-${incident.id}"),
      onTap: onTap,
      child: Column(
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
              observedBadge(incident.observedStatus),
            ],
          ),
          const SizedBox(height: 10),
          Text(
            incident.summary,
            style: const TextStyle(
              color: AppColors.textPrimary,
              height: 1.45,
            ),
          ),
          const SizedBox(height: 10),
          Row(
            children: [
              const Icon(
                Icons.place_outlined,
                size: 15,
                color: AppColors.muted,
              ),
              const SizedBox(width: 7),
              Expanded(
                child: Text(
                  incident.locationSummary,
                  style: const TextStyle(
                    color: AppColors.textSecondary,
                    fontSize: 12.5,
                    height: 1.35,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 8),
          Wrap(
            spacing: 6,
            runSpacing: 6,
            children: [
              riskBadge(incident.estimatedRisk),
              StatusBadge(
                label: formatTimestamp(incident.observedAt),
                tone: BadgeTone.neutral,
              ),
            ],
          ),
          const SizedBox(height: 8),
          const Text(
            "Estimated risk is separate from verification status.",
            style: TextStyle(color: AppColors.muted, fontSize: 11.5),
          ),
        ],
      ),
    );
  }
}
