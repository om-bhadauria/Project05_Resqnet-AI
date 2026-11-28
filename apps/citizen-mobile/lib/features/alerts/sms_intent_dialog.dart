import "package:flutter/material.dart";
import "package:resqnet_citizen/app/theme.dart";
import "package:resqnet_citizen/models/geo_alert.dart";
import "package:resqnet_citizen/services/local_notification_service.dart";

class SmsIntentPreviewSheet extends StatefulWidget {
  const SmsIntentPreviewSheet({
    super.key,
    required this.alert,
    this.initialPhoneNumber,
    required this.notificationService,
    required this.onIntentLaunched,
    required this.onCancelled,
  });

  final GeoAlert alert;
  final String? initialPhoneNumber;
  final LocalNotificationService notificationService;
  final Future<void> Function(String recipient, SmsIntentResult result)
      onIntentLaunched;
  final Future<void> Function() onCancelled;

  @override
  State<SmsIntentPreviewSheet> createState() => _SmsIntentPreviewSheetState();
}

class _SmsIntentPreviewSheetState extends State<SmsIntentPreviewSheet> {
  late final TextEditingController _phoneController;
  late final String _composedMessage;
  bool _isLaunching = false;
  String? _errorMessage;

  @override
  void initState() {
    super.initState();
    _phoneController = TextEditingController(text: widget.initialPhoneNumber ?? "");
    _composedMessage = _buildMessage();
  }

  @override
  void dispose() {
    _phoneController.dispose();
    super.dispose();
  }

  String _buildMessage() {
    final alert = widget.alert;
    final buffer = StringBuffer();
    buffer.writeln("[RESQNET-AI EMERGENCY ADVISORY]");
    buffer.writeln("${alert.severity.toUpperCase()}: ${alert.title}");
    if (alert.targetZone != null && alert.targetZone!.isNotEmpty) {
      buffer.writeln("Zone: ${alert.targetZone}");
    }
    if (alert.centerLatitude != null && alert.centerLongitude != null) {
      buffer.writeln(
          "Location: ${alert.centerLatitude!.toStringAsFixed(4)}, ${alert.centerLongitude!.toStringAsFixed(4)}");
      buffer.writeln(
          "Maps: https://maps.google.com/?q=${alert.centerLatitude},${alert.centerLongitude}");
    }
    buffer.writeln("Advisory: ${alert.message}");
    return buffer.toString().trim();
  }

  Future<void> _handleConfirm() async {
    final phone = _phoneController.text.trim();
    if (phone.isEmpty || phone.length < 5) {
      setState(() {
        _errorMessage = "Please enter a valid phone number.";
      });
      return;
    }

    setState(() {
      _isLaunching = true;
      _errorMessage = null;
    });

    try {
      final result = await widget.notificationService.launchSmsIntent(
        phoneNumber: phone,
        message: _composedMessage,
      );

      await widget.onIntentLaunched(phone, result);

      if (mounted) {
        Navigator.of(context).pop(true);
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _errorMessage = "Failed to launch SMS app: $e";
          _isLaunching = false;
        });
      }
    }
  }

  Future<void> _handleCancel() async {
    await widget.onCancelled();
    if (mounted) {
      Navigator.of(context).pop(false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final alert = widget.alert;
    final isCritical = alert.isCriticalOrExtreme;

    return Padding(
      padding: EdgeInsets.only(
        bottom: MediaQuery.of(context).viewInsets.bottom,
      ),
      child: Container(
        constraints: BoxConstraints(
          maxHeight: MediaQuery.of(context).size.height * 0.85,
        ),
        padding: const EdgeInsets.fromLTRB(20, 20, 20, 24),
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              // Header
              Row(
                children: [
                  Container(
                    padding: const EdgeInsets.all(8),
                    decoration: BoxDecoration(
                      color: isCritical
                          ? AppColors.accent.withAlpha(25)
                          : AppColors.surface,
                      borderRadius: BorderRadius.circular(8),
                    ),
                    child: Icon(
                      Icons.sms_outlined,
                      size: 22,
                      color: isCritical ? AppColors.accent : AppColors.muted,
                    ),
                  ),
                  const SizedBox(width: 12),
                  const Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          "Share Disaster Advisory via SMS",
                          style: TextStyle(
                            fontSize: 16,
                            fontWeight: FontWeight.w800,
                            letterSpacing: -0.2,
                          ),
                        ),
                        Text(
                          "User-Initiated Zero-Cost Android Intent",
                          style: TextStyle(
                            fontSize: 12,
                            color: AppColors.muted,
                          ),
                        ),
                      ],
                    ),
                  ),
                  IconButton(
                    icon: const Icon(Icons.close),
                    tooltip: "Cancel",
                    onPressed: _isLaunching ? null : _handleCancel,
                  ),
                ],
              ),
              const SizedBox(height: 16),

              // Honesty & Carrier Disclaimer
              Container(
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: AppColors.surface,
                  borderRadius: BorderRadius.circular(10),
                  border: Border.all(color: AppColors.border),
                ),
                child: const Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Icon(
                      Icons.shield_outlined,
                      size: 18,
                      color: AppColors.accent,
                    ),
                    SizedBox(width: 10),
                    Expanded(
                      child: Text(
                        "Transparency Protocol: Tapping 'Open SMS App' launches your default Android messaging application with this message pre-filled. RESQNET-AI never sends background SMS and never bills carrier fees. Standard carrier SMS rates apply.",
                        style: TextStyle(
                          fontSize: 11,
                          height: 1.4,
                          color: AppColors.muted,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
              const SizedBox(height: 16),

              // Recipient Phone Input
              const Text(
                "Recipient Phone Number",
                style: TextStyle(
                  fontSize: 12,
                  fontWeight: FontWeight.w700,
                ),
              ),
              const SizedBox(height: 6),
              TextField(
                controller: _phoneController,
                keyboardType: TextInputType.phone,
                decoration: InputDecoration(
                  hintText: "e.g. +91 98765 43210",
                  prefixIcon: const Icon(Icons.phone_outlined, size: 20),
                  border: OutlineInputBorder(
                    borderRadius: BorderRadius.circular(10),
                  ),
                  contentPadding: const EdgeInsets.symmetric(
                    horizontal: 14,
                    vertical: 12,
                  ),
                ),
              ),
              const SizedBox(height: 16),

              // Message Preview Box
              const Text(
                "Pre-filled Message Preview",
                style: TextStyle(
                  fontSize: 12,
                  fontWeight: FontWeight.w700,
                ),
              ),
              const SizedBox(height: 6),
              Container(
                width: double.infinity,
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: AppColors.scaffold,
                  borderRadius: BorderRadius.circular(10),
                  border: Border.all(color: AppColors.border),
                ),
                child: Text(
                  _composedMessage,
                  style: const TextStyle(
                    fontFamily: "monospace",
                    fontSize: 12,
                    height: 1.45,
                  ),
                ),
              ),

              if (_errorMessage != null) ...[
                const SizedBox(height: 12),
                Text(
                  _errorMessage!,
                  style: const TextStyle(
                    fontSize: 12,
                    color: AppColors.accent,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ],

              const SizedBox(height: 20),

              // Action Buttons
              Row(
                mainAxisAlignment: MainAxisAlignment.end,
                children: [
                  TextButton(
                    onPressed: _isLaunching ? null : _handleCancel,
                    child: const Text("Cancel"),
                  ),
                  const SizedBox(width: 8),
                  ElevatedButton.icon(
                    key: const Key("btnConfirmOpenSms"),
                    onPressed: _isLaunching ? null : _handleConfirm,
                    icon: _isLaunching
                        ? const SizedBox(
                            width: 16,
                            height: 16,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : const Icon(Icons.send_outlined, size: 18),
                    label: Text(_isLaunching ? "Opening..." : "Open SMS App"),
                    style: ElevatedButton.styleFrom(
                      backgroundColor:
                          isCritical ? AppColors.accent : AppColors.surfaceRaised,
                      foregroundColor: Colors.white,
                      padding: const EdgeInsets.symmetric(
                        horizontal: 18,
                        vertical: 12,
                      ),
                      shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(10),
                      ),
                    ),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}
