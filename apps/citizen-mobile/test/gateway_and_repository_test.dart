import "dart:async";
import "dart:typed_data";

import "package:flutter_test/flutter_test.dart";
import "package:resqnet_citizen/core/api_client.dart";
import "package:resqnet_citizen/core/api_transport.dart";
import "package:resqnet_citizen/demo_app.dart";
import "package:resqnet_citizen/models/report.dart";
import "package:resqnet_citizen/services/event_repository.dart";
import "package:resqnet_citizen/services/http_report_gateway.dart";
import "package:resqnet_citizen/services/incident_repository.dart";
import "package:resqnet_citizen/services/simulated_report_gateway.dart";

import "support/fakes.dart";

class _RecordingTransport implements ApiTransport {
  final List<Uri> uris = [];
  final List<String> methods = [];
  final List<Map<String, String>> headers = [];
  final List<Object?> bodies = [];

  ApiResponse response = const ApiResponse(statusCode: 200, body: {});
  ApiBytesResponse bytesResponse = ApiBytesResponse(
    statusCode: 200,
    bytes: Uint8List.fromList([1, 2, 3]),
    contentType: "image/png",
  );
  Object? error;

  Future<ApiResponse> _record({
    required String method,
    required Uri uri,
    required Map<String, String> requestHeaders,
    required Object? body,
  }) async {
    methods.add(method);
    uris.add(uri);
    headers.add(Map<String, String>.from(requestHeaders));
    bodies.add(body);
    final failure = error;
    if (failure != null) {
      throw failure;
    }
    return response;
  }

  @override
  Future<ApiResponse> getJson({
    required Uri uri,
    required Map<String, String> headers,
    required Duration timeout,
  }) {
    return _record(
      method: "GET",
      uri: uri,
      requestHeaders: headers,
      body: null,
    );
  }

  @override
  Future<ApiResponse> postJson({
    required Uri uri,
    required Map<String, String> headers,
    required Object body,
    required Duration timeout,
  }) {
    return _record(
      method: "POST",
      uri: uri,
      requestHeaders: headers,
      body: body,
    );
  }

  @override
  Future<ApiResponse> putJson({
    required Uri uri,
    required Map<String, String> headers,
    required Object body,
    required Duration timeout,
  }) {
    return _record(
      method: "PUT",
      uri: uri,
      requestHeaders: headers,
      body: body,
    );
  }

  @override
  Future<ApiResponse> postBytes({
    required Uri uri,
    required Map<String, String> headers,
    required List<int> body,
    required Duration timeout,
    void Function(int sent, int total)? onProgress,
  }) {
    onProgress?.call(body.length, body.length);
    return _record(
      method: "POST_BYTES",
      uri: uri,
      requestHeaders: headers,
      body: body,
    );
  }

  @override
  Future<ApiBytesResponse> getBytes({
    required Uri uri,
    required Map<String, String> headers,
    required Duration timeout,
  }) async {
    methods.add("GET_BYTES");
    uris.add(uri);
    this.headers.add(Map<String, String>.from(headers));
    bodies.add(null);
    final failure = error;
    if (failure != null) {
      throw failure;
    }
    return bytesResponse;
  }
}

const _loginBody = {
  "data": {
    "access_token": "signed-token",
    "expires_in": 3600,
    "user": {"email": "citizen@example.test", "role": "citizen"},
  },
};

void main() {
  group("HttpReportGateway", () {
    test("posts credentials to /auth/login and parses the session", () async {
      final transport = _RecordingTransport()
        ..response = const ApiResponse(statusCode: 200, body: _loginBody);
      final gateway = HttpReportGateway(
        apiBaseUrl: "http://10.0.2.2:8000/api/v1/",
        transport: transport,
      );

      final result = await gateway.login(
        email: "citizen@example.test",
        password: "correct-horse-battery",
      );

      expect(gateway.mode, GatewayMode.live);
      expect(gateway.requiresAuthentication, isTrue);
      expect(transport.methods.single, "POST");
      expect(
        transport.uris.single.toString(),
        "http://10.0.2.2:8000/api/v1/auth/login",
      );
      expect(transport.bodies.single, {
        "email": "citizen@example.test",
        "password": "correct-horse-battery",
      });
      expect(result.accessToken, "signed-token");
      expect(result.role, "citizen");
      expect(result.email, "citizen@example.test");
      expect(result.expiresIn, 3600);
    });

    test("maps invalid credentials to a safe message", () async {
      final transport = _RecordingTransport()
        ..response = const ApiResponse(
          statusCode: 401,
          body: {
            "error": {"code": "invalid_credentials", "message": "Bad login."},
          },
        );
      final gateway = HttpReportGateway(
        apiBaseUrl: "http://127.0.0.1:8000/api/v1",
        transport: transport,
      );

      try {
        await gateway.login(email: "a@b.test", password: "password-1234");
        fail("expected ReportGatewayException");
      } on ReportGatewayException catch (error) {
        expect(error.message, "Email or password was not accepted.");
        expect(error.statusCode, 401);
      }
    });

    test("submits the validated payload with a bearer token", () async {
      final transport = _RecordingTransport()
        ..response = const ApiResponse(
          statusCode: 201,
          body: {
            "data": {"id": "incident-123"},
          },
        );
      final gateway = HttpReportGateway(
        apiBaseUrl: "http://10.0.2.2:8000/api/v1",
        transport: transport,
      );

      final result = await gateway.submit(
        draft: const ReportDraft(
          category: "urban_waterlogging",
          description: "Floodwater above the kerb near the underpass.",
          locationText: "Central Underpass",
          latitude: 12.9716,
          longitude: 77.5946,
        ),
        accessToken: "signed-token",
      );

      expect(
        transport.uris.single.toString(),
        "http://10.0.2.2:8000/api/v1/incidents",
      );
      expect(transport.headers.single["authorization"], "Bearer signed-token");
      expect(transport.headers.single["content-type"], "application/json");
      expect(transport.bodies.single, {
        "category": "urban_waterlogging",
        "description": "Floodwater above the kerb near the underpass.",
        "location_text": "Central Underpass",
        "latitude": 12.9716,
        "longitude": 77.5946,
      });
      expect(result.reference, "incident-123");
      expect(result.simulated, isFalse);
    });

    test("omits empty optional fields from the payload", () async {
      final transport = _RecordingTransport()
        ..response = const ApiResponse(
          statusCode: 201,
          body: {
            "data": {"id": "incident-456"},
          },
        );
      final gateway = HttpReportGateway(
        apiBaseUrl: "http://127.0.0.1:8000/api/v1",
        transport: transport,
      );

      await gateway.submit(
        draft: const ReportDraft(
          category: "flood",
          description: "River water is crossing the access road.",
          locationText: "",
        ),
        accessToken: "signed-token",
      );

      expect(transport.bodies.single, {
        "category": "flood",
        "description": "River water is crossing the access road.",
      });
    });

    test("preserves the existing incident id from a duplicate 409", () async {
      final transport = _RecordingTransport()
        ..response = const ApiResponse(
          statusCode: 409,
          body: {
            "error": {
              "code": "duplicate_submission",
              "message": "A matching report already exists.",
              "details": [
                {
                  "field": "incident_id",
                  "reason": "incident-existing-42",
                },
              ],
            },
          },
        );
      final gateway = HttpReportGateway(
        apiBaseUrl: "http://127.0.0.1:8000/api/v1",
        transport: transport,
      );

      try {
        await gateway.submit(
          draft: const ReportDraft(
            category: "flood",
            description: "River water is crossing the access road.",
            locationText: "",
          ),
          accessToken: "signed-token",
        );
        fail("expected ReportGatewayException");
      } on ReportGatewayException catch (error) {
        expect(error.isDuplicate, isTrue);
        expect(error.incidentId, "incident-existing-42");
        expect(error.statusCode, 409);
      }
    });

    test("refuses to submit without a token", () async {
      final transport = _RecordingTransport();
      final gateway = HttpReportGateway(
        apiBaseUrl: "http://127.0.0.1:8000/api/v1",
        transport: transport,
      );

      await expectLater(
        gateway.submit(
          draft: const ReportDraft(
            category: "flood",
            description: "River water is crossing the access road.",
            locationText: "",
          ),
        ),
        throwsA(isA<ReportGatewayException>()),
      );
      expect(transport.uris, isEmpty);
    });

    test("refuses a one-sided coordinate pair", () async {
      final transport = _RecordingTransport();
      final gateway = HttpReportGateway(
        apiBaseUrl: "http://127.0.0.1:8000/api/v1",
        transport: transport,
      );

      await expectLater(
        gateway.submit(
          draft: const ReportDraft(
            category: "flood",
            description: "River water is crossing the access road.",
            locationText: "",
            latitude: 12.9,
          ),
          accessToken: "signed-token",
        ),
        throwsA(isA<ReportGatewayException>()),
      );
      expect(transport.uris, isEmpty);
    });

    test("surfaces safe API error messages", () async {
      final transport = _RecordingTransport()
        ..response = const ApiResponse(
          statusCode: 401,
          body: {
            "error": {"message": "Invalid or expired token."},
          },
        );
      final gateway = HttpReportGateway(
        apiBaseUrl: "http://127.0.0.1:8000/api/v1",
        transport: transport,
      );

      try {
        await gateway.submit(
          draft: const ReportDraft(
            category: "flood",
            description: "River water is crossing the access road.",
            locationText: "",
          ),
          accessToken: "expired-token",
        );
        fail("expected ReportGatewayException");
      } on ReportGatewayException catch (error) {
        expect(error.statusCode, 401);
        expect(error.isUnauthorized, isTrue);
        expect(error.message, "Invalid or expired token.");
      }
    });

    test("maps transport timeouts to a readable message", () async {
      final transport = _RecordingTransport()..error = TimeoutException("slow");
      final gateway = HttpReportGateway(
        apiBaseUrl: "http://127.0.0.1:8000/api/v1",
        transport: transport,
      );

      try {
        await gateway.login(email: "a@b.test", password: "password-1234");
        fail("expected ReportGatewayException");
      } on ReportGatewayException catch (error) {
        expect(error.message, contains("did not respond in time"));
      }
    });

    test("rejects an unexpected submission response", () async {
      final transport = _RecordingTransport()
        ..response = const ApiResponse(statusCode: 200, body: {"data": {}});
      final gateway = HttpReportGateway(
        apiBaseUrl: "http://127.0.0.1:8000/api/v1",
        transport: transport,
      );

      await expectLater(
        gateway.submit(
          draft: const ReportDraft(
            category: "flood",
            description: "River water is crossing the access road.",
            locationText: "",
          ),
          accessToken: "signed-token",
        ),
        throwsA(isA<ReportGatewayException>()),
      );
    });
  });

  group("ApiClient", () {
    test("performs a GET with the bearer token", () async {
      final transport = _RecordingTransport()
        ..response = const ApiResponse(
          statusCode: 200,
          body: {
            "data": [],
            "meta": {"total": 0},
          },
        );
      final client = ApiClient(
        apiBaseUrl: "http://127.0.0.1:8000/api/v1",
        transport: transport,
      );

      final decoded = await client.getJson(
        "/events?limit=20&offset=0",
        accessToken: "token",
      );

      expect(decoded["meta"], {"total": 0});
      expect(transport.methods.single, "GET");
      expect(
        transport.uris.single.toString(),
        "http://127.0.0.1:8000/api/v1/events?limit=20&offset=0",
      );
      expect(transport.headers.single["authorization"], "Bearer token");
      expect(transport.headers.single["accept"], "application/json");
    });

    test("parses the error envelope and duplicate details", () async {
      final transport = _RecordingTransport()
        ..response = const ApiResponse(
          statusCode: 409,
          body: {
            "error": {
              "code": "duplicate_submission",
              "message": "Duplicate.",
              "details": [
                {"field": "incident_id", "reason": "incident-9"},
              ],
            },
          },
        );
      final client = ApiClient(
        apiBaseUrl: "http://127.0.0.1:8000/api/v1",
        transport: transport,
      );

      try {
        await client.postJson("/incidents", {"category": "flood"});
        fail("expected ApiException");
      } on ApiException catch (error) {
        expect(error.statusCode, 409);
        expect(error.code, "duplicate_submission");
        expect(error.duplicateIncidentId, "incident-9");
      }
    });
  });

  group("HTTP read repositories", () {
    test("loads events with limit, offset and total", () async {
      final transport = _RecordingTransport()
        ..response = ApiResponse(
          statusCode: 200,
          body: {
            "data": [sampleEventJson()],
            "meta": {"total": 7},
          },
        );
      final repository = HttpEventRepository(
        ApiClient(
          apiBaseUrl: "http://127.0.0.1:8000/api/v1/",
          transport: transport,
        ),
      );

      final page = await repository.fetchEvents(limit: 20, offset: 5);

      expect(
        transport.uris.single.toString(),
        "http://127.0.0.1:8000/api/v1/events?limit=20&offset=5",
      );
      expect(transport.methods.single, "GET");
      expect(page.items.single.title, "Severe flooding in Central District");
      expect(page.total, 7);
      expect(page.hasMore, isTrue);
    });

    test("reports an unexpected event feed shape", () async {
      final transport = _RecordingTransport()
        ..response = const ApiResponse(
          statusCode: 200,
          body: {"data": {}},
        );
      final repository = HttpEventRepository(
        ApiClient(
          apiBaseUrl: "http://127.0.0.1:8000/api/v1",
          transport: transport,
        ),
      );

      await expectLater(
        repository.fetchEvents(),
        throwsA(isA<ApiException>()),
      );
    });

    test("loads the public incident feed", () async {
      final transport = _RecordingTransport()
        ..response = ApiResponse(
          statusCode: 200,
          body: {
            "data": [sampleIncidentJson()],
          },
        );
      final repository = HttpIncidentReadRepository(
        ApiClient(
          apiBaseUrl: "http://127.0.0.1:8000/api/v1",
          transport: transport,
        ),
      );

      final incidents = await repository.fetchPublicIncidents();

      expect(transport.uris.single.toString(), endsWith("/incidents"));
      expect(incidents.single.id, "incident-1");
      expect(incidents.single.summary, contains("public underpass"));
      expect(incidents.single.precisionMeters, 1100);
      expect(incidents.single.isDemo, isFalse);
    });

    test("loads a single public incident by encoded id", () async {
      final transport = _RecordingTransport()
        ..response = ApiResponse(
          statusCode: 200,
          body: {
            "data": sampleIncidentJson(id: "incident-77"),
          },
        );
      final repository = HttpIncidentReadRepository(
        ApiClient(
          apiBaseUrl: "http://127.0.0.1:8000/api/v1",
          transport: transport,
        ),
      );

      final incident = await repository.fetchPublicIncident("incident 77");

      expect(
        transport.uris.single.toString(),
        "http://127.0.0.1:8000/api/v1/incidents/incident%2077",
      );
      expect(incident.id, "incident-77");
    });

    test("surfaces a missing public record as a 404", () async {
      final transport = _RecordingTransport()
        ..response = const ApiResponse(
          statusCode: 404,
          body: {
            "error": {"message": "Not found."},
          },
        );
      final repository = HttpIncidentReadRepository(
        ApiClient(
          apiBaseUrl: "http://127.0.0.1:8000/api/v1",
          transport: transport,
        ),
      );

      try {
        await repository.fetchPublicIncident("missing");
        fail("expected ApiException");
      } on ApiException catch (error) {
        expect(error.isNotFound, isTrue);
      }
    });
  });

  group("SimulatedReportGateway", () {
    test("is local-only and needs no authentication", () {
      final gateway = SimulatedReportGateway();

      expect(gateway.mode, GatewayMode.simulated);
      expect(gateway.requiresAuthentication, isFalse);
    });

    test("returns deterministic DEMO references", () async {
      final gateway = SimulatedReportGateway();

      final first = await gateway.submit(
        draft: const ReportDraft(
          category: "flood",
          description: "Demonstration description for the simulation.",
          locationText: "",
        ),
      );
      final second = await gateway.submit(
        draft: const ReportDraft(
          category: "urban_waterlogging",
          description: "Demonstration description for the simulation.",
          locationText: "",
        ),
      );

      expect(first.simulated, isTrue);
      expect(first.reference, "DEMO-0001");
      expect(second.reference, "DEMO-0002");
    });

    test("does not offer sign-in", () async {
      final gateway = SimulatedReportGateway();

      await expectLater(
        gateway.login(email: "a@b.test", password: "password-1234"),
        throwsA(isA<ReportGatewayException>()),
      );
    });
  });

  test("the Demo entrypoint never constructs the Live HTTP gateway", () {
    final gateway = createDemoGateway();

    expect(gateway, isA<SimulatedReportGateway>());
    expect(gateway, isNot(isA<HttpReportGateway>()));
    expect(gateway.requiresAuthentication, isFalse);
  });
}
