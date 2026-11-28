import "dart:async";
import "package:flutter/material.dart";
import "package:resqnet_citizen/app/theme.dart";
import "package:resqnet_citizen/features/alerts/sms_intent_dialog.dart";
import "package:resqnet_citizen/models/geo_alert.dart";
import "package:resqnet_citizen/models/notification_preferences.dart";
import "package:resqnet_citizen/models/received_alert_notification.dart";
import "package:resqnet_citizen/services/alert_repository.dart";
import "package:resqnet_citizen/services/local_notification_service.dart";
import "package:resqnet_citizen/services/notification_history_store.dart";
import "package:resqnet_citizen/services/session_manager.dart";
import "package:resqnet_citizen/shared/state_views.dart";

class AlertsScreen extends StatefulWidget {
  const AlertsScreen({
    super.key,
    required this.alertRepository,
    required this.sessionManager,
    required this.isDemo,
    this.notificationService,
    this.historyStore,
  });

  final AlertRepository alertRepository;
  final SessionManager sessionManager;
  final bool isDemo;
  final LocalNotificationService? notificationService;
  final NotificationHistoryStore? historyStore;

  @override
  State<AlertsScreen> createState() => _AlertsScreenState();
}

class _AlertsScreenState extends State<AlertsScreen> {
  late final LocalNotificationService _notificationService;
  late final NotificationHistoryStore _historyStore;
  StreamSubscription<String>? _tappedSubscription;

  List<GeoAlert> _alerts = const [];
  List<ReceivedAlertNotification> _history = const [];
  NotificationPreferences? _preferences;
  bool _loading = false;
  String? _error;
  bool _hasNotificationPermission = true;
  int _selectedTab = 0; // 0 = Advisories, 1 = History

  @override
  void initState() {
    super.initState();
    _notificationService = widget.notificationService ??
        (widget.isDemo
            ? FakeLocalNotificationService()
            : NativeLocalNotificationService());
    _historyStore = widget.historyStore ??
        (widget.isDemo
            ? InMemoryNotificationHistoryStore()
            : EncryptedNotificationHistoryStore());

    _tappedSubscription =
        _notificationService.onNotificationTapped.listen(_handleNotificationTapped);

    _initPermissionsAndData();
  }

  @override
  void dispose() {
    _tappedSubscription?.cancel();
    super.dispose();
  }

  Future<void> _initPermissionsAndData() async {
    final hasPerm = await _notificationService.checkPermission();
    if (mounted) {
      setState(() {
        _hasNotificationPermission = hasPerm;
      });
    }
    await _loadData();
  }

  void _handleNotificationTapped(String alertId) {
    if (!mounted) return;
    // Find matching alert if in list and highlight/notify
    final match = _alerts.where((a) => a.id == alertId).firstOrNull;
    if (match != null) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text("Opened notification for: ${match.title}"),
          backgroundColor: AppColors.surfaceRaised,
          duration: const Duration(seconds: 3),
        ),
      );
    }
  }

  Future<void> _requestNotificationPermission() async {
    final granted = await _notificationService.requestPermission();
    if (mounted) {
      setState(() {
        _hasNotificationPermission = granted;
      });
      if (granted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text("Emergency notifications enabled successfully."),
            backgroundColor: AppColors.surfaceRaised,
          ),
        );
      } else {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text(
                "Notifications permission denied. Alerts may not appear in system shade."),
            backgroundColor: AppColors.error,
          ),
        );
      }
    }
  }

  Future<void> _loadData() async {
    setState(() {
      _loading = true;
      _error = null;
    });

    try {
      final alerts = await widget.alertRepository.fetchAlerts();
      NotificationPreferences? prefs;
      if (widget.sessionManager.isAuthenticated || widget.isDemo) {
        prefs = await widget.alertRepository.fetchPreferences();
      }
      final history = await _historyStore.getHistory();

      if (mounted) {
        setState(() {
          _alerts = alerts;
          _preferences = prefs;
          _history = history;
          _loading = false;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _error = e.toString();
          _loading = false;
        });
      }
    }
  }

  void _openPreferencesSheet() {
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: AppColors.surface,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
      ),
      builder: (sheetContext) {
        return _PreferencesSheet(
          initialPreferences: _preferences,
          onSave: (smsConsent, pushConsent, phone, radius) async {
            final updated = await widget.alertRepository.updatePreferences(
              smsConsent: smsConsent,
              pushConsent: pushConsent,
              phoneNumber: phone,
              monitoringRadiusKm: radius,
            );
            if (mounted) {
              setState(() {
                _preferences = updated;
              });
            }
          },
        );
      },
    );
  }

  void _openSmsPreviewDialog(GeoAlert alert) {
    showModalBottomSheet<bool>(
      context: context,
      isScrollControlled: true,
      backgroundColor: AppColors.surface,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
      ),
      builder: (sheetContext) {
        return SmsIntentPreviewSheet(
          alert: alert,
          initialPhoneNumber: _preferences?.maskedPhoneNumber != null &&
                  !_preferences!.maskedPhoneNumber!.contains("*")
              ? _preferences!.maskedPhoneNumber
              : null,
          notificationService: _notificationService,
          onIntentLaunched: (phone, result) async {
            try {
              await widget.alertRepository.recordIntentStatus(
                alertId: alert.id,
                status: result.status,
                recipientContact: phone,
                failureCode: result.errorCode,
                failureDetail: result.errorDetail,
                auditReason:
                    "Citizen opened Android messaging app via explicit intent preview.",
              );
            } catch (_) {}
            if (mounted) {
              ScaffoldMessenger.of(context).showSnackBar(
                const SnackBar(
                  content: Text(
                      "Messaging app opened. Send the SMS from your messaging app to complete delivery."),
                  backgroundColor: AppColors.surfaceRaised,
                ),
              );
            }
          },
          onCancelled: () async {
            try {
              await widget.alertRepository.recordIntentStatus(
                alertId: alert.id,
                status: "cancelled",
                failureCode: "user_cancelled",
                failureDetail: "User dismissed SMS intent preview sheet.",
                auditReason: "User cancelled SMS intent preview.",
              );
            } catch (_) {}
          },
        );
      },
    );
  }

  Future<void> _simulateLocalNotification(GeoAlert alert) async {
    final id = alert.id.hashCode.abs() % 100000;
    final shown = await _notificationService.showNotification(
      id: id,
      title: alert.title,
      message: alert.message,
      severity: alert.severity,
      alertId: alert.id,
    );

    // Save to local notification history
    final record = ReceivedAlertNotification(
      id: "notif-$id-${DateTime.now().millisecondsSinceEpoch}",
      alertId: alert.id,
      title: alert.title,
      message: alert.message,
      severity: alert.severity,
      receivedAt: DateTime.now().toUtc(),
      isRead: false,
    );
    await _historyStore.save(record);
    final history = await _historyStore.getHistory();

    if (mounted) {
      setState(() {
        _history = history;
      });
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(shown
              ? "Local notification triggered in channel 'resqnet_emergency_alerts'."
              : "Notification simulated and added to local history."),
          backgroundColor: AppColors.surfaceRaised,
        ),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final unreadCount = _history.where((n) => !n.isRead).length;

    return Scaffold(
      appBar: AppBar(
        title: const Text("Emergency GeoAlerts"),
        actions: [
          IconButton(
            key: const Key("btnAlertHistory"),
            icon: Badge(
              isLabelVisible: unreadCount > 0,
              label: Text("$unreadCount"),
              child: Icon(_selectedTab == 1
                  ? Icons.crisis_alert_outlined
                  : Icons.history_outlined),
            ),
            tooltip: _selectedTab == 1
                ? "Active Advisories"
                : "Notification History",
            onPressed: () async {
              final nextTab = _selectedTab == 0 ? 1 : 0;
              final history = await _historyStore.getHistory();
              if (mounted) {
                setState(() {
                  _selectedTab = nextTab;
                  _history = history;
                });
              }
            },
          ),
          IconButton(
            icon: const Icon(Icons.refresh),
            tooltip: "Refresh alerts",
            onPressed: _loading ? null : _loadData,
          ),
          if (widget.sessionManager.isAuthenticated || widget.isDemo)
            IconButton(
              icon: const Icon(Icons.tune_outlined),
              tooltip: "Notification preferences",
              onPressed: _openPreferencesSheet,
            ),
        ],
      ),
      body: SafeArea(
        child: PageWidth(
          child: RefreshIndicator(
            onRefresh: _loadData,
            child: ListView(
              key: const Key("alertsScreenList"),
              padding: const EdgeInsets.fromLTRB(20, 16, 20, 32),
              children: [
                // Permission Warning Banner if disabled
                if (!_hasNotificationPermission) ...[
                  _buildPermissionBanner(),
                  const SizedBox(height: 14),
                ],

                _buildPreferencesHeaderCard(),
                const SizedBox(height: 16),

                Row(
                  children: [
                    const Icon(Icons.crisis_alert_outlined,
                        size: 20, color: AppColors.accent),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text(
                        _selectedTab == 0
                            ? "Active Disaster Advisories"
                            : "Local Notification Archive",
                        style: const TextStyle(
                          fontSize: 16,
                          fontWeight: FontWeight.w800,
                          letterSpacing: -0.2,
                        ),
                      ),
                    ),
                    TextButton.icon(
                      key: const Key("tabAlertHistory"),
                      icon: Icon(
                          _selectedTab == 1
                              ? Icons.crisis_alert_outlined
                              : Icons.history_outlined,
                          size: 14),
                      label: Text(
                        _selectedTab == 1
                            ? "Active"
                            : "History (${_history.length})",
                        style: const TextStyle(fontSize: 11),
                      ),
                      onPressed: () async {
                        final nextTab = _selectedTab == 0 ? 1 : 0;
                        final history = await _historyStore.getHistory();
                        if (mounted) {
                          setState(() {
                            _selectedTab = nextTab;
                            _history = history;
                          });
                        }
                      },
                    ),
                  ],
                ),
                const SizedBox(height: 12),

                if (_selectedTab == 0) ...[
                  // Active Advisories Section
                  if (_loading && _alerts.isEmpty)
                    const LoadingState(
                        label: "Checking for active emergency alerts…")
                  else if (_error != null && _alerts.isEmpty)
                    ErrorState(message: _error!, onRetry: _loadData)
                  else if (_alerts.isEmpty)
                    const MessageState(
                      icon: Icons.notifications_off_outlined,
                      title: "No Active Advisories",
                      message:
                          "There are currently no active public emergency alerts targeted for this region.",
                    )
                  else
                    ..._alerts.map((alert) => _AlertCard(
                          alert: alert,
                          onShareSms: () => _openSmsPreviewDialog(alert),
                          onSimulateNotification: () =>
                              _simulateLocalNotification(alert),
                        )),
                ] else ...[
                  // Notification History Section
                  _buildHistorySection(),
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }

  Widget _buildPermissionBanner() {
    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: AppColors.error.withAlpha(20),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: AppColors.error.withAlpha(80)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Row(
            children: [
              Icon(Icons.notifications_paused_outlined,
                  color: AppColors.error, size: 20),
              SizedBox(width: 8),
              Expanded(
                child: Text(
                  "Notifications Disabled",
                  style: TextStyle(
                    fontSize: 14,
                    fontWeight: FontWeight.w800,
                    color: AppColors.error,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 6),
          const Text(
            "Android local notifications are required to receive critical evacuation orders and life-safety advisories in real time.",
            style: TextStyle(fontSize: 12, height: 1.4),
          ),
          const SizedBox(height: 10),
          Align(
            alignment: Alignment.centerRight,
            child: ElevatedButton.icon(
              key: const Key("btnEnableNotifications"),
              onPressed: _requestNotificationPermission,
              icon: const Icon(Icons.notifications_active_outlined, size: 16),
              label: const Text("Enable Notifications"),
              style: ElevatedButton.styleFrom(
                backgroundColor: AppColors.error,
                foregroundColor: Colors.white,
                padding:
                    const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(8),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildHistorySection() {
    if (_history.isEmpty) {
      return const MessageState(
        icon: Icons.history_outlined,
        title: "No Notification History",
        message:
            "Previously received emergency notifications will appear here for local offline review.",
      );
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          children: [
            Expanded(
              child: Text(
                "${_history.length} Saved Advisories",
                style: const TextStyle(
                  fontSize: 13,
                  fontWeight: FontWeight.w700,
                  color: AppColors.muted,
                ),
              ),
            ),
            Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                TextButton(
                  key: const Key("btnMarkAllRead"),
                  onPressed: () async {
                    await _historyStore.markAllAsRead();
                    final updated = await _historyStore.getHistory();
                    if (mounted) setState(() => _history = updated);
                  },
                  child: const Text("Mark All Read",
                      style: TextStyle(fontSize: 11)),
                ),
                TextButton(
                  onPressed: () async {
                    await _historyStore.clear();
                    if (mounted) setState(() => _history = const []);
                  },
                  child: const Text("Clear", style: TextStyle(fontSize: 11)),
                ),
              ],
            ),
          ],
        ),
        const SizedBox(height: 8),
        ..._history.map(
          (item) => Container(
            margin: const EdgeInsets.only(bottom: 8),
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(
              color: item.isRead
                  ? AppColors.surface
                  : AppColors.surfaceRaised,
              borderRadius: BorderRadius.circular(10),
              border: Border.all(
                color: item.isRead
                    ? AppColors.border
                    : AppColors.accent.withAlpha(120),
              ),
            ),
            child: InkWell(
              onTap: () async {
                if (!item.isRead) {
                  await _historyStore.markAsRead(item.id);
                  final updated = await _historyStore.getHistory();
                  if (mounted) setState(() => _history = updated);
                }
              },
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Container(
                        padding: const EdgeInsets.symmetric(
                            horizontal: 6, vertical: 2),
                        decoration: BoxDecoration(
                          color: item.severity.toLowerCase() == "critical"
                              ? AppColors.error.withAlpha(30)
                              : AppColors.warning.withAlpha(30),
                          borderRadius: BorderRadius.circular(4),
                        ),
                        child: Text(
                          item.severity.toUpperCase(),
                          style: TextStyle(
                            fontSize: 10,
                            fontWeight: FontWeight.w800,
                            color: item.severity.toLowerCase() == "critical"
                                ? AppColors.error
                                : AppColors.warning,
                          ),
                        ),
                      ),
                      const Spacer(),
                      Text(
                        "${item.receivedAt.hour.toString().padLeft(2, '0')}:${item.receivedAt.minute.toString().padLeft(2, '0')} UTC",
                        style: const TextStyle(
                            fontSize: 10, color: AppColors.muted),
                      ),
                    ],
                  ),
                  const SizedBox(height: 6),
                  Text(
                    item.title,
                    style: const TextStyle(
                      fontSize: 13,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  const SizedBox(height: 4),
                  Text(
                    item.message,
                    style: const TextStyle(
                      fontSize: 11,
                      color: AppColors.textSecondary,
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ],
    );
  }

  Widget _buildPreferencesHeaderCard() {
    final prefs = _preferences;
    final isAuth = widget.sessionManager.isAuthenticated || widget.isDemo;

    return SectionCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Container(
                padding: const EdgeInsets.all(8),
                decoration: BoxDecoration(
                  color: AppColors.accentSoft,
                  borderRadius: BorderRadius.circular(8),
                ),
                child: const Icon(Icons.notifications_active_outlined,
                    color: AppColors.accent, size: 20),
              ),
              const SizedBox(width: 12),
              const Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      "GeoTargeted Alerts",
                      style:
                          TextStyle(fontSize: 15, fontWeight: FontWeight.bold),
                    ),
                    Text(
                      "Critical alerts sent only to residents in affected zones.",
                      style: TextStyle(fontSize: 12, color: AppColors.muted),
                    ),
                  ],
                ),
              ),
            ],
          ),
          const SizedBox(height: 12),
          if (isAuth && prefs != null) ...[
            Wrap(
              spacing: 8,
              runSpacing: 6,
              children: [
                _StatusChip(
                  label: prefs.smsConsent
                      ? "SMS: ${prefs.maskedPhoneNumber ?? 'Active'}"
                      : "SMS: Disabled",
                  active: prefs.smsConsent,
                  icon: Icons.sms_outlined,
                ),
                _StatusChip(
                  label: prefs.pushConsent ? "Push: Enabled" : "Push: Disabled",
                  active: prefs.pushConsent,
                  icon: Icons.notifications_outlined,
                ),
                _StatusChip(
                  label:
                      "Radius: ${prefs.monitoringRadiusKm.toStringAsFixed(0)} km",
                  active: true,
                  icon: Icons.radar_outlined,
                ),
              ],
            ),
            const SizedBox(height: 10),
            Align(
              alignment: Alignment.centerRight,
              child: TextButton.icon(
                onPressed: _openPreferencesSheet,
                icon: const Icon(Icons.settings_outlined, size: 16),
                label: const Text("Configure Consent & Radius"),
              ),
            ),
          ] else ...[
            const Text(
              "Sign in to consent to direct SMS and Push alerts when disasters are corroborated in your immediate area.",
              style: TextStyle(fontSize: 12, color: AppColors.textSecondary),
            ),
          ],
        ],
      ),
    );
  }
}

class _StatusChip extends StatelessWidget {
  const _StatusChip({
    required this.label,
    required this.active,
    required this.icon,
  });

  final String label;
  final bool active;
  final IconData icon;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 5),
      decoration: BoxDecoration(
        color: active ? AppColors.surfaceRaised : AppColors.surfaceInset,
        borderRadius: BorderRadius.circular(6),
        border: Border.all(
          color: active ? AppColors.borderHighlight : AppColors.border,
        ),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, size: 13, color: active ? AppColors.accent : AppColors.muted),
          const SizedBox(width: 5),
          Text(
            label,
            style: TextStyle(
              fontSize: 11,
              fontWeight: FontWeight.w600,
              color: active ? AppColors.textPrimary : AppColors.muted,
            ),
          ),
        ],
      ),
    );
  }
}

class _AlertCard extends StatelessWidget {
  const _AlertCard({
    required this.alert,
    this.onShareSms,
    this.onSimulateNotification,
  });

  final GeoAlert alert;
  final VoidCallback? onShareSms;
  final VoidCallback? onSimulateNotification;

  Color _severityColor() {
    switch (alert.severity.toLowerCase()) {
      case "extreme":
      case "critical":
        return AppColors.error;
      case "warning":
        return AppColors.warning;
      default:
        return AppColors.accent;
    }
  }

  @override
  Widget build(BuildContext context) {
    final color = _severityColor();

    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: Container(
        decoration: BoxDecoration(
          color: AppColors.surface,
          borderRadius: BorderRadius.circular(12),
          border: Border.all(color: color.withValues(alpha: 0.5), width: 1.2),
        ),
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Container(
                    padding:
                        const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                    decoration: BoxDecoration(
                      color: color.withValues(alpha: 0.15),
                      borderRadius: BorderRadius.circular(4),
                    ),
                    child: Text(
                      alert.severity.toUpperCase(),
                      style: TextStyle(
                        fontSize: 11,
                        fontWeight: FontWeight.w900,
                        color: color,
                        letterSpacing: 0.5,
                      ),
                    ),
                  ),
                  if (alert.isSimulation) ...[
                    const SizedBox(width: 8),
                    Container(
                      padding: const EdgeInsets.symmetric(
                          horizontal: 7, vertical: 3),
                      decoration: BoxDecoration(
                        color: AppColors.demo.withValues(alpha: 0.2),
                        borderRadius: BorderRadius.circular(4),
                        border: Border.all(
                            color: AppColors.demo.withValues(alpha: 0.6)),
                      ),
                      child: const Text(
                        "SIMULATION",
                        style: TextStyle(
                          fontSize: 10,
                          fontWeight: FontWeight.w800,
                          color: AppColors.demo,
                        ),
                      ),
                    ),
                  ],
                  const Spacer(),
                  if (alert.dispatchedAt != null)
                    Text(
                      _formatTime(alert.dispatchedAt!),
                      style:
                          const TextStyle(fontSize: 11, color: AppColors.muted),
                    ),
                ],
              ),
              const SizedBox(height: 10),
              Text(
                alert.title,
                style: const TextStyle(
                  fontSize: 16,
                  fontWeight: FontWeight.w800,
                  height: 1.2,
                ),
              ),
              const SizedBox(height: 6),
              Text(
                alert.message,
                style: const TextStyle(
                  fontSize: 13,
                  color: AppColors.textSecondary,
                  height: 1.4,
                ),
              ),
              const SizedBox(height: 12),
              const Divider(color: AppColors.border, height: 1),
              const SizedBox(height: 10),
              Row(
                crossAxisAlignment: CrossAxisAlignment.center,
                children: [
                  Expanded(
                    child: Wrap(
                      spacing: 8,
                      runSpacing: 4,
                      children: [
                        if (alert.targetZone != null)
                          _MetaBadge(
                              icon: Icons.location_on_outlined,
                              text: alert.targetZone!),
                        if (alert.radiusKm != null)
                          _MetaBadge(
                              icon: Icons.radar,
                              text: "Radius: ${alert.radiusKm!.toStringAsFixed(1)} km"),
                        _MetaBadge(
                            icon: Icons.podcasts,
                            text: alert.channels.join(", ").toUpperCase()),
                      ],
                    ),
                  ),
                  if (onShareSms != null) ...[
                    const SizedBox(width: 6),
                    FilledButton.icon(
                      key: Key("btnShareSms_${alert.id}"),
                      onPressed: onShareSms,
                      icon: const Icon(Icons.sms_outlined, size: 12),
                      label: const Text("Share SMS",
                          style: TextStyle(fontSize: 10, fontWeight: FontWeight.bold)),
                      style: FilledButton.styleFrom(
                        backgroundColor: color,
                        padding: const EdgeInsets.symmetric(
                            horizontal: 8, vertical: 2),
                        minimumSize: const Size(0, 26),
                      ),
                    ),
                  ],
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }

  String _formatTime(DateTime time) {
    final diff = DateTime.now().toUtc().difference(time);
    if (diff.inMinutes < 60) {
      return "${diff.inMinutes}m ago";
    }
    if (diff.inHours < 24) {
      return "${diff.inHours}h ago";
    }
    return "${diff.inDays}d ago";
  }
}

class _MetaBadge extends StatelessWidget {
  const _MetaBadge({required this.icon, required this.text});

  final IconData icon;
  final String text;

  @override
  Widget build(BuildContext context) {
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Icon(icon, size: 12, color: AppColors.muted),
        const SizedBox(width: 4),
        Text(text,
            style: const TextStyle(
                fontSize: 11,
                color: AppColors.muted,
                fontWeight: FontWeight.w500)),
      ],
    );
  }
}

class _PreferencesSheet extends StatefulWidget {
  const _PreferencesSheet({
    required this.initialPreferences,
    required this.onSave,
  });

  final NotificationPreferences? initialPreferences;
  final Future<void> Function(
    bool smsConsent,
    bool pushConsent,
    String? phone,
    double radius,
  ) onSave;

  @override
  State<_PreferencesSheet> createState() => _PreferencesSheetState();
}

class _PreferencesSheetState extends State<_PreferencesSheet> {
  late bool _smsConsent;
  late bool _pushConsent;
  late double _radius;
  late final TextEditingController _phoneController;
  bool _saving = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _smsConsent = widget.initialPreferences?.smsConsent ?? false;
    _pushConsent = widget.initialPreferences?.pushConsent ?? true;
    _radius = widget.initialPreferences?.monitoringRadiusKm ?? 10.0;
    _phoneController = TextEditingController();
  }

  @override
  void dispose() {
    _phoneController.dispose();
    super.dispose();
  }

  Future<void> _handleSave() async {
    setState(() {
      _saving = true;
      _error = null;
    });

    final phone = _phoneController.text.trim();
    if (_smsConsent &&
        phone.isEmpty &&
        widget.initialPreferences?.maskedPhoneNumber == null) {
      setState(() {
        _error = "Please enter a valid phone number for SMS emergency alerts.";
        _saving = false;
      });
      return;
    }

    try {
      await widget.onSave(
        _smsConsent,
        _pushConsent,
        phone.isNotEmpty ? phone : null,
        _radius,
      );
      if (mounted) {
        Navigator.of(context).pop();
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _error = e.toString();
          _saving = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: EdgeInsets.only(
        left: 20,
        right: 20,
        top: 20,
        bottom: MediaQuery.of(context).viewInsets.bottom + 24,
      ),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const Text(
                "Notification Preferences",
                style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold),
              ),
              const Spacer(),
              IconButton(
                icon: const Icon(Icons.close),
                onPressed: () => Navigator.of(context).pop(),
              ),
            ],
          ),
          const SizedBox(height: 8),
          const Text(
            "Configure how and where RESQNET delivers emergency alerts to you.",
            style: TextStyle(fontSize: 12, color: AppColors.muted),
          ),
          const SizedBox(height: 16),
          SwitchListTile(
            title: const Text("Push Notifications",
                style: TextStyle(fontWeight: FontWeight.w600)),
            subtitle: const Text(
                "Receive fast app advisories for emergency events.",
                style: TextStyle(fontSize: 12, color: AppColors.muted)),
            value: _pushConsent,
            activeThumbColor: AppColors.accent,
            onChanged: (val) => setState(() => _pushConsent = val),
            contentPadding: EdgeInsets.zero,
          ),
          const Divider(color: AppColors.border),
          SwitchListTile(
            title: const Text("SMS Emergency Alerts",
                style: TextStyle(fontWeight: FontWeight.w600)),
            subtitle: const Text(
                "Receive direct cellular SMS text alerts during critical evacuations.",
                style: TextStyle(fontSize: 12, color: AppColors.muted)),
            value: _smsConsent,
            activeThumbColor: AppColors.accent,
            onChanged: (val) => setState(() => _smsConsent = val),
            contentPadding: EdgeInsets.zero,
          ),
          if (_smsConsent) ...[
            const SizedBox(height: 8),
            TextField(
              controller: _phoneController,
              keyboardType: TextInputType.phone,
              decoration: InputDecoration(
                labelText: "Mobile Phone Number (E.164 format)",
                hintText: widget.initialPreferences?.maskedPhoneNumber ??
                    "+919876543210",
                border: const OutlineInputBorder(),
                prefixIcon: const Icon(Icons.phone_outlined),
              ),
            ),
          ],
          const SizedBox(height: 16),
          Text(
            "Monitoring Radius: ${_radius.toStringAsFixed(0)} km",
            style: const TextStyle(fontWeight: FontWeight.w600),
          ),
          Slider(
            value: _radius,
            min: 1.0,
            max: 50.0,
            divisions: 49,
            activeColor: AppColors.accent,
            label: "${_radius.toStringAsFixed(0)} km",
            onChanged: (val) => setState(() => _radius = val),
          ),
          if (_error != null) ...[
            const SizedBox(height: 8),
            Text(_error!,
                style:
                    const TextStyle(color: AppColors.error, fontSize: 12)),
          ],
          const SizedBox(height: 16),
          SizedBox(
            width: double.infinity,
            height: 46,
            child: FilledButton(
              onPressed: _saving ? null : _handleSave,
              child: _saving
                  ? const SizedBox(
                      height: 20,
                      width: 20,
                      child: CircularProgressIndicator(strokeWidth: 2))
                  : const Text("Save Preferences"),
            ),
          ),
        ],
      ),
    );
  }
}
