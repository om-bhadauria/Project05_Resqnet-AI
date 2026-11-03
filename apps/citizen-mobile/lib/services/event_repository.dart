import "package:resqnet_citizen/core/api_client.dart";
import "package:resqnet_citizen/models/disaster_event.dart";

abstract class EventRepository {
  Future<EventFeedPage> fetchEvents({
    int limit = 20,
    int offset = 0,
    String? hazard,
  });

  Future<DisasterEvent> fetchEvent(String eventId);
}

class HttpEventRepository implements EventRepository {
  HttpEventRepository(this._client);

  final ApiClient _client;

  @override
  Future<EventFeedPage> fetchEvents({
    int limit = 20,
    int offset = 0,
    String? hazard,
  }) async {
    final safeLimit = limit.clamp(1, 200);
    final safeOffset = offset < 0 ? 0 : offset;
    final query = StringBuffer("/events?limit=$safeLimit&offset=$safeOffset");
    final hazardId = hazard?.trim() ?? "";
    if (hazardId.isNotEmpty) {
      query.write("&hazard=${Uri.encodeQueryComponent(hazardId)}");
    }
    final decoded = await _client.getJson(query.toString());
    final data = decoded["data"];
    if (data is! List) {
      throw const ApiException(
        "The official event feed returned an unexpected response.",
      );
    }

    final items = <DisasterEvent>[];
    try {
      for (final record in data) {
        if (record is Map<String, dynamic>) {
          items.add(DisasterEvent.fromJson(record));
        }
      }
    } on FormatException {
      throw const ApiException(
        "The official event feed returned a record the app could not read.",
      );
    }

    final meta = decoded["meta"];
    final total = meta is Map<String, dynamic> && meta["total"] is int
        ? meta["total"] as int
        : items.length;
    return EventFeedPage(
      items: items,
      total: total,
      limit: safeLimit,
      offset: safeOffset,
    );
  }

  @override
  Future<DisasterEvent> fetchEvent(String eventId) async {
    final encoded = Uri.encodeComponent(eventId.trim());
    final decoded = await _client.getJson("/events/$encoded");
    final data = decoded["data"];
    if (data is! Map<String, dynamic>) {
      throw const ApiException(
        "The official event response was not in the expected format.",
      );
    }
    try {
      return DisasterEvent.fromJson(data);
    } on FormatException {
      throw const ApiException(
        "The official event response was not in the expected format.",
      );
    }
  }
}

/// Used only by the Demo variant, which must make no network requests.
class UnavailableEventRepository implements EventRepository {
  const UnavailableEventRepository();

  @override
  Future<EventFeedPage> fetchEvents({
    int limit = 20,
    int offset = 0,
    String? hazard,
  }) {
    throw const ApiException(
      "Official disaster events are unavailable in Demo mode.",
    );
  }

  @override
  Future<DisasterEvent> fetchEvent(String eventId) {
    throw const ApiException(
      "Official disaster events are unavailable in Demo mode.",
    );
  }
}
