import "package:resqnet_citizen/core/api_client.dart";
import "package:resqnet_citizen/models/geo_alert.dart";
import "package:resqnet_citizen/models/notification_preferences.dart";
import "package:resqnet_citizen/services/session_manager.dart";

abstract class AlertRepository {
  Future<List<GeoAlert>> fetchAlerts({int limit = 50, int offset = 0});

  Future<NotificationPreferences?> fetchPreferences();

  Future<NotificationPreferences> updatePreferences({
    required bool smsConsent,
    required bool pushConsent,
    String? phoneNumber,
    String? fcmToken,
    double? homeLatitude,
    double? homeLongitude,
    double monitoringRadiusKm = 10.0,
    String preferredLanguage = "en",
  });

  Future<void> recordIntentStatus({
    required String alertId,
    required String status,
    String channel = "sms",
    String? recipientContact,
    String? failureCode,
    String? failureDetail,
    required String auditReason,
  });
}

class HttpAlertRepository implements AlertRepository {
  HttpAlertRepository(this._client, this._sessionManager);

  final ApiClient _client;
  final SessionManager _sessionManager;

  @override
  Future<List<GeoAlert>> fetchAlerts({int limit = 50, int offset = 0}) async {
    final token = _sessionManager.accessToken;
    final path = "/alerts?limit=$limit&offset=$offset";
    final decoded = await _client.getJson(path, accessToken: token);
    final data = decoded["data"];
    if (data is! List) {
      throw const ApiException("Unexpected alerts response format.");
    }

    final alerts = <GeoAlert>[];
    for (final item in data) {
      if (item is Map<String, dynamic>) {
        alerts.add(GeoAlert.fromJson(item));
      }
    }
    return alerts;
  }

  @override
  Future<NotificationPreferences?> fetchPreferences() async {
    final token = _sessionManager.accessToken;
    if (token == null || token.isEmpty) {
      return null;
    }

    final decoded = await _client.getJson(
      "/notifications/preferences",
      accessToken: token,
    );
    final data = decoded["data"];
    if (data is! Map<String, dynamic>) {
      throw const ApiException("Unexpected notification preferences format.");
    }
    return NotificationPreferences.fromJson(data);
  }

  @override
  Future<NotificationPreferences> updatePreferences({
    required bool smsConsent,
    required bool pushConsent,
    String? phoneNumber,
    String? fcmToken,
    double? homeLatitude,
    double? homeLongitude,
    double monitoringRadiusKm = 10.0,
    String preferredLanguage = "en",
  }) async {
    final token = _sessionManager.accessToken;
    if (token == null || token.isEmpty) {
      throw const ApiException("You must be signed in to update notification preferences.");
    }

    final payload = <String, dynamic>{
      "sms_consent": smsConsent,
      "push_consent": pushConsent,
      if (phoneNumber != null) "phone_number": phoneNumber,
      if (fcmToken != null) "fcm_token": fcmToken,
      if (homeLatitude != null) "home_latitude": homeLatitude,
      if (homeLongitude != null) "home_longitude": homeLongitude,
      "monitoring_radius_km": monitoringRadiusKm,
      "preferred_language": preferredLanguage,
    };

    final decoded = await _client.putJson(
      "/notifications/preferences",
      payload,
      accessToken: token,
    );
    final data = decoded["data"];
    if (data is! Map<String, dynamic>) {
      throw const ApiException("Unexpected notification preferences format.");
    }
    return NotificationPreferences.fromJson(data);
  }

  @override
  Future<void> recordIntentStatus({
    required String alertId,
    required String status,
    String channel = "sms",
    String? recipientContact,
    String? failureCode,
    String? failureDetail,
    required String auditReason,
  }) async {
    final token = _sessionManager.accessToken;
    final payload = <String, dynamic>{
      "channel": channel,
      "status": status,
      if (recipientContact != null) "recipient_contact": recipientContact,
      if (failureCode != null) "failure_code": failureCode,
      if (failureDetail != null) "failure_detail": failureDetail,
      "audit_reason": auditReason,
    };
    await _client.postJson(
      "/alerts/$alertId/intent-status",
      payload,
      accessToken: token,
    );
  }
}

class SimulatedAlertRepository implements AlertRepository {
  SimulatedAlertRepository();

  NotificationPreferences _prefs = NotificationPreferences(
    id: "sim-pref-1",
    userId: "sim-user-1",
    smsConsent: true,
    pushConsent: true,
    maskedPhoneNumber: "+91****3210",
    homeLatitude: 12.9716,
    homeLongitude: 77.5946,
    monitoringRadiusKm: 10.0,
    preferredLanguage: "en",
    updatedAt: DateTime.now().toUtc(),
  );

  @override
  Future<List<GeoAlert>> fetchAlerts({int limit = 50, int offset = 0}) async {
    return [
      GeoAlert(
        id: "sim-alert-001",
        title: "Simulation: Flash Flood Emergency Warning",
        message: "River crossing water level exceeds safety threshold in Riverside Ward 4. Move to designated high ground immediately.",
        severity: "critical",
        status: "sent",
        targetAreaType: "radius",
        centerLatitude: 12.9716,
        centerLongitude: 77.5946,
        radiusKm: 5.0,
        targetZone: "Riverside Ward 4 (demo)",
        channels: const ["sms", "push"],
        isSimulation: true,
        createdAt: DateTime.now().toUtc().subtract(const Duration(hours: 1)),
        dispatchedAt: DateTime.now().toUtc().subtract(const Duration(minutes: 45)),
        supportingIncidentId: "10000000-0000-4000-8000-000000000001",
      ),
      GeoAlert(
        id: "sim-alert-002",
        title: "Simulation: Urban Underpass Waterlogging Advisory",
        message: "Central Underpass is submerged. Traffic diversion in effect. Avoid non-essential transit through this corridor.",
        severity: "warning",
        status: "sent",
        targetAreaType: "radius",
        centerLatitude: 12.9782,
        centerLongitude: 77.6071,
        radiusKm: 3.0,
        targetZone: "Central Underpass (demo)",
        channels: const ["push"],
        isSimulation: true,
        createdAt: DateTime.now().toUtc().subtract(const Duration(hours: 3)),
        dispatchedAt: DateTime.now().toUtc().subtract(const Duration(hours: 2, minutes: 30)),
        supportingIncidentId: "10000000-0000-4000-8000-000000000002",
      ),
    ];
  }

  @override
  Future<NotificationPreferences?> fetchPreferences() async {
    return _prefs;
  }

  @override
  Future<NotificationPreferences> updatePreferences({
    required bool smsConsent,
    required bool pushConsent,
    String? phoneNumber,
    String? fcmToken,
    double? homeLatitude,
    double? homeLongitude,
    double monitoringRadiusKm = 10.0,
    String preferredLanguage = "en",
  }) async {
    _prefs = _prefs.copyWith(
      smsConsent: smsConsent,
      pushConsent: pushConsent,
      maskedPhoneNumber: phoneNumber != null && phoneNumber.length > 7
          ? "${phoneNumber.substring(0, 3)}****${phoneNumber.substring(phoneNumber.length - 4)}"
          : _prefs.maskedPhoneNumber,
      homeLatitude: homeLatitude,
      homeLongitude: homeLongitude,
      monitoringRadiusKm: monitoringRadiusKm,
      preferredLanguage: preferredLanguage,
    );
    return _prefs;
  }

  final List<Map<String, dynamic>> recordedIntentUpdates = [];

  @override
  Future<void> recordIntentStatus({
    required String alertId,
    required String status,
    String channel = "sms",
    String? recipientContact,
    String? failureCode,
    String? failureDetail,
    required String auditReason,
  }) async {
    recordedIntentUpdates.add({
      "alert_id": alertId,
      "status": status,
      "channel": channel,
      "recipient_contact": recipientContact,
      "failure_code": failureCode,
      "failure_detail": failureDetail,
      "audit_reason": auditReason,
      "timestamp": DateTime.now().toUtc(),
    });
  }
}

class UnavailableAlertRepository implements AlertRepository {
  const UnavailableAlertRepository();

  @override
  Future<List<GeoAlert>> fetchAlerts({int limit = 50, int offset = 0}) async {
    return const [];
  }

  @override
  Future<NotificationPreferences?> fetchPreferences() async {
    return null;
  }

  @override
  Future<NotificationPreferences> updatePreferences({
    required bool smsConsent,
    required bool pushConsent,
    String? phoneNumber,
    String? fcmToken,
    double? homeLatitude,
    double? homeLongitude,
    double monitoringRadiusKm = 10.0,
    String preferredLanguage = "en",
  }) async {
    throw const ApiException("Alert service is unavailable.");
  }

  @override
  Future<void> recordIntentStatus({
    required String alertId,
    required String status,
    String channel = "sms",
    String? recipientContact,
    String? failureCode,
    String? failureDetail,
    required String auditReason,
  }) async {
    throw const ApiException("Alert service is unavailable.");
  }
}
