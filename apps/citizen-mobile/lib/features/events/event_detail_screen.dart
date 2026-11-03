import "package:flutter/material.dart";
import "package:resqnet_citizen/app/theme.dart";
import "package:resqnet_citizen/core/api_client.dart";
import "package:resqnet_citizen/core/formatters.dart";
import "package:resqnet_citizen/models/disaster_event.dart";
import "package:resqnet_citizen/services/event_repository.dart";
import "package:resqnet_citizen/shared/badges.dart";
import "package:resqnet_citizen/shared/state_views.dart";

/// Native detail for one official provider event, opened from the globe or the
/// Events list. Only public provider fields are shown; official events stay
/// visually and structurally separate from citizen incidents.
class EventDetailScreen extends StatefulWidget {
  const EventDetailScreen({
    super.key,
    required this.repository,
    required this.eventId,
    required this.isDemo,
  });

  final EventRepository repository;
  final String eventId;
  final bool isDemo;

  @override
  State<EventDetailScreen> createState() => _EventDetailScreenState();
}

class _EventDetailScreenState extends State<EventDetailScreen> {
  DisasterEvent? _event;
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
      final event = await widget.repository.fetchEvent(widget.eventId);
      if (!mounted) {
        return;
      }
      setState(() {
        _event = event;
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
            "The official event could not be loaded. Check the connection and retry.";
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
      key: const Key("eventDetailScreen"),
      appBar: AppBar(
        title: const Text("Official event"),
        actions: [
          IconButton(
            key: const Key("eventDetailRefresh"),
            tooltip: "Refresh event",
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
                    "Official event from a registered provider. Verification describes RESQNET review, not an evacuation order or real-time confirmation.",
              ),
              const SizedBox(height: 16),
              if (widget.isDemo)
                const SectionCard(
                  key: Key("eventDetailUnavailable"),
                  child: UnavailableState(
                    title: "Events unavailable in Demo mode",
                    message:
                        "The standalone Demo has no network access and cannot read official events.",
                    icon: Icons.wifi_off_outlined,
                  ),
                )
              else if (_loading && _event == null)
                const SectionCard(
                  key: Key("eventDetailLoading"),
                  child: LoadingState(label: "Loading official event…"),
                )
              else if (_notFound)
                SectionCard(
                  key: const Key("eventDetailNotFound"),
                  child: MessageState(
                    icon: Icons.search_off_outlined,
                    title: "Event not available",
                    message:
                        "The official feed has no visible event for ${widget.eventId}. It may have been withdrawn or is not public.",
                    actionLabel: "Check again",
                    onAction: _load,
                    tone: AppColors.muted,
                  ),
                )
              else if (_error != null && _event == null)
                SectionCard(
                  key: const Key("eventDetailError"),
                  child: ErrorState(message: _error!, onRetry: _load),
                )
              else if (_event != null)
                _EventDetail(event: _event!),
            ],
          ),
        ),
      ),
    );
  }
}

class _EventDetail extends StatelessWidget {
  const _EventDetail({required this.event});

  final DisasterEvent event;

  @override
  Widget build(BuildContext context) {
    final latitude = event.latitude;
    final longitude = event.longitude;
    final coordinates = latitude == null || longitude == null
        ? "Not reported"
        : "${latitude.toStringAsFixed(5)}, ${longitude.toStringAsFixed(5)} (WGS84)";

    return Column(
      key: const Key("eventDetailContent"),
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
                  StatusBadge(label: event.hazardLabel, tone: BadgeTone.accent),
                  verificationBadge(event.verificationStatus),
                  freshnessBadge(event.freshness),
                ],
              ),
              const SizedBox(height: 12),
              Text(
                event.title,
                key: const Key("eventDetailTitle"),
                style: const TextStyle(
                  fontSize: 20,
                  fontWeight: FontWeight.w800,
                  height: 1.3,
                ),
              ),
              if (event.description != null) ...[
                const SizedBox(height: 10),
                Text(
                  event.description!,
                  style: const TextStyle(
                    color: AppColors.textSecondary,
                    height: 1.5,
                  ),
                ),
              ],
            ],
          ),
        ),
        const SizedBox(height: 12),
        SectionCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const AppSectionHeader(title: "Event record"),
              const SizedBox(height: 10),
              InfoRow(label: "Event ID", value: event.id),
              InfoRow(label: "Hazard", value: event.hazardLabel),
              InfoRow(
                label: "Public location",
                value: event.locationLabel ?? "Not reported",
              ),
              InfoRow(label: "Coordinates", value: coordinates),
              InfoRow(label: "Event time", value: event.timeLabel),
              InfoRow(
                label: "First detected",
                value: formatTimestamp(event.firstDetectedAt),
              ),
              InfoRow(
                label: "Last updated",
                value: formatTimestamp(event.lastUpdatedAt),
              ),
              InfoRow(label: "Source severity", value: event.severityLabel),
              InfoRow(
                label: "Source status",
                value: event.sourceStatus ?? "Not reported",
              ),
              InfoRow(
                label: "Verification",
                value: titleCaseToken(event.verificationStatus),
              ),
              InfoRow(
                label: "Freshness",
                value: titleCaseToken(event.freshness),
              ),
            ],
          ),
        ),
        const SizedBox(height: 12),
        SectionCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const AppSectionHeader(title: "Provider sources"),
              const SizedBox(height: 10),
              if (event.sources.isEmpty)
                const Text(
                  "The API did not return provider provenance for this event.",
                  style: TextStyle(
                    color: AppColors.textSecondary,
                    height: 1.45,
                  ),
                )
              else
                for (var index = 0; index < event.sources.length; index++) ...[
                  if (index > 0) const Divider(height: 24),
                  _SourceBlock(source: event.sources[index]),
                ],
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
                "This is not an evacuation order and not proof of current conditions at the location. Unverified or stale provider records are shown as reported. Follow local authorities for safety decisions.",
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

class _SourceBlock extends StatelessWidget {
  const _SourceBlock({required this.source});

  final EventSourceInfo source;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            Expanded(
              child: Text(
                source.providerName,
                style: const TextStyle(
                  fontSize: 14.5,
                  fontWeight: FontWeight.w800,
                ),
              ),
            ),
            if (source.isPrimary)
              const StatusBadge(label: "PRIMARY", tone: BadgeTone.accent),
          ],
        ),
        if (source.attribution != null) ...[
          const SizedBox(height: 4),
          Text(
            source.attribution!,
            style: const TextStyle(
              color: AppColors.textSecondary,
              fontSize: 12.5,
              height: 1.4,
            ),
          ),
        ],
        if (source.sourceSeverity != null) ...[
          const SizedBox(height: 6),
          Text(
            "Source severity: ${titleCaseToken(source.sourceSeverity!)}",
            style: const TextStyle(color: AppColors.muted, fontSize: 12),
          ),
        ],
        if (source.retrievedAt != null) ...[
          const SizedBox(height: 4),
          Text(
            "Retrieved: ${formatTimestamp(source.retrievedAt!)}",
            style: const TextStyle(color: AppColors.muted, fontSize: 12),
          ),
        ],
        if (source.sourceUrl != null) ...[
          const SizedBox(height: 4),
          Text(
            "Source URL: ${source.sourceUrl}",
            style: const TextStyle(color: AppColors.muted, fontSize: 12),
          ),
        ],
      ],
    );
  }
}
