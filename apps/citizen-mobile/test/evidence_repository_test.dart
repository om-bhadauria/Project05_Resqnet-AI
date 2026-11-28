import "dart:typed_data";

import "package:flutter_test/flutter_test.dart";
import "package:resqnet_citizen/core/api_client.dart";
import "package:resqnet_citizen/core/api_transport.dart";
import "package:resqnet_citizen/models/captured_evidence.dart";
import "package:resqnet_citizen/models/incident_evidence.dart";
import "package:resqnet_citizen/services/incident_evidence_repository.dart";

import "support/fakes.dart";

class _EvidenceTransport implements ApiTransport {
  final List<String> methods = [];
  final List<Uri> uris = [];
  final List<Map<String, String>> headers = [];
  final List<Object?> bodies = [];
  final List<ApiResponse> jsonResponses = [];
  final List<(int, int)> progress = [];

  ApiResponse postBytesResponse = const ApiResponse(
    statusCode: 201,
    body: {},
  );
  ApiBytesResponse getBytesResponse = ApiBytesResponse(
    statusCode: 200,
    bytes: Uint8List(0),
    contentType: "image/png",
  );

  @override
  Future<ApiResponse> getJson({
    required Uri uri,
    required Map<String, String> headers,
    required Duration timeout,
  }) async {
    methods.add("GET");
    uris.add(uri);
    this.headers.add(Map<String, String>.from(headers));
    bodies.add(null);
    if (jsonResponses.isEmpty) {
      throw StateError("No JSON response was queued for this request.");
    }
    return jsonResponses.removeAt(0);
  }

  @override
  Future<ApiResponse> postJson({
    required Uri uri,
    required Map<String, String> headers,
    required Object body,
    required Duration timeout,
  }) {
    throw StateError("Evidence upload never uses postJson.");
  }

  @override
  Future<ApiResponse> putJson({
    required Uri uri,
    required Map<String, String> headers,
    required Object body,
    required Duration timeout,
  }) {
    throw StateError("Evidence upload never uses putJson.");
  }

  @override
  Future<ApiResponse> postBytes({
    required Uri uri,
    required Map<String, String> headers,
    required List<int> body,
    required Duration timeout,
    void Function(int sent, int total)? onProgress,
  }) async {
    methods.add("POST_BYTES");
    uris.add(uri);
    this.headers.add(Map<String, String>.from(headers));
    bodies.add(body);
    onProgress?.call(0, body.length);
    onProgress?.call(body.length, body.length);
    progress.add((body.length, body.length));
    return postBytesResponse;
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
    return getBytesResponse;
  }
}

Map<String, dynamic> _evidenceJson({
  String id = "evidence-1",
  String incidentId = "incident-1",
  String mediaType = "image/png",
  int byteSize = 68,
}) {
  return {
    "id": id,
    "incident_id": incidentId,
    "media_type": mediaType,
    "byte_size": byteSize,
    "uploaded_at": "2026-11-02T12:00:00Z",
    "content_url":
        "/api/v1/incidents/$incidentId/evidence/$id/content",
  };
}

HttpIncidentEvidenceRepository _repository(_EvidenceTransport transport) {
  return HttpIncidentEvidenceRepository(
    ApiClient(
      apiBaseUrl: "http://127.0.0.1:8000/api/v1",
      transport: transport,
    ),
  );
}

void main() {
  group("HttpIncidentEvidenceRepository", () {
    test("uploads raw bytes to the incident with the bearer token", () async {
      final transport = _EvidenceTransport()
        ..postBytesResponse = ApiResponse(
          statusCode: 201,
          body: {"data": _evidenceJson()},
        );
      final repository = _repository(transport);

      final result = await repository.uploadEvidence(
        incidentId: "incident-1",
        accessToken: "token",
        bytes: samplePngBytes,
        contentType: "image/png",
      );

      expect(transport.methods, ["POST_BYTES"]);
      expect(
        transport.uris.single.toString(),
        "http://127.0.0.1:8000/api/v1/incidents/incident-1/evidence",
      );
      expect(transport.headers.single["authorization"], "Bearer token");
      expect(transport.headers.single["content-type"], "image/png");
      expect(transport.bodies.single, samplePngBytes);
      expect(
        transport.progress.single,
        (samplePngBytes.length, samplePngBytes.length),
      );
      expect(result.id, "evidence-1");
      expect(result.incidentId, "incident-1");
      expect(result.mediaType, "image/png");
      expect(result.byteSize, 68);
    });

    test("treats an existing evidence 409 as the same completed upload", () async {
      final transport = _EvidenceTransport()
        ..postBytesResponse = const ApiResponse(
          statusCode: 409,
          body: {
            "error": {
              "code": "evidence_exists",
              "message": "Evidence already exists for this incident.",
            },
          },
        )
        ..jsonResponses.add(
          ApiResponse(
            statusCode: 200,
            body: {
              "data": [_evidenceJson()],
            },
          ),
        );
      final repository = _repository(transport);

      final result = await repository.uploadEvidence(
        incidentId: "incident-1",
        accessToken: "token",
        bytes: samplePngBytes,
        contentType: "image/png",
      );

      expect(transport.methods, ["POST_BYTES", "GET"]);
      expect(
        transport.uris.last.toString(),
        "http://127.0.0.1:8000/api/v1/incidents/incident-1/evidence",
      );
      expect(transport.headers.last["authorization"], "Bearer token");
      expect(result.id, "evidence-1");
    });

    test("keeps an evidence_exists failure when nothing can be fetched", () async {
      final transport = _EvidenceTransport()
        ..postBytesResponse = const ApiResponse(
          statusCode: 409,
          body: {
            "error": {"code": "evidence_exists", "message": "Already stored."},
          },
        )
        ..jsonResponses.add(
          const ApiResponse(statusCode: 200, body: {"data": []}),
        );
      final repository = _repository(transport);

      try {
        await repository.uploadEvidence(
          incidentId: "incident-1",
          accessToken: "token",
          bytes: samplePngBytes,
          contentType: "image/png",
        );
        fail("expected ApiException");
      } on ApiException catch (error) {
        expect(error.code, "evidence_exists");
        expect(error.statusCode, 409);
      }
    });

    test("returns null when the incident has no evidence", () async {
      final transport = _EvidenceTransport()
        ..jsonResponses.add(
          const ApiResponse(statusCode: 200, body: {"data": []}),
        );
      final repository = _repository(transport);

      final result = await repository.fetchEvidence(
        incidentId: "incident-1",
        accessToken: "token",
      );

      expect(result, isNull);
      expect(transport.methods, ["GET"]);
    });

    test("rejects malformed evidence metadata", () async {
      final transport = _EvidenceTransport()
        ..jsonResponses.add(
          const ApiResponse(
            statusCode: 200,
            body: {
              "data": [
                {"id": "evidence-1", "incident_id": "incident-1"},
              ],
            },
          ),
        );
      final repository = _repository(transport);

      await expectLater(
        repository.fetchEvidence(
          incidentId: "incident-1",
          accessToken: "token",
        ),
        throwsA(isA<ApiException>()),
      );
    });

    test("fetches evidence bytes through the authenticated content route", () async {
      final transport = _EvidenceTransport()
        ..getBytesResponse = ApiBytesResponse(
          statusCode: 200,
          bytes: samplePngBytes,
          contentType: "image/png",
        );
      final repository = _repository(transport);

      final bytes = await repository.fetchEvidenceContent(
        incidentId: "incident-1",
        evidenceId: "evidence-1",
        accessToken: "token",
      );

      expect(bytes, samplePngBytes);
      expect(transport.methods, ["GET_BYTES"]);
      expect(
        transport.uris.single.toString(),
        "http://127.0.0.1:8000/api/v1/incidents/incident-1/evidence/evidence-1/content",
      );
      expect(transport.headers.single["authorization"], "Bearer token");
    });

    test("rejects an empty evidence file", () async {
      final transport = _EvidenceTransport()
        ..getBytesResponse = ApiBytesResponse(
          statusCode: 200,
          bytes: Uint8List(0),
          contentType: "image/png",
        );
      final repository = _repository(transport);

      await expectLater(
        repository.fetchEvidenceContent(
          incidentId: "incident-1",
          evidenceId: "evidence-1",
          accessToken: "token",
        ),
        throwsA(isA<ApiException>()),
      );
    });

    test("surfaces an unauthorized upload without exposing request data", () async {
      final transport = _EvidenceTransport()
        ..postBytesResponse = const ApiResponse(
          statusCode: 401,
          body: {
            "error": {
              "code": "unauthorized",
              "message": "Authentication is required.",
            },
          },
        );
      final repository = _repository(transport);

      try {
        await repository.uploadEvidence(
          incidentId: "incident-1",
          accessToken: "expired",
          bytes: samplePngBytes,
          contentType: "image/png",
        );
        fail("expected ApiException");
      } on ApiException catch (error) {
        expect(error.statusCode, 401);
        expect(error.isUnauthorized, isTrue);
        expect(error.message, "Authentication is required.");
      }
    });
  });

  group("Evidence models", () {
    test("detects JPEG and PNG from leading bytes only", () {
      expect(
        detectEvidenceMediaType([0xFF, 0xD8, 0xFF, 0xE0]),
        EvidenceMediaType.jpeg,
      );
      expect(
        detectEvidenceMediaType(samplePngBytes),
        EvidenceMediaType.png,
      );
      expect(
        detectEvidenceMediaType([0x47, 0x49, 0x46, 0x38]),
        isNull,
      );
      expect(detectEvidenceMediaType([0x89, 0x50]), isNull);
    });

    test("copies captured bytes instead of retaining the caller buffer", () {
      final source = Uint8List.fromList(samplePngBytes);
      final captured = CapturedEvidence(
        bytes: source,
        mediaType: EvidenceMediaType.png,
        capturedAt: testNow,
      );
      source[0] = 0x00;

      expect(captured.bytes, samplePngBytes);
      expect(captured.byteSize, samplePngBytes.length);
    });

    test("parses a valid evidence record and rejects unsafe values", () {
      final evidence = IncidentEvidence.fromJson(_evidenceJson());
      expect(evidence.id, "evidence-1");
      expect(evidence.typeLabel, "PNG");
      expect(evidence.uploadedAt.isUtc, isTrue);

      expect(
        () => IncidentEvidence.fromJson(_evidenceJson(mediaType: "image/gif")),
        throwsFormatException,
      );
      expect(
        () => IncidentEvidence.fromJson(_evidenceJson(byteSize: 0)),
        throwsFormatException,
      );
      expect(
        () => IncidentEvidence.fromJson(
          _evidenceJson()..remove("uploaded_at"),
        ),
        throwsFormatException,
      );
    });
  });
}
