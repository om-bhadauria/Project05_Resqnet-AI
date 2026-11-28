class GeoAlert {
  const GeoAlert({
    required this.id,
    required this.title,
    required this.message,
    required this.severity,
    required this.status,
    required this.targetAreaType,
    this.centerLatitude,
    this.centerLongitude,
    this.radiusKm,
    this.targetZone,
    required this.channels,
    required this.isSimulation,
    required this.createdAt,
    this.dispatchedAt,
    this.supportingIncidentId,
  });

  factory GeoAlert.fromJson(Map<String, dynamic> json) {
    final rawChannels = json["channels"];
    final channels = <String>[];
    if (rawChannels is List) {
      for (final c in rawChannels) {
        if (c is String) {
          channels.add(c);
        }
      }
    }

    return GeoAlert(
      id: json["id"] as String? ?? "",
      title: json["title"] as String? ?? "Emergency Alert",
      message: json["message"] as String? ?? "",
      severity: json["severity"] as String? ?? "warning",
      status: json["status"] as String? ?? "draft",
      targetAreaType: json["target_area_type"] as String? ?? "radius",
      centerLatitude: (json["center_latitude"] as num?)?.toDouble(),
      centerLongitude: (json["center_longitude"] as num?)?.toDouble(),
      radiusKm: (json["radius_km"] as num?)?.toDouble(),
      targetZone: json["target_zone"] as String?,
      channels: channels,
      isSimulation: json["is_simulation"] as bool? ?? false,
      createdAt: DateTime.tryParse(json["created_at"] as String? ?? "") ??
          DateTime.now().toUtc(),
      dispatchedAt: json["dispatched_at"] != null
          ? DateTime.tryParse(json["dispatched_at"] as String)
          : null,
      supportingIncidentId: json["supporting_incident_id"] as String?,
    );
  }

  final String id;
  final String title;
  final String message;
  final String severity; // info, warning, critical, extreme
  final String status; // draft, approved, queued, sent, partially_delivered, failed, cancelled
  final String targetAreaType;
  final double? centerLatitude;
  final double? centerLongitude;
  final double? radiusKm;
  final String? targetZone;
  final List<String> channels;
  final bool isSimulation;
  final DateTime createdAt;
  final DateTime? dispatchedAt;
  final String? supportingIncidentId;

  bool get isCriticalOrExtreme =>
      severity == "critical" || severity == "extreme";
}
