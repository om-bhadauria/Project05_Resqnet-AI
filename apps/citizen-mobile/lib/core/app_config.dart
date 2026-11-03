import "dart:io";

import "package:flutter/foundation.dart";

const _configuredApiBaseUrl = String.fromEnvironment("RESQNET_API_BASE_URL");

/// Android emulators reach the host machine through 10.0.2.2; the iOS
/// simulator and desktop targets can use the host loopback address.
///
/// This fallback is for local development only. Pass
/// `--dart-define=RESQNET_API_BASE_URL=...` for a physical device or any
/// non-development target. Release builds must provide an explicit URL.
String resolveApiBaseUrl() {
  final configured = _configuredApiBaseUrl.trim();
  if (configured.isNotEmpty) {
    return _trimTrailingSlashes(configured);
  }
  if (kReleaseMode) {
    throw StateError(
      "RESQNET_API_BASE_URL must be provided for release builds.",
    );
  }
  if (Platform.isAndroid) {
    return "http://10.0.2.2:8000/api/v1";
  }
  return "http://127.0.0.1:8000/api/v1";
}

String _trimTrailingSlashes(String value) {
  var normalized = value;
  while (normalized.endsWith("/")) {
    normalized = normalized.substring(0, normalized.length - 1);
  }
  return normalized;
}
