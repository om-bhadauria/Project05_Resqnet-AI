import "package:flutter/material.dart";
import "package:resqnet_citizen/app/theme.dart";
import "package:resqnet_citizen/core/api_client.dart";
import "package:resqnet_citizen/core/formatters.dart";
import "package:resqnet_citizen/models/disaster_event.dart";
import "package:resqnet_citizen/services/event_repository.dart";
import "package:resqnet_citizen/shared/badges.dart";
import "package:resqnet_citizen/shared/state_views.dart";

class EventsScreen extends StatefulWidget {
  const EventsScreen({
    super.key,
    required this.repository,
    required this.isDemo,
    this.onOpenEvent,
  });

  final EventRepository repository;
  final bool isDemo;
  final ValueChanged<String>? onOpenEvent;

  @override
  State<EventsScreen> createState() => _EventsScreenState();
}

class _EventsScreenState extends State<EventsScreen> {
  static const _pageSize = 20;

  static const List<(String?, String)> _hazardFilters = [
    (null, "All"),
    ("flood", "Flood"),
    ("urban_flood", "Urban flood"),
    ("cyclone", "Cyclone"),
    ("earthquake", "Earthquake"),
    ("wildfire", "Wildfire"),
    ("landslide", "Landslide"),
    ("severe_storm", "Severe storm"),
    ("other", "Other"),
  ];

  final List<DisasterEvent> _items = [];
  int _total = 0;
  String? _hazard;
  bool _loading = false;
  bool _loadingMore = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    if (!widget.isDemo) {
      _load(reset: true);
    }
  }

  Future<void> _load({required bool reset}) async {
    if (widget.isDemo) {
      return;
    }
    if (reset ? _loading : _loadingMore) {
      return;
    }
    setState(() {
      if (reset) {
        _loading = true;
        _error = null;
      } else {
        _loadingMore = true;
      }
    });

    try {
      final page = await widget.repository.fetchEvents(
        limit: _pageSize,
        offset: reset ? 0 : _items.length,
        hazard: _hazard,
      );
      if (!mounted) {
        return;
      }
      setState(() {
        if (reset) {
          _items
            ..clear()
            ..addAll(page.items);
        } else {
          _items.addAll(page.items);
        }
        _total = page.total;
        _error = null;
      });
    } on ApiException catch (error) {
      _handleLoadError(error.message, reset: reset);
    } on Exception {
      _handleLoadError(
        "The official event feed could not be loaded. Check the connection and retry.",
        reset: reset,
      );
    } finally {
      if (mounted) {
        setState(() {
          _loading = false;
          _loadingMore = false;
        });
      }
    }
  }

  void _handleLoadError(String message, {required bool reset}) {
    if (!mounted) {
      return;
    }
    if (reset) {
      setState(() {
        _error = message;
      });
    } else {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(message)),
      );
    }
  }

  void _selectHazard(String? hazard) {
    if (_loading || _loadingMore || hazard == _hazard) {
      return;
    }
    setState(() {
      _hazard = hazard;
    });
    _load(reset: true);
  }

  @override
  Widget build(BuildContext context) {
    return SafeArea(
      key: const Key("eventsScreen"),
      child: PageWidth(
        child: RefreshIndicator(
          onRefresh: () => _load(reset: true),
          child: ListView(
            physics: const AlwaysScrollableScrollPhysics(),
            padding: const EdgeInsets.fromLTRB(20, 18, 20, 32),
            children: [
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          "Disaster events",
                          style: TextStyle(
                            fontSize: 26,
                            fontWeight: FontWeight.w900,
                          ),
                        ),
                        SizedBox(height: 4),
                        Text(
                          "Official events from registered providers. An empty feed is not a safety signal.",
                          style: TextStyle(
                            color: AppColors.muted,
                            fontSize: 12.5,
                            height: 1.4,
                          ),
                        ),
                      ],
                    ),
                  ),
                  IconButton(
                    key: const Key("eventsRefreshButton"),
                    tooltip: "Refresh events",
                    onPressed: widget.isDemo || _loading
                        ? null
                        : () => _load(reset: true),
                    icon: const Icon(Icons.refresh),
                  ),
                ],
              ),
              const SizedBox(height: 16),
              if (!widget.isDemo) ...[
                SingleChildScrollView(
                  scrollDirection: Axis.horizontal,
                  child: Row(
                    children: [
                      for (final (value, label) in _hazardFilters) ...[
                        ChoiceChip(
                          key: Key("eventFilter-${value ?? "all"}"),
                          label: Text(label),
                          selected: _hazard == value,
                          onSelected: _loading || _loadingMore
                              ? null
                              : (_) => _selectHazard(value),
                        ),
                        const SizedBox(width: 8),
                      ],
                    ],
                  ),
                ),
                const SizedBox(height: 12),
              ],
              if (widget.isDemo)
                const SectionCard(
                  key: Key("eventsUnavailable"),
                  child: UnavailableState(
                    title: "Events unavailable in Demo mode",
                    message:
                        "The standalone Demo has no network access and never contacts the API. Use the Live variant to read official events.",
                    icon: Icons.wifi_off_outlined,
                  ),
                )
              else if (_loading && _items.isEmpty)
                const SectionCard(child: LoadingState(label: "Loading events…"))
              else if (_error != null && _items.isEmpty)
                SectionCard(
                  key: const Key("eventsError"),
                  child: ErrorState(
                    message: _error!,
                    onRetry: () => _load(reset: true),
                  ),
                )
              else if (_items.isEmpty)
                SectionCard(
                  key: const Key("eventsEmpty"),
                  child: MessageState(
                    icon: Icons.public_off_outlined,
                    title: _hazard == null
                        ? "No official events available"
                        : "No events match this filter",
                    message: _hazard == null
                        ? "No events have been ingested yet. This does not mean conditions are safe; follow local authorities."
                        : "The selected hazard has no events in the current feed. Clearing the filter shows all official events. This does not mean conditions are safe.",
                    tone: AppColors.muted,
                  ),
                )
              else ...[
                for (final event in _items) ...[
                  _EventCard(
                    event: event,
                    onTap: widget.onOpenEvent == null
                        ? null
                        : () => widget.onOpenEvent!(event.id),
                  ),
                  const SizedBox(height: 12),
                ],
                if (_items.length < _total)
                  OutlinedButton(
                    key: const Key("eventsLoadMore"),
                    onPressed: _loadingMore
                        ? null
                        : () => _load(reset: false),
                    child: Text(
                      _loadingMore
                          ? "Loading…"
                          : "Load more (${_items.length} of $_total)",
                    ),
                  )
                else
                  Text(
                    "Showing ${_items.length} of $_total official events.",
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
    );
  }
}

class _EventCard extends StatelessWidget {
  const _EventCard({required this.event, this.onTap});

  final DisasterEvent event;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    return SectionCard(
      key: Key("eventCard-${event.id}"),
      onTap: onTap,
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
          const SizedBox(height: 10),
          Text(
            event.title,
            style: const TextStyle(
              fontSize: 16.5,
              fontWeight: FontWeight.w800,
              height: 1.3,
            ),
          ),
          if (event.description != null) ...[
            const SizedBox(height: 6),
            Text(
              event.description!,
              maxLines: 3,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(
                color: AppColors.textSecondary,
                height: 1.4,
              ),
            ),
          ],
          const SizedBox(height: 10),
          if (event.locationLabel != null)
            _MetaLine(
              icon: Icons.place_outlined,
              text: event.locationLabel!,
            ),
          _MetaLine(
            icon: Icons.schedule_outlined,
            text: "Event time: ${event.timeLabel}",
          ),
          _MetaLine(
            icon: Icons.update,
            text: "Updated: ${formatTimestamp(event.lastUpdatedAt)}",
          ),
          _MetaLine(
            icon: Icons.warning_amber_outlined,
            text: event.severityLabel,
          ),
          if (event.sourceName != null) ...[
            const SizedBox(height: 8),
            const Divider(),
            const SizedBox(height: 8),
            _MetaLine(
              icon: Icons.source_outlined,
              text: event.sourceAttribution == null
                  ? "Source: ${event.sourceName}"
                  : "Source: ${event.sourceName} · ${event.sourceAttribution}",
            ),
          ],
        ],
      ),
    );
  }
}

class _MetaLine extends StatelessWidget {
  const _MetaLine({required this.icon, required this.text});

  final IconData icon;
  final String text;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(top: 4),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(icon, size: 15, color: AppColors.muted),
          const SizedBox(width: 7),
          Expanded(
            child: Text(
              text,
              style: const TextStyle(
                color: AppColors.textSecondary,
                fontSize: 12.5,
                height: 1.35,
              ),
            ),
          ),
        ],
      ),
    );
  }
}
