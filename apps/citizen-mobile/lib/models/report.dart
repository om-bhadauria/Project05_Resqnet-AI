enum IncidentType {
  flood("flood", "Flood"),
  urbanWaterlogging("urban_waterlogging", "Urban waterlogging");

  const IncidentType(this.apiValue, this.label);

  final String apiValue;
  final String label;

  static IncidentType? fromApiValue(String value) {
    for (final type in IncidentType.values) {
      if (type.apiValue == value) {
        return type;
      }
    }
    return null;
  }
}

enum GatewayMode { live, simulated }

class ReportDraft {
  const ReportDraft({
    required this.category,
    required this.description,
    required this.locationText,
    this.latitude,
    this.longitude,
  });

  final String category;
  final String description;
  final String locationText;
  final double? latitude;
  final double? longitude;

  bool get hasCoordinates => latitude != null && longitude != null;
}

class SubmissionResult {
  const SubmissionResult({
    required this.reference,
    required this.simulated,
    this.duplicate = false,
  });

  final String reference;
  final bool simulated;
  final bool duplicate;
}

class LoginResult {
  const LoginResult({
    required this.accessToken,
    required this.role,
    required this.email,
    required this.expiresIn,
  });

  final String accessToken;
  final String role;
  final String email;
  final int expiresIn;
}

class ReportGatewayException implements Exception {
  const ReportGatewayException(
    this.message, {
    this.statusCode,
    this.code,
    this.incidentId,
  });

  final String message;
  final int? statusCode;
  final String? code;

  /// Present when a duplicate 409 response identifies the existing report.
  final String? incidentId;

  bool get isUnauthorized => statusCode == 401;
  bool get isDuplicate => code == "duplicate_submission";

  @override
  String toString() => message;
}

/// The boundary between the reporting UI and a submission backend.
/// Live mode uses HTTP; Demo mode uses a local simulation.
abstract class ReportGateway {
  GatewayMode get mode;

  bool get requiresAuthentication;

  Future<LoginResult> login({required String email, required String password});

  Future<SubmissionResult> submit({
    required ReportDraft draft,
    String? accessToken,
  });
}
