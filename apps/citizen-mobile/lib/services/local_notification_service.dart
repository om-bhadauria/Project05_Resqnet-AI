import "dart:async";
import "dart:io" show Platform;
import "package:flutter/services.dart";

class SmsIntentResult {
  const SmsIntentResult({
    required this.success,
    required this.status,
    required this.provider,
    this.errorCode,
    this.errorDetail,
  });

  factory SmsIntentResult.fromMap(Map<dynamic, dynamic> map) {
    return SmsIntentResult(
      success: map["success"] as bool? ?? false,
      status: map["status"] as String? ?? "failed",
      provider: map["provider"] as String? ?? "sms_intent",
      errorCode: map["error_code"] as String?,
      errorDetail: map["error_detail"] as String?,
    );
  }

  final bool success;
  final String status;
  final String provider;
  final String? errorCode;
  final String? errorDetail;
}

abstract class LocalNotificationService {
  Future<bool> checkPermission();
  Future<bool> requestPermission();
  Future<bool> showNotification({
    required int id,
    required String title,
    required String message,
    required String severity,
    String? alertId,
  });
  Future<SmsIntentResult> launchSmsIntent({
    required String phoneNumber,
    required String message,
  });
  Stream<String> get onNotificationTapped;
  Future<String?> getInitialAlertId();
}

class NativeLocalNotificationService implements LocalNotificationService {
  NativeLocalNotificationService({MethodChannel? channel})
      : _channel = channel ?? const MethodChannel("resqnet.notifications/native") {
    _channel.setMethodCallHandler(_handleNativeCall);
  }

  final MethodChannel _channel;
  final StreamController<String> _tappedController =
      StreamController<String>.broadcast();

  Future<dynamic> _handleNativeCall(MethodCall call) async {
    if (call.method == "onNotificationTapped") {
      final alertId = call.arguments as String?;
      if (alertId != null && alertId.isNotEmpty) {
        _tappedController.add(alertId);
      }
    }
  }

  @override
  Stream<String> get onNotificationTapped => _tappedController.stream;

  @override
  Future<bool> checkPermission() async {
    try {
      if (!Platform.isAndroid) return true;
      final res = await _channel.invokeMethod<bool>("checkNotificationPermission");
      return res ?? false;
    } catch (_) {
      return false;
    }
  }

  @override
  Future<bool> requestPermission() async {
    try {
      if (!Platform.isAndroid) return true;
      final res =
          await _channel.invokeMethod<bool>("requestNotificationPermission");
      return res ?? false;
    } catch (_) {
      return false;
    }
  }

  @override
  Future<bool> showNotification({
    required int id,
    required String title,
    required String message,
    required String severity,
    String? alertId,
  }) async {
    try {
      if (!Platform.isAndroid) return true;
      final res = await _channel.invokeMethod<bool>("showLocalNotification", {
        "id": id,
        "title": title,
        "message": message,
        "severity": severity,
        "alertId": alertId,
      });
      return res ?? false;
    } catch (_) {
      return false;
    }
  }

  @override
  Future<SmsIntentResult> launchSmsIntent({
    required String phoneNumber,
    required String message,
  }) async {
    try {
      if (!Platform.isAndroid) {
        return const SmsIntentResult(
          success: true,
          status: "messaging_app_opened",
          provider: "sms_intent",
        );
      }
      final res = await _channel.invokeMapMethod<dynamic, dynamic>(
        "launchSmsIntent",
        {
          "phoneNumber": phoneNumber,
          "message": message,
        },
      );
      if (res != null) {
        return SmsIntentResult.fromMap(res);
      }
      return const SmsIntentResult(
        success: false,
        status: "failed",
        provider: "sms_intent",
        errorCode: "null_response",
        errorDetail: "No response from Android platform channel.",
      );
    } catch (e) {
      return SmsIntentResult(
        success: false,
        status: "failed",
        provider: "sms_intent",
        errorCode: "channel_exception",
        errorDetail: e.toString(),
      );
    }
  }

  @override
  Future<String?> getInitialAlertId() async {
    try {
      if (!Platform.isAndroid) return null;
      return await _channel.invokeMethod<String>("getInitialAlertId");
    } catch (_) {
      return null;
    }
  }
}

class FakeLocalNotificationService implements LocalNotificationService {
  FakeLocalNotificationService({
    this.hasPermission = true,
    this.canLaunchSms = true,
  });

  bool hasPermission;
  bool canLaunchSms;
  final List<Map<String, dynamic>> shownNotifications = [];
  final List<Map<String, String>> launchedSmsIntents = [];
  final StreamController<String> _tappedController =
      StreamController<String>.broadcast();
  String? initialAlertId;

  @override
  Stream<String> get onNotificationTapped => _tappedController.stream;

  void triggerNotificationTap(String alertId) {
    _tappedController.add(alertId);
  }

  @override
  Future<bool> checkPermission() async => hasPermission;

  @override
  Future<bool> requestPermission() async {
    hasPermission = true;
    return true;
  }

  @override
  Future<bool> showNotification({
    required int id,
    required String title,
    required String message,
    required String severity,
    String? alertId,
  }) async {
    if (!hasPermission) return false;
    shownNotifications.add({
      "id": id,
      "title": title,
      "message": message,
      "severity": severity,
      "alertId": alertId,
      "timestamp": DateTime.now().toUtc(),
    });
    return true;
  }

  @override
  Future<SmsIntentResult> launchSmsIntent({
    required String phoneNumber,
    required String message,
  }) async {
    if (!canLaunchSms) {
      return const SmsIntentResult(
        success: false,
        status: "failed",
        provider: "sms_intent",
        errorCode: "no_sms_app",
        errorDetail: "No compatible SMS application found on device.",
      );
    }
    launchedSmsIntents.add({
      "phoneNumber": phoneNumber,
      "message": message,
    });
    return const SmsIntentResult(
      success: true,
      status: "messaging_app_opened",
      provider: "sms_intent",
    );
  }

  @override
  Future<String?> getInitialAlertId() async => initialAlertId;
}
