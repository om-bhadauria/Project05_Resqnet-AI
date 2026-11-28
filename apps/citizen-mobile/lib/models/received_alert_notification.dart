class ReceivedAlertNotification {
  const ReceivedAlertNotification({
    required this.id,
    required this.alertId,
    required this.title,
    required this.message,
    required this.severity,
    required this.receivedAt,
    this.isRead = false,
  });

  factory ReceivedAlertNotification.fromJson(Map<String, dynamic> json) {
    return ReceivedAlertNotification(
      id: json["id"] as String? ?? "",
      alertId: json["alert_id"] as String? ?? "",
      title: json["title"] as String? ?? "Emergency Alert",
      message: json["message"] as String? ?? "",
      severity: json["severity"] as String? ?? "warning",
      receivedAt: DateTime.tryParse(json["received_at"] as String? ?? "") ??
          DateTime.now().toUtc(),
      isRead: json["is_read"] as bool? ?? false,
    );
  }

  final String id;
  final String alertId;
  final String title;
  final String message;
  final String severity;
  final DateTime receivedAt;
  final bool isRead;

  ReceivedAlertNotification copyWith({
    String? id,
    String? alertId,
    String? title,
    String? message,
    String? severity,
    DateTime? receivedAt,
    bool? isRead,
  }) {
    return ReceivedAlertNotification(
      id: id ?? this.id,
      alertId: alertId ?? this.alertId,
      title: title ?? this.title,
      message: message ?? this.message,
      severity: severity ?? this.severity,
      receivedAt: receivedAt ?? this.receivedAt,
      isRead: isRead ?? this.isRead,
    );
  }

  Map<String, dynamic> toJson() {
    return {
      "id": id,
      "alert_id": alertId,
      "title": title,
      "message": message,
      "severity": severity,
      "received_at": receivedAt.toUtc().toIso8601String(),
      "is_read": isRead,
    };
  }
}
