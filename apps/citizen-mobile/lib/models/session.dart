/// A persisted citizen session. The access token is never included in
/// [toString] or any user-facing message.
class CitizenSession {
  const CitizenSession({
    required this.accessToken,
    required this.email,
    required this.role,
    required this.expiresAt,
  });

  final String accessToken;
  final String email;
  final String role;
  final DateTime expiresAt;

  bool isExpiredAt(DateTime now) => !now.isBefore(expiresAt);

  Map<String, dynamic> toJson() {
    return {
      "access_token": accessToken,
      "email": email,
      "role": role,
      "expires_at": expiresAt.toUtc().toIso8601String(),
    };
  }

  /// Returns null for malformed or non-citizen stored records instead of
  /// throwing, so a corrupt store cannot crash startup.
  static CitizenSession? fromJson(Map<String, dynamic> json) {
    final token = json["access_token"];
    final email = json["email"];
    final role = json["role"];
    final expiresAtRaw = json["expires_at"];
    if (token is! String ||
        token.trim().isEmpty ||
        email is! String ||
        email.trim().isEmpty ||
        role != "citizen" ||
        expiresAtRaw is! String) {
      return null;
    }
    final expiresAt = DateTime.tryParse(expiresAtRaw);
    if (expiresAt == null) {
      return null;
    }
    return CitizenSession(
      accessToken: token,
      email: email,
      role: role,
      expiresAt: expiresAt.toUtc(),
    );
  }

  @override
  String toString() {
    return "CitizenSession(email: $email, role: $role, expiresAt: $expiresAt)";
  }
}
