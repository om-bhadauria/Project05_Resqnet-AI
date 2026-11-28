import "dart:typed_data";

import "package:flutter_test/flutter_test.dart";
import "package:resqnet_citizen/core/api_client.dart";
import "package:resqnet_citizen/core/api_transport.dart";
import "package:resqnet_citizen/core/network_guard.dart";

class _RecordingTransport implements ApiTransport {
  int calls = 0;

  @override
  Future<ApiResponse> getJson({
    required Uri uri,
    required Map<String, String> headers,
    required Duration timeout,
  }) async {
    calls += 1;
    return const ApiResponse(statusCode: 200, body: {"data": []});
  }

  @override
  Future<ApiResponse> postJson({
    required Uri uri,
    required Map<String, String> headers,
    required Object body,
    required Duration timeout,
  }) async {
    calls += 1;
    return const ApiResponse(statusCode: 200, body: {"data": {}});
  }

  @override
  Future<ApiResponse> putJson({
    required Uri uri,
    required Map<String, String> headers,
    required Object body,
    required Duration timeout,
  }) async {
    calls += 1;
    return const ApiResponse(statusCode: 200, body: {"data": {}});
  }

  @override
  Future<ApiResponse> postBytes({
    required Uri uri,
    required Map<String, String> headers,
    required List<int> body,
    required Duration timeout,
    void Function(int sent, int total)? onProgress,
  }) async {
    calls += 1;
    return const ApiResponse(statusCode: 201, body: {"data": {}});
  }

  @override
  Future<ApiBytesResponse> getBytes({
    required Uri uri,
    required Map<String, String> headers,
    required Duration timeout,
  }) async {
    calls += 1;
    return ApiBytesResponse(
      statusCode: 200,
      bytes: Uint8List.fromList([1]),
      contentType: "image/png",
    );
  }
}

void main() {
  tearDown(NetworkGuard.exitDemoMode);

  test("Demo mode blocks a request before it reaches the transport", () async {
    NetworkGuard.enterDemoMode();
    final transport = _RecordingTransport();
    final client = ApiClient(
      apiBaseUrl: "https://example.invalid/api/v1",
      transport: transport,
    );

    await expectLater(client.getJson("/events"), throwsA(isA<StateError>()));
    await expectLater(
      client.postJson("/incidents", {"category": "flood"}),
      throwsA(isA<StateError>()),
    );
    expect(transport.calls, 0);
    expect(NetworkGuard.demoMode, isTrue);
  });

  test("Live mode leaves the transport available", () async {
    final transport = _RecordingTransport();
    final client = ApiClient(
      apiBaseUrl: "https://example.invalid/api/v1",
      transport: transport,
    );

    final response = await client.getJson("/events");
    expect(response["data"], isEmpty);
    expect(transport.calls, 1);
  });
}
