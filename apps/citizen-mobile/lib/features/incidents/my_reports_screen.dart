import "package:flutter/material.dart";
import "package:resqnet_citizen/app/theme.dart";
import "package:resqnet_citizen/core/api_client.dart";
import "package:resqnet_citizen/core/formatters.dart";
import "package:resqnet_citizen/models/offline_report.dart";
import "package:resqnet_citizen/models/owned_incident.dart";
import "package:resqnet_citizen/services/incident_repository.dart";
import "package:resqnet_citizen/services/report_sync_service.dart";
import "package:resqnet_citizen/services/session_manager.dart";
import "package:resqnet_citizen/shared/badges.dart";
import "package:resqnet_citizen/shared/state_views.dart";

/// The signed-in citizen's own report history.
///
/// Records come from the authenticated `/incidents/mine` route, which scopes
/// ownership on the server. The app never downloads the public feed to derive
/// a history and never sends an identity parameter of its own.
class MyReportsScreen extends StatefulWidget {
  const MyReportsScreen({
    super.key,
    required this.repository,
    required this.sessionManager,
    required this.isDemo,
    required this.onViewStatus,
    required this.onStartReport,
    this.onOpenReport,
    this.syncService,
  });

  final IncidentReadRepository repository;
  final SessionManager sessionManager;
  final bool isDemo;
  final ValueChanged<String> onViewStatus;
  final VoidCallback onStartReport;
  final ValueChanged<OwnedIncident>? onOpenReport;
  final ReportSyncService? syncService;

  @override
  State<MyReportsScreen> createState() => _MyReportsScreenState();
}

class _MyReportsScreenState extends State<MyReportsScreen> {
  static const _pageSize = 20;

  final List<OwnedIncident> _items = [];
  int _total = 0;
  bool _loading = false;
  bool _loadingMore = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    widget.syncService?.addListener(_onSyncChanged);
    if (!widget.isDemo) {
      _load(reset: true);
    }
  }

  @override
  void dispose() {
    widget.syncService?.removeListener(_onSyncChanged);
    super.dispose();
  }

  void _onSyncChanged() {
    if (mounted) {
      setState(() {});
    }
  }

  Future<void> _load({required bool reset}) async {
    if (widget.isDemo) {
      return;
    }
    if (reset ? _loading : _loadingMore) {
      return;
    }
    final accessToken = widget.sessionManager.accessToken;
    if (accessToken == null || accessToken.isEmpty) {
      await widget.sessionManager.handleUnauthorized();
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
      final page = await widget.repository.fetchMyIncidents(
        accessToken: accessToken,
        limit: _pageSize,
        offset: reset ? 0 : _items.length,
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
      if (error.isUnauthorized) {
        await widget.sessionManager.handleUnauthorized();
        return;
      }
      _handleLoadError(error.message, reset: reset);
    } on Exception {
      _handleLoadError(
        "Your report history could not be loaded. Check the connection and retry.",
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

  @override
  Widget build(BuildContext context) {
    return SafeArea(
      key: const Key("myReportsScreen"),
      child: PageWidth(
        child: AnimatedBuilder(
          animation: widget.sessionManager,
          builder: (context, _) {
            final reference = widget.sessionManager.lastSubmissionReference;
            return RefreshIndicator(
              onRefresh: () => _load(reset: true),
              child: ListView(
                key: const Key("myReportsList"),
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
                              "My reports",
                              style: TextStyle(
                                fontSize: 26,
                                fontWeight: FontWeight.w900,
                              ),
                            ),
                            SizedBox(height: 4),
                            Text(
                              "Every operational report submitted with this account, newest first.",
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
                        key: const Key("myReportsRefreshButton"),
                        tooltip: "Refresh my reports",
                        onPressed: widget.isDemo || _loading
                            ? null
                            : () => _load(reset: true),
                        icon: const Icon(Icons.refresh),
                      ),
                    ],
                  ),
                  const SizedBox(height: 16),
                  if (widget.isDemo)
                    const SectionCard(
                      child: InlineNotice(
                        message:
                            "Demo mode has no account and no server-side report history. Simulated submissions are never sent.",
                        tone: NoticeTone.demo,
                      ),
                    )
                  else ...[
                    ..._offlineReportChildren(),
                    ..._historyChildren(),
                  ],
                  const SizedBox(height: 12),
                  SectionCard(
                    key: const Key("myReportsSessionCard"),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const AppSectionHeader(
                          title: "Last report in this session",
                        ),
                        const SizedBox(height: 10),
                        if (reference == null)
                          const Text(
                            "No operational report has been submitted in this session. This is not a record of your full history.",
                            style: TextStyle(
                              color: AppColors.textSecondary,
                              height: 1.5,
                            ),
                          )
                        else ...[
                          InfoRow(label: "Reference", value: reference),
                          const SizedBox(height: 4),
                          OutlinedButton(
                            key: const Key("myReportsViewStatus"),
                            onPressed: () => widget.onViewStatus(reference),
                            child: const Text("View public status"),
                          ),
                        ],
                        const SizedBox(height: 10),
                        const Text(
                          "This reference is held in memory for the current session only. It is cleared when you sign out or the app closes.",
                          style: TextStyle(
                            color: AppColors.muted,
                            fontSize: 11.5,
                            height: 1.45,
                          ),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(height: 12),
                  SectionCard(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const AppSectionHeader(title: "Submit another report"),
                        const SizedBox(height: 8),
                        const Text(
                          "A duplicate submission returns HTTP 409 with the existing reference; the app preserves that reference instead of creating a second report.",
                          style: TextStyle(
                            color: AppColors.textSecondary,
                            height: 1.5,
                          ),
                        ),
                        const SizedBox(height: 14),
                        FilledButton.tonalIcon(
                          key: const Key("myReportsStartReport"),
                          onPressed: widget.onStartReport,
                          icon: const Icon(Icons.add_alert_outlined),
                          label: const Text("Report an incident"),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            );
          },
        ),
      ),
    );
  }

  List<Widget> _offlineReportChildren() {
    final sync = widget.syncService;
    if (sync == null || sync.reports.isEmpty) {
      return const [];
    }
    return [
      SectionCard(
        key: const Key("offlineReportsSectionCard"),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                const Expanded(
                  child: AppSectionHeader(
                    title: "Offline reports & drafts",
                    subtitle: "Locally persisted reports and synchronization queue",
                  ),
                ),
                if (sync.pendingCount > 0)
                  TextButton.icon(
                    key: const Key("myReportsSyncAllButton"),
                    onPressed: sync.isSyncing ? null : () => sync.syncAll(),
                    icon: sync.isSyncing
                        ? const SizedBox(
                            width: 14,
                            height: 14,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : const Icon(Icons.sync, size: 16),
                    label: Text(sync.isSyncing ? "Syncing…" : "Sync all"),
                  ),
              ],
            ),
            const SizedBox(height: 12),
            for (final r in sync.reports) ...[
              Container(
                key: Key("offlineReportItem_${r.id}"),
                padding: const EdgeInsets.all(12),
                margin: const EdgeInsets.only(bottom: 8),
                decoration: BoxDecoration(
                  color: AppColors.surfaceRaised,
                  borderRadius: BorderRadius.circular(10),
                  border: Border.all(color: AppColors.border),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        Text(
                          r.category.toUpperCase().replaceAll("_", " "),
                          style: const TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w700,
                            color: AppColors.textPrimary,
                          ),
                        ),
                        StatusBadge(
                          label: r.status.label.toUpperCase(),
                          tone: switch (r.status) {
                            OfflineReportStatus.submitted => BadgeTone.success,
                            OfflineReportStatus.pendingSync => BadgeTone.warning,
                            OfflineReportStatus.failedSync => BadgeTone.danger,
                            OfflineReportStatus.draft => BadgeTone.neutral,
                          },
                        ),
                      ],
                    ),
                    const SizedBox(height: 6),
                    Text(
                      r.description,
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        fontSize: 13,
                        color: AppColors.textSecondary,
                      ),
                    ),
                    if (r.locationText.isNotEmpty) ...[
                      const SizedBox(height: 4),
                      Text(
                        r.locationText,
                        style: const TextStyle(
                          fontSize: 11.5,
                          color: AppColors.muted,
                        ),
                      ),
                    ],
                    if (r.syncError != null) ...[
                      const SizedBox(height: 6),
                      Text(
                        r.syncError!,
                        style: const TextStyle(
                          fontSize: 11,
                          color: AppColors.error,
                        ),
                      ),
                    ],
                    const SizedBox(height: 8),
                    Row(
                      mainAxisAlignment: MainAxisAlignment.end,
                      children: [
                        if (r.status != OfflineReportStatus.submitted)
                          OutlinedButton(
                            key: Key("retryOfflineReport_${r.id}"),
                            onPressed: sync.isSyncing
                                ? null
                                : () => sync.retryReport(r.id),
                            child: const Text("Sync now", style: TextStyle(fontSize: 12)),
                          ),
                        const SizedBox(width: 8),
                        TextButton(
                          key: Key("discardOfflineReport_${r.id}"),
                          onPressed: () => sync.deleteReport(r.id),
                          child: const Text("Discard", style: TextStyle(fontSize: 12, color: AppColors.muted)),
                        ),
                      ],
                    ),
                  ],
                ),
              ),
            ],
          ],
        ),
      ),
      const SizedBox(height: 12),
    ];
  }

  List<Widget> _historyChildren() {
    if (_loading && _items.isEmpty) {
      return const [
        SectionCard(
          key: Key("myReportsLoading"),
          child: LoadingState(label: "Loading your reports…"),
        ),
        SizedBox(height: 12),
      ];
    }
    if (_error != null && _items.isEmpty) {
      return [
        SectionCard(
          key: const Key("myReportsError"),
          child: ErrorState(
            message: _error!,
            onRetry: () => _load(reset: true),
          ),
        ),
        const SizedBox(height: 12),
      ];
    }
    if (_items.isEmpty) {
      return const [
        SectionCard(
          key: Key("myReportsEmpty"),
          child: MessageState(
            icon: Icons.assignment_outlined,
            title: "No reports submitted yet",
            message:
                "Reports submitted with this account will appear here. Records imported without a reporter are not part of your history.",
            tone: AppColors.muted,
          ),
        ),
        SizedBox(height: 12),
      ];
    }
    return [
      for (final incident in _items) ...[
        _OwnedIncidentCard(
          incident: incident,
          onTap: widget.onOpenReport == null
              ? null
              : () => widget.onOpenReport!(incident),
        ),
        const SizedBox(height: 12),
      ],
      if (_items.length < _total)
        OutlinedButton(
          key: const Key("myReportsLoadMore"),
          onPressed: _loadingMore ? null : () => _load(reset: false),
          child: Text(
            _loadingMore
                ? "Loading…"
                : "Load more (${_items.length} of $_total)",
          ),
        )
      else
        Text(
          "Showing ${_items.length} of $_total reports.",
          textAlign: TextAlign.center,
          style: const TextStyle(color: AppColors.muted, fontSize: 12),
        ),
      const SizedBox(height: 12),
    ];
  }
}

class _OwnedIncidentCard extends StatelessWidget {
  const _OwnedIncidentCard({required this.incident, this.onTap});

  final OwnedIncident incident;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    return SectionCard(
      key: Key("myReportCard-${incident.id}"),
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
              verificationBadge(incident.verificationStatus),
              observedBadge(incident.observedStatus),
            ],
          ),
          const SizedBox(height: 10),
          Text(
            incident.description,
            maxLines: 3,
            overflow: TextOverflow.ellipsis,
            style: const TextStyle(
              fontSize: 15,
              fontWeight: FontWeight.w700,
              height: 1.35,
            ),
          ),
          const SizedBox(height: 10),
          _MetaLine(
            icon: Icons.place_outlined,
            text: incident.locationLabel,
          ),
          _MetaLine(
            icon: Icons.schedule_outlined,
            text: "Reported: ${formatTimestamp(incident.reportedAt)}",
          ),
          _MetaLine(
            icon: Icons.warning_amber_outlined,
            text: incident.riskLabel,
          ),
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
