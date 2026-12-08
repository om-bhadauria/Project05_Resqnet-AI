import "package:flutter/material.dart";
import "package:flutter_test/flutter_test.dart";
import "package:resqnet_citizen/features/shelters/shelters_screen.dart";
import "package:resqnet_citizen/models/public_shelter.dart";
import "package:resqnet_citizen/services/shelter_repository.dart";

class _FakeShelterRepository implements ShelterReadRepository {
  _FakeShelterRepository(this.items);
  final List<PublicShelter> items;

  @override
  Future<List<PublicShelter>> fetchPublicShelters() async => items;
}

void main() {
  group("Citizen Shelters & Safe Zones Read-Only View", () {
    test("PublicShelter.fromJson keeps null capacity distinct from zero and preserves verified flags", () {
      final shelter = PublicShelter.fromJson({
        "id": "sh-1",
        "location_kind": "shelter",
        "facility_type": "government_shelter",
        "name": "East School Shelter",
        "city": "Bengaluru",
        "address_line": "10 Main Rd",
        "operational_status": "operational",
        "verification_status": "verified",
        "physical_safety_assessed": false,
        "essential_capabilities": {
          "drinking_water": "available",
          "toilets": "unknown",
        },
        "is_demo": false,
        "capacity": {
          "total_capacity": 120,
          "current_occupancy": null,
          "available_capacity": 0,
          "capacity_verification_status": "verified",
          "freshness": "current",
          "is_stale": false,
          "capacity_disclosure": "Null occupancy stays unknown.",
        },
        "flood_risk_context": {
          "status": "assessed",
          "risk_level": "low",
          "freshness": "recent",
          "physical_safety_verified": false,
          "safety_limitation": "Low modelled flood risk never verifies physical safety.",
        },
      });

      expect(shelter.isVerified, isTrue);
      expect(shelter.isSafeZone, isFalse);
      expect(shelter.confirmedServices, equals(["drinking water"]));
      expect(
        PublicShelterCapacity.formatSpotCount(shelter.capacity.currentOccupancy),
        "Unknown",
      );
      expect(
        PublicShelterCapacity.formatSpotCount(shelter.capacity.availableCapacity),
        "0",
      );
    });

    testWidgets("SheltersScreen renders verified items, filters non-verified, and displays Unknown honestly", (
      tester,
    ) async {
      final verifiedShelter = PublicShelter.fromJson({
        "id": "sh-ver",
        "location_kind": "shelter",
        "facility_type": "government_shelter",
        "name": "Verified North Hall",
        "operational_status": "operational",
        "verification_status": "verified",
        "physical_safety_assessed": false,
        "essential_capabilities": {"drinking_water": "available"},
        "is_demo": false,
        "capacity": {
          "total_capacity": 200,
          "available_capacity": null,
          "capacity_verification_status": "unavailable",
          "freshness": "unknown",
          "is_stale": true,
        },
        "flood_risk_context": {
          "status": "assessed",
          "risk_level": "low",
          "freshness": "recent",
          "physical_safety_verified": false,
          "safety_limitation": "Flood model output is not structural safety.",
        },
      });

      final unverifiedCamp = PublicShelter.fromJson({
        "id": "sh-unv",
        "location_kind": "shelter",
        "facility_type": "relief_camp",
        "name": "Hidden Unverified Camp",
        "operational_status": "operational",
        "verification_status": "pending_verification",
        "physical_safety_assessed": false,
        "essential_capabilities": {},
        "is_demo": false,
      });

      final repo = _FakeShelterRepository([verifiedShelter, unverifiedCamp]);

      await tester.pumpWidget(
        MaterialApp(
          home: SheltersScreen(repository: repo, isDemo: false),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text("Verified North Hall"), findsOneWidget);
      expect(find.text("Hidden Unverified Camp"), findsNothing);
      expect(find.textContaining("Spots available: Unknown / 200"), findsOneWidget);
      expect(find.text("Physical safety NOT verified"), findsOneWidget);
    });

    testWidgets("SheltersScreen in Demo mode never queries or fabricates shelters", (
      tester,
    ) async {
      await tester.pumpWidget(
        const MaterialApp(
          home: SheltersScreen(
            repository: UnavailableShelterRepository(),
            isDemo: true,
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text("Demo mode offline"), findsOneWidget);
    });
  });
}
