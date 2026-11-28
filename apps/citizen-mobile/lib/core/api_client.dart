import "dart:async";
import "dart:convert";
import "dart:io";
import "dart:typed_data";

import "package:resqnet_citizen/core/api_transport.dart";
import "package:resqnet_citizen/core/network_guard.dart";

/// A safe, token-free API failure.
///
/// Request URLs, headers and credentials are intentionally never included so
/// callers cannot accidentally surface them in the UI or logs.
class ApiException implements Exception {
  const ApiException(
    this.message, {
    this.statusCode,
    this.code,
    this.details = const [],
  });

  final String message;
  final int? statusCode;
  final String? code;
  final List<Map<String, dynamic>> details;

  bool get isUnauthorized => statusCode == 401;
  bool get isForbidden => statusCode == 403;
  bool get isNotFound => statusCode == 404;
  bool get isDuplicate => code == "duplicate_submission";

  /// The server's duplicate-submission handler puts the existing incident id
  /// in the error details. This is the only detail the client needs.
  String? get duplicateIncidentId {
    if (code != "duplicate_submission") {
      return null;
    }
    for (final detail in details) {
      if (detail["field"] == "incident_id") {
        final value = detail["reason"];
        if (value is String && value.trim().isNotEmpty) {
          return value.trim();
        }
      }
    }
    return null;
  }

  @override
  String toString() => message;
}

/// Centralized JSON client for the RESQNET API.
///
/// It owns request construction, timeouts, error-envelope parsing and safe
/// network-error messages. It never logs tokens or response bodies.
class ApiClient {
  ApiClient({
    required String apiBaseUrl,
    ApiTransport? transport,
    this.timeout = const Duration(seconds: 15),
  }) : _apiBaseUrl = _trimTrailingSlashes(apiBaseUrl),
       _transport = transport ?? const HttpClientTransport();

  final String _apiBaseUrl;
  final ApiTransport _transport;
  final Duration timeout;

  Future<Map<String, dynamic>> getJson(
    String path, {
    String? accessToken,
  }) {
    return _send(method: "GET", path: path, accessToken: accessToken);
  }

  Future<Map<String, dynamic>> postJson(
    String path,
    Map<String, dynamic> body, {
    String? accessToken,
  }) {
    return _send(
      method: "POST",
      path: path,
      body: body,
      accessToken: accessToken,
    );
  }

  Future<Map<String, dynamic>> putJson(
    String path,
    Map<String, dynamic> body, {
    String? accessToken,
  }) {
    return _send(
      method: "PUT",
      path: path,
      body: body,
      accessToken: accessToken,
    );
  }

  /// Uploads raw bytes with an explicit media type. The caller must have
  /// validated the bytes; the server validates them again.
  Future<Map<String, dynamic>> postBytes(
    String path,
    List<int> bytes, {
    required String contentType,
    required String accessToken,
    void Function(int sent, int total)? onProgress,
  }) async {
    NetworkGuard.assertNetworkAllowed();
    final uri = Uri.parse("$_apiBaseUrl$path");
    final headers = <String, String>{
      HttpHeaders.acceptHeader: "application/json",
      HttpHeaders.contentTypeHeader: contentType,
      HttpHeaders.authorizationHeader: "Bearer $accessToken",
    };

    late final ApiResponse response;
    try {
      response = await _transport.postBytes(
        uri: uri,
        headers: headers,
        body: bytes,
        timeout: timeout,
        onProgress: onProgress,
      );
    } on TimeoutException {
      throw const ApiException(
        "The RESQNET API did not respond in time. Check the connection and try again.",
      );
    } on SocketException {
      throw const ApiException(
        "Unable to reach the RESQNET API. Check the connection and server address.",
      );
    } on IOException {
      throw const ApiException("The RESQNET API connection failed.");
    } on FormatException {
      throw const ApiException(
        "The RESQNET API returned an unexpected response.",
      );
    }

    if (response.statusCode < HttpStatus.ok ||
        response.statusCode >= HttpStatus.multipleChoices) {
      throw _errorFrom(response);
    }
    return response.body;
  }

  /// Fetches binary content with the caller's bearer token.
  Future<Uint8List> getBytes(
    String path, {
    required String accessToken,
  }) async {
    NetworkGuard.assertNetworkAllowed();
    final uri = Uri.parse("$_apiBaseUrl$path");
    final headers = <String, String>{
      HttpHeaders.acceptHeader: "*/*",
      HttpHeaders.authorizationHeader: "Bearer $accessToken",
    };

    late final ApiBytesResponse response;
    try {
      response = await _transport.getBytes(
        uri: uri,
        headers: headers,
        timeout: timeout,
      );
    } on TimeoutException {
      throw const ApiException(
        "The RESQNET API did not respond in time. Check the connection and try again.",
      );
    } on SocketException {
      throw const ApiException(
        "Unable to reach the RESQNET API. Check the connection and server address.",
      );
    } on IOException {
      throw const ApiException("The RESQNET API connection failed.");
    }

    if (response.statusCode < HttpStatus.ok ||
        response.statusCode >= HttpStatus.multipleChoices) {
      throw _errorFromBytes(response);
    }
    if (response.bytes.isEmpty) {
      throw const ApiException(
        "The RESQNET API returned an empty evidence file.",
      );
    }
    return response.bytes;
  }

  ApiException _errorFromBytes(ApiBytesResponse response) {
    var body = const <String, dynamic>{};
    try {
      final decoded = jsonDecode(utf8.decode(response.bytes));
      if (decoded is Map<String, dynamic>) {
        body = decoded;
      }
    } on FormatException {
      // Non-JSON error bodies fall back to the status message.
    }
    return _errorFrom(
      ApiResponse(statusCode: response.statusCode, body: body),
    );
  }

  Future<Map<String, dynamic>> _send({
    required String method,
    required String path,
    Object? body,
    String? accessToken,
  }) async {
    NetworkGuard.assertNetworkAllowed();
    final uri = Uri.parse("$_apiBaseUrl$path");
    final headers = <String, String>{
      HttpHeaders.acceptHeader: "application/json",
      if (body != null) HttpHeaders.contentTypeHeader: "application/json",
      if (accessToken != null && accessToken.isNotEmpty)
        HttpHeaders.authorizationHeader: "Bearer $accessToken",
    };

    late final ApiResponse response;
    try {
      if (method == "GET") {
        response = await _transport.getJson(
          uri: uri,
          headers: headers,
          timeout: timeout,
        );
      } else if (method == "PUT") {
        response = await _transport.putJson(
          uri: uri,
          headers: headers,
          body: body!,
          timeout: timeout,
        );
      } else {
        response = await _transport.postJson(
          uri: uri,
          headers: headers,
          body: body!,
          timeout: timeout,
        );
      }
    } on TimeoutException {
      throw const ApiException(
        "The RESQNET API did not respond in time. Check the connection and try again.",
      );
    } on SocketException {
      throw const ApiException(
        "Unable to reach the RESQNET API. Check the connection and server address.",
      );
    } on HttpException {
      throw const ApiException("The RESQNET API connection failed.");
    } on IOException {
      throw const ApiException("The RESQNET API connection failed.");
    } on FormatException {
      throw const ApiException("The RESQNET API returned an unexpected response.");
    }

    if (response.statusCode < HttpStatus.ok ||
        response.statusCode >= HttpStatus.multipleChoices) {
      throw _errorFrom(response);
    }
    return response.body;
  }

  ApiException _errorFrom(ApiResponse response) {
    final error = response.body["error"];
    String? code;
    String? message;
    var details = <Map<String, dynamic>>[];

    if (error is Map<String, dynamic>) {
      final rawCode = error["code"];
      if (rawCode is String && rawCode.trim().isNotEmpty) {
        code = rawCode.trim();
      }
      final rawMessage = error["message"];
      if (rawMessage is String && rawMessage.trim().isNotEmpty) {
        message = rawMessage.trim();
      }
      final rawDetails = error["details"];
      if (rawDetails is List) {
        details = rawDetails.whereType<Map<String, dynamic>>().toList();
      }
    }

    return ApiException(
      message ?? _fallbackMessage(response.statusCode),
      statusCode: response.statusCode,
      code: code,
      details: details,
    );
  }

  String _fallbackMessage(int statusCode) {
    switch (statusCode) {
      case HttpStatus.badRequest:
        return "The request was not accepted.";
      case HttpStatus.unauthorized:
        return "Authentication is required or the session has expired.";
      case HttpStatus.forbidden:
        return "This action is not permitted.";
      case HttpStatus.notFound:
        return "The requested record was not found.";
      case HttpStatus.tooManyRequests:
        return "Too many requests. Try again shortly.";
      default:
        return "The RESQNET API rejected the request.";
    }
  }
}

String _trimTrailingSlashes(String value) {
  var normalized = value;
  while (normalized.endsWith("/")) {
    normalized = normalized.substring(0, normalized.length - 1);
  }
  return normalized;
}
