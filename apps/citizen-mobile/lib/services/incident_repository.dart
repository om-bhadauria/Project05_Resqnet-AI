import "package:resqnet_citizen/core/api_client.dart";
import "package:resqnet_citizen/models/owned_incident.dart";
import "package:resqnet_citizen/models/public_incident.dart";

class OwnedIncidentPage {
  const OwnedIncidentPage({
    required this.items,
    required this.total,
    required this.limit,
    required this.offset,
  });

  final List<OwnedIncident> items;
  final int total;
  final int limit;
  final int offset;

  bool get hasMore => offset + items.length < total;
}

abstract class IncidentReadRepository {
  Future<List<PublicIncident>> fetchPublicIncidents();

  Future<PublicIncident> fetchPublicIncident(String incidentId);

  Future<OwnedIncidentPage> fetchMyIncidents({
    required String accessToken,
    int limit = 20,
    int offset = 0,
  });
}

class HttpIncidentReadRepository implements IncidentReadRepository {
  HttpIncidentReadRepository(this._client);

  final ApiClient _client;

  @override
  Future<List<PublicIncident>> fetchPublicIncidents() async {
    final decoded = await _client.getJson("/incidents");
    return _parseList(decoded);
  }

  @override
  Future<PublicIncident> fetchPublicIncident(String incidentId) async {
    final encoded = Uri.encodeComponent(incidentId.trim());
    final decoded = await _client.getJson("/incidents/$encoded");
    final data = decoded["data"];
    if (data is! Map<String, dynamic>) {
      throw const ApiException(
        "The public incident response was not in the expected format.",
      );
    }
    try {
      return PublicIncident.fromJson(data);
    } on FormatException {
      throw const ApiException(
        "The public incident response was not in the expected format.",
      );
    }
  }

  @override
  Future<OwnedIncidentPage> fetchMyIncidents({
    required String accessToken,
    int limit = 20,
    int offset = 0,
  }) async {
    final query = "?limit=$limit&offset=$offset";
    final decoded = await _client.getJson(
      "/incidents/mine$query",
      accessToken: accessToken,
    );
    final data = decoded["data"];
    if (data is! List) {
      throw const ApiException(
        "Your report history returned an unexpected response.",
      );
    }
    final items = <OwnedIncident>[];
    try {
      for (final record in data) {
        if (record is Map<String, dynamic>) {
          items.add(OwnedIncident.fromJson(record));
        }
      }
    } on FormatException {
      throw const ApiException(
        "Your report history contained a record the app could not read.",
      );
    }

    final meta = decoded["meta"];
    final metaMap = meta is Map<String, dynamic> ? meta : const {};
    return OwnedIncidentPage(
      items: items,
      total: _intOr(metaMap["total"], fallback: items.length),
      limit: _intOr(metaMap["limit"], fallback: limit),
      offset: _intOr(metaMap["offset"], fallback: offset),
    );
  }

  List<PublicIncident> _parseList(Map<String, dynamic> decoded) {
    final data = decoded["data"];
    if (data is! List) {
      throw const ApiException(
        "The public incident feed returned an unexpected response.",
      );
    }
    try {
      return data
          .whereType<Map<String, dynamic>>()
          .map(PublicIncident.fromJson)
          .toList();
    } on FormatException {
      throw const ApiException(
        "The public incident feed returned a record the app could not read.",
      );
    }
  }
}

/// Used only by the Demo variant, which must make no network requests.
class UnavailableIncidentReadRepository implements IncidentReadRepository {
  const UnavailableIncidentReadRepository();

  @override
  Future<List<PublicIncident>> fetchPublicIncidents() {
    throw const ApiException(
      "Public incident reports are unavailable in Demo mode.",
    );
  }

  @override
  Future<PublicIncident> fetchPublicIncident(String incidentId) {
    throw const ApiException(
      "Public incident reports are unavailable in Demo mode.",
    );
  }

  @override
  Future<OwnedIncidentPage> fetchMyIncidents({
    required String accessToken,
    int limit = 20,
    int offset = 0,
  }) {
    throw const ApiException(
      "Account report history is unavailable in Demo mode.",
    );
  }
}

int _intOr(Object? value, {required int fallback}) {
  if (value is int) {
    return value;
  }
  if (value is num) {
    return value.toInt();
  }
  return fallback;
}
