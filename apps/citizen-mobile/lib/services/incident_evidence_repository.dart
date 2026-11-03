import "dart:typed_data";

import "package:resqnet_citizen/core/api_client.dart";
import "package:resqnet_citizen/models/incident_evidence.dart";

/// Authorized evidence access for the signed-in citizen's own reports.
///
/// The repository never uses a public URL. Both metadata and bytes are read
/// through routes that re-check the bearer token and ownership on the server.
abstract class IncidentEvidenceRepository {
  Future<IncidentEvidence?> fetchEvidence({
    required String incidentId,
    required String accessToken,
  });

  Future<IncidentEvidence> uploadEvidence({
    required String incidentId,
    required String accessToken,
    required List<int> bytes,
    required String contentType,
    void Function(int sent, int total)? onProgress,
  });

  Future<Uint8List> fetchEvidenceContent({
    required String incidentId,
    required String evidenceId,
    required String accessToken,
  });
}

class HttpIncidentEvidenceRepository implements IncidentEvidenceRepository {
  HttpIncidentEvidenceRepository(this._client);

  final ApiClient _client;

  @override
  Future<IncidentEvidence?> fetchEvidence({
    required String incidentId,
    required String accessToken,
  }) async {
    final id = Uri.encodeComponent(incidentId.trim());
    final decoded = await _client.getJson(
      "/incidents/$id/evidence",
      accessToken: accessToken,
    );
    final data = decoded["data"];
    if (data is! List) {
      throw const ApiException(
        "The evidence response was not in the expected format.",
      );
    }
    for (final record in data) {
      if (record is Map<String, dynamic>) {
        return _parse(record);
      }
    }
    return null;
  }

  @override
  Future<IncidentEvidence> uploadEvidence({
    required String incidentId,
    required String accessToken,
    required List<int> bytes,
    required String contentType,
    void Function(int sent, int total)? onProgress,
  }) async {
    final id = Uri.encodeComponent(incidentId.trim());
    try {
      final decoded = await _client.postBytes(
        "/incidents/$id/evidence",
        bytes,
        contentType: contentType,
        accessToken: accessToken,
        onProgress: onProgress,
      );
      final data = decoded["data"];
      if (data is! Map<String, dynamic>) {
        throw const ApiException(
          "The evidence upload response was not in the expected format.",
        );
      }
      return _parse(data);
    } on ApiException catch (error) {
      // A retry after an interrupted confirmation may find the server already
      // stored the same one-per-incident photo. Treat that as the same result
      // instead of showing a misleading failure.
      if (error.code == "evidence_exists") {
        final existing = await fetchEvidence(
          incidentId: incidentId,
          accessToken: accessToken,
        );
        if (existing != null) {
          return existing;
        }
      }
      rethrow;
    }
  }

  @override
  Future<Uint8List> fetchEvidenceContent({
    required String incidentId,
    required String evidenceId,
    required String accessToken,
  }) {
    final incident = Uri.encodeComponent(incidentId.trim());
    final evidence = Uri.encodeComponent(evidenceId.trim());
    return _client.getBytes(
      "/incidents/$incident/evidence/$evidence/content",
      accessToken: accessToken,
    );
  }

  IncidentEvidence _parse(Map<String, dynamic> json) {
    try {
      return IncidentEvidence.fromJson(json);
    } on FormatException {
      throw const ApiException(
        "The evidence record was not in the expected format.",
      );
    }
  }
}

/// Used by Demo mode, which must not send or fetch evidence.
class UnavailableIncidentEvidenceRepository implements IncidentEvidenceRepository {
  const UnavailableIncidentEvidenceRepository();

  @override
  Future<IncidentEvidence?> fetchEvidence({
    required String incidentId,
    required String accessToken,
  }) {
    throw const ApiException("Photo evidence is unavailable in Demo mode.");
  }

  @override
  Future<IncidentEvidence> uploadEvidence({
    required String incidentId,
    required String accessToken,
    required List<int> bytes,
    required String contentType,
    void Function(int sent, int total)? onProgress,
  }) {
    throw const ApiException("Photo evidence is unavailable in Demo mode.");
  }

  @override
  Future<Uint8List> fetchEvidenceContent({
    required String incidentId,
    required String evidenceId,
    required String accessToken,
  }) {
    throw const ApiException("Photo evidence is unavailable in Demo mode.");
  }
}
