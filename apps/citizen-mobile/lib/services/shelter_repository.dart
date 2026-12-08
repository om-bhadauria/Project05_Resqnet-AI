import "package:resqnet_citizen/core/api_client.dart";
import "package:resqnet_citizen/models/public_shelter.dart";

abstract class ShelterReadRepository {
  Future<List<PublicShelter>> fetchPublicShelters();
}

class HttpShelterRepository implements ShelterReadRepository {
  const HttpShelterRepository(this._client);

  final ApiClient _client;

  @override
  Future<List<PublicShelter>> fetchPublicShelters() async {
    final decoded = await _client.getJson("/shelters?limit=50");
    final rawList = decoded["data"];
    if (rawList is! List) {
      throw const ApiException("Shelters response had an unexpected shape.");
    }
    final parsed = <PublicShelter>[];
    for (final item in rawList) {
      if (item is Map<String, dynamic>) {
        final model = PublicShelter.fromJson(item);
        if (model.isVerified) {
          parsed.add(model);
        }
      }
    }
    return parsed;
  }
}

class UnavailableShelterRepository implements ShelterReadRepository {
  const UnavailableShelterRepository();

  @override
  Future<List<PublicShelter>> fetchPublicShelters() async {
    return const [];
  }
}
