class NotificationPreferences {
  const NotificationPreferences({
    required this.id,
    required this.userId,
    required this.smsConsent,
    required this.pushConsent,
    this.maskedPhoneNumber,
    this.homeLatitude,
    this.homeLongitude,
    required this.monitoringRadiusKm,
    required this.preferredLanguage,
    required this.updatedAt,
  });

  factory NotificationPreferences.fromJson(Map<String, dynamic> json) {
    return NotificationPreferences(
      id: json["id"] as String? ?? "",
      userId: json["user_id"] as String? ?? "",
      smsConsent: json["sms_consent"] as bool? ?? false,
      pushConsent: json["push_consent"] as bool? ?? true,
      maskedPhoneNumber: json["masked_phone_number"] as String?,
      homeLatitude: (json["home_latitude"] as num?)?.toDouble(),
      homeLongitude: (json["home_longitude"] as num?)?.toDouble(),
      monitoringRadiusKm:
          (json["monitoring_radius_km"] as num?)?.toDouble() ?? 10.0,
      preferredLanguage: json["preferred_language"] as String? ?? "en",
      updatedAt: DateTime.tryParse(json["updated_at"] as String? ?? "") ??
          DateTime.now().toUtc(),
    );
  }

  final String id;
  final String userId;
  final bool smsConsent;
  final bool pushConsent;
  final String? maskedPhoneNumber;
  final double? homeLatitude;
  final double? homeLongitude;
  final double monitoringRadiusKm;
  final String preferredLanguage;
  final DateTime updatedAt;

  NotificationPreferences copyWith({
    bool? smsConsent,
    bool? pushConsent,
    String? maskedPhoneNumber,
    double? homeLatitude,
    double? homeLongitude,
    double? monitoringRadiusKm,
    String? preferredLanguage,
  }) {
    return NotificationPreferences(
      id: id,
      userId: userId,
      smsConsent: smsConsent ?? this.smsConsent,
      pushConsent: pushConsent ?? this.pushConsent,
      maskedPhoneNumber: maskedPhoneNumber ?? this.maskedPhoneNumber,
      homeLatitude: homeLatitude ?? this.homeLatitude,
      homeLongitude: homeLongitude ?? this.homeLongitude,
      monitoringRadiusKm: monitoringRadiusKm ?? this.monitoringRadiusKm,
      preferredLanguage: preferredLanguage ?? this.preferredLanguage,
      updatedAt: DateTime.now().toUtc(),
    );
  }
}
