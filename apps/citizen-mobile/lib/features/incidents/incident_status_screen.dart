import "package:flutter/material.dart";
import "package:resqnet_citizen/app/theme.dart";
import "package:resqnet_citizen/core/api_client.dart";
import "package:resqnet_citizen/core/formatters.dart";
import "package:resqnet_citizen/models/public_incident.dart";
import "package:resqnet_citizen/services/incident_repository.dart";
import "package:resqnet_citizen/shared/badges.dart";
import "package:resqnet_citizen/shared/state_views.dart";

/// Shows only the public projection of a report reference.
///
/// The backend's public detail route deliberately omits reporter identity,
/// the private description, internal notes and exact coordinates. The screen
/// never claims to show a private case file.
class IncidentStatusScreen extends StatefulWidget {
  const IncidentStatusScreen({
    super.key,
    required this.repository,
    required this.incidentId,
    required this.isDemo,
  });

  final IncidentReadRepository repository;
  final String incidentId;
  final bool isDemo;

  @override
  State<IncidentStatusScreen> createState() => _IncidentStatusScreenState();
}

class _IncidentStatusScreenState extends State<IncidentStatusScreen> {
  PublicIncident? _incident;
  bool _loading = false;
  bool _notFound = false;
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
      _notFound = false;
    });
    try {
      final incident = await widget.repository.fetchPublicIncident(
        widget.incidentId,
      );
      if (!mounted) {
        return;
      }
      setState(() {
        _incident = incident;
      });
    } on ApiException catch (error) {
      if (!mounted) {
        return;
      }
      setState(() {
        _notFound = error.isNotFound;
        _error = error.message;
      });
    } on Exception {
      if (!mounted) {
        return;
      }
      setState(() {
        _error =
            "The public status could not be loaded. Check the connection and retry.";
      });
    } finally {
      if (mounted) {
        setState(() {
          _loading = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      key: const Key("incidentStatusScreen"),
      appBar: AppBar(
        title: const Text("Report status"),
        actions: [
          IconButton(
            key: const Key("incidentStatusRefresh"),
            tooltip: "Refresh status",
            onPressed: widget.isDemo || _loading ? null : _load,
            icon: const Icon(Icons.refresh),
          ),
        ],
      ),
      body: SafeArea(
        child: PageWidth(
          child: ListView(
            padding: const EdgeInsets.fromLTRB(20, 12, 20, 32),
            children: [
              const InlineNotice(
                message:
                    "Public status only. Reporter identity, the private description, internal notes and exact coordinates are not exposed by the public API.",
              ),
              const SizedBox(height: 16),
              if (widget.isDemo)
                const SectionCard(
                  key: Key("incidentStatusUnavailable"),
                  child: UnavailableState(
                    title: "Status unavailable in Demo mode",
                    message:
                        "The standalone Demo has no network access and cannot read public report status.",
                    icon: Icons.wifi_off_outlined,
                  ),
                )
              else if (_loading && _incident == null)
                const SectionCard(
                  child: LoadingState(label: "Loading public status…"),
                )
              else if (_notFound)
                SectionCard(
                  key: const Key("incidentStatusNotFound"),
                  child: MessageState(
                    icon: Icons.search_off_outlined,
                    title: "No public status for this reference",
                    message:
                        "The public feed has no visible record for ${widget.incidentId}. It may be withheld, reviewed, or not available to the public API.",
                    actionLabel: "Check again",
                    onAction: _load,
                    tone: AppColors.muted,
                  ),
                )
              else if (_error != null && _incident == null)
                SectionCard(
                  key: const Key("incidentStatusError"),
                  child: ErrorState(message: _error!, onRetry: _load),
                )
              else if (_incident != null)
                _StatusDetail(incident: _incident!),
            ],
          ),
        ),
      ),
    );
  }
}

class _StatusDetail extends StatelessWidget {
  const _StatusDetail({required this.incident});

  final PublicIncident incident;

  @override
  Widget build(BuildContext context) {
    return Column(
      key: const Key("incidentStatusDetail"),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        SectionCard(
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
              const SizedBox(height: 12),
              Text(
                incident.summary,
                style: const TextStyle(
                  color: AppColors.textPrimary,
                  fontSize: 16,
                  height: 1.45,
                  fontWeight: FontWeight.w600,
                ),
              ),
              const SizedBox(height: 12),
              Wrap(
                spacing: 6,
                runSpacing: 6,
                children: [riskBadge(incident.estimatedRisk)],
              ),
              const SizedBox(height: 8),
              const Text(
                "Estimated risk describes modelled conditions. It is not the same as verification status.",
                style: TextStyle(color: AppColors.muted, fontSize: 11.5),
              ),
            ],
          ),
        ),
        const SizedBox(height: 12),
        SectionCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const AppSectionHeader(title: "Public record"),
              const SizedBox(height: 10),
              InfoRow(label: "Reference", value: incident.id),
              InfoRow(label: "Category", value: incident.categoryLabel),
              InfoRow(
                label: "Public location",
                value: incident.locationSummary,
              ),
              InfoRow(
                label: "Observed at",
                value: formatTimestamp(incident.observedAt),
              ),
              InfoRow(
                label: "Reported at",
                value: formatTimestamp(incident.reportedAt),
              ),
              InfoRow(label: "Verification", value: incident.verificationLabel),
              InfoRow(
                label: "Observation",
                value: incident.observedStatusLabel,
              ),
              InfoRow(label: "Estimated risk", value: incident.riskLabel),
              InfoRow(
                label: "Record type",
                value: incident.isDemo
                    ? "Demo / simulation record"
                    : "Operational citizen report",
              ),
            ],
          ),
        ),
        const SizedBox(height: 12),
        const SectionCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              AppSectionHeader(title: "What this does not show"),
              SizedBox(height: 8),
              Text(
                "This is not a private case file and it is not a rescue assignment. The public API withholds the submitter's description, reporter identity, internal verification notes and exact coordinates. A missing or unverified status is not a safety signal.",
                style: TextStyle(
                  color: AppColors.textSecondary,
                  height: 1.5,
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }
}
