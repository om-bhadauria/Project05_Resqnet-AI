import "dart:async";
import "dart:convert";
import "dart:io";
import "dart:typed_data";

class ApiResponse {
  const ApiResponse({required this.statusCode, required this.body});

  final int statusCode;
  final Map<String, dynamic> body;
}

class ApiBytesResponse {
  const ApiBytesResponse({
    required this.statusCode,
    required this.bytes,
    this.contentType,
  });

  final int statusCode;
  final Uint8List bytes;
  final String? contentType;
}

/// Small transport boundary so API consumers can be tested without a real
/// server. It is used only by the Live variant.
abstract class ApiTransport {
  Future<ApiResponse> getJson({
    required Uri uri,
    required Map<String, String> headers,
    required Duration timeout,
  });

  Future<ApiResponse> postJson({
    required Uri uri,
    required Map<String, String> headers,
    required Object body,
    required Duration timeout,
  });

  Future<ApiResponse> putJson({
    required Uri uri,
    required Map<String, String> headers,
    required Object body,
    required Duration timeout,
  }) {
    throw UnimplementedError("putJson is not implemented on this transport.");
  }

  /// Sends a raw binary body. Evidence uploads use this instead of multipart so
  /// the server validates the bytes directly and no parser dependency is
  /// required on either side.
  Future<ApiResponse> postBytes({
    required Uri uri,
    required Map<String, String> headers,
    required List<int> body,
    required Duration timeout,
    void Function(int sent, int total)? onProgress,
  });

  Future<ApiBytesResponse> getBytes({
    required Uri uri,
    required Map<String, String> headers,
    required Duration timeout,
  });
}

class HttpClientTransport implements ApiTransport {
  const HttpClientTransport({
    this.connectionTimeout = const Duration(seconds: 10),
  });

  final Duration connectionTimeout;

  @override
  Future<ApiResponse> getJson({
    required Uri uri,
    required Map<String, String> headers,
    required Duration timeout,
  }) {
    return _sendJson(
      method: "GET",
      uri: uri,
      headers: headers,
      timeout: timeout,
    );
  }

  @override
  Future<ApiResponse> postJson({
    required Uri uri,
    required Map<String, String> headers,
    required Object body,
    required Duration timeout,
  }) {
    return _sendJson(
      method: "POST",
      uri: uri,
      headers: headers,
      body: body,
      timeout: timeout,
    );
  }

  @override
  Future<ApiResponse> putJson({
    required Uri uri,
    required Map<String, String> headers,
    required Object body,
    required Duration timeout,
  }) {
    return _sendJson(
      method: "PUT",
      uri: uri,
      headers: headers,
      body: body,
      timeout: timeout,
    );
  }

  @override
  Future<ApiResponse> postBytes({
    required Uri uri,
    required Map<String, String> headers,
    required List<int> body,
    required Duration timeout,
    void Function(int sent, int total)? onProgress,
  }) async {
    final client = HttpClient()..connectionTimeout = connectionTimeout;
    try {
      final request = await client.postUrl(uri).timeout(timeout);
      headers.forEach(request.headers.set);
      request.contentLength = body.length;
      onProgress?.call(0, body.length);

      const chunkSize = 64 * 1024;
      for (var offset = 0; offset < body.length; offset += chunkSize) {
        final end = offset + chunkSize < body.length
            ? offset + chunkSize
            : body.length;
        request.add(body.sublist(offset, end));
        onProgress?.call(end, body.length);
        // Yield so the UI can repaint between chunks.
        await Future<void>.delayed(Duration.zero);
      }

      final response = await request.close().timeout(timeout);
      final text = await utf8.decodeStream(response).timeout(timeout);
      return _jsonResponse(response.statusCode, text);
    } finally {
      client.close(force: true);
    }
  }

  @override
  Future<ApiBytesResponse> getBytes({
    required Uri uri,
    required Map<String, String> headers,
    required Duration timeout,
  }) async {
    final client = HttpClient()..connectionTimeout = connectionTimeout;
    try {
      final request = await client.getUrl(uri).timeout(timeout);
      headers.forEach(request.headers.set);
      final response = await request.close().timeout(timeout);
      final bytes = await response
          .fold<BytesBuilder>(BytesBuilder(copy: false), (builder, chunk) {
            builder.add(chunk);
            return builder;
          })
          .timeout(timeout);
      return ApiBytesResponse(
        statusCode: response.statusCode,
        bytes: bytes.takeBytes(),
        contentType: response.headers.contentType?.mimeType,
      );
    } finally {
      client.close(force: true);
    }
  }

  Future<ApiResponse> _sendJson({
    required String method,
    required Uri uri,
    required Map<String, String> headers,
    required Duration timeout,
    Object? body,
  }) async {
    final client = HttpClient()..connectionTimeout = connectionTimeout;
    try {
      final request = method == "GET"
          ? await client.getUrl(uri).timeout(timeout)
          : await client.postUrl(uri).timeout(timeout);
      headers.forEach(request.headers.set);
      if (body != null) {
        request.write(jsonEncode(body));
      }

      final response = await request.close().timeout(timeout);
      final text = await utf8.decodeStream(response).timeout(timeout);
      return _jsonResponse(response.statusCode, text);
    } finally {
      client.close(force: true);
    }
  }

  ApiResponse _jsonResponse(int statusCode, String text) {
    if (text.trim().isEmpty) {
      return ApiResponse(statusCode: statusCode, body: const {});
    }
    final decoded = jsonDecode(text);
    if (decoded is! Map<String, dynamic>) {
      throw const FormatException("Unexpected response shape.");
    }
    return ApiResponse(statusCode: statusCode, body: decoded);
  }
}
