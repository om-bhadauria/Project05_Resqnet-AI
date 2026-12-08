class PublicShelterCapacity {
  const PublicShelterCapacity({
    required this.totalCapacity,
    required this.currentOccupancy,
    required this.availableCapacity,
    required this.capacityVerificationStatus,
    required this.freshness,
    required this.isStale,
    required this.capacityDisclosure,
  });

  final int? totalCapacity;
  final int? currentOccupancy;
  final int? availableCapacity;
  final String capacityVerificationStatus;
  final String freshness;
  final bool isStale;
  final String capacityDisclosure;

  factory PublicShelterCapacity.fromJson(Map<String, dynamic>? json) {
    if (json == null) {
      return const PublicShelterCapacity(
        totalCapacity: null,
        currentOccupancy: null,
        availableCapacity: null,
        capacityVerificationStatus: "unavailable",
        freshness: "unknown",
        isStale: true,
        capacityDisclosure:
            "Capacity is unknown; no verified capacity report exists.",
      );
    }
    return PublicShelterCapacity(
      totalCapacity: (json["total_capacity"] as num?)?.toInt(),
      currentOccupancy: (json["current_occupancy"] as num?)?.toInt(),
      availableCapacity: (json["available_capacity"] as num?)?.toInt(),
      capacityVerificationStatus:
          (json["capacity_verification_status"] as String?) ?? "unavailable",
      freshness: (json["freshness"] as String?) ?? "unknown",
      isStale: (json["is_stale"] as bool?) ?? true,
      capacityDisclosure:
          (json["capacity_disclosure"] as String?) ??
          "Capacity may change rapidly; missing values mean Unknown.",
    );
  }

  static String formatSpotCount(int? value) {
    return value == null ? "Unknown" : value.toString();
  }
}

class PublicShelterFloodContext {
  const PublicShelterFloodContext({
    required this.status,
    required this.riskLevel,
    required this.freshness,
    required this.physicalSafetyVerified,
    required this.safetyLimitation,
  });

  final String status;
  final String? riskLevel;
  final String freshness;
  final bool physicalSafetyVerified;
  final String safetyLimitation;

  factory PublicShelterFloodContext.fromJson(Map<String, dynamic>? json) {
    if (json == null) {
      return const PublicShelterFloodContext(
        status: "unassessed",
        riskLevel: null,
        freshness: "unknown",
        physicalSafetyVerified: false,
        safetyLimitation:
            "Flood risk context is not a physical structural safety guarantee.",
      );
    }
    return PublicShelterFloodContext(
      status: (json["status"] as String?) ?? "unassessed",
      riskLevel: json["risk_level"] as String?,
      freshness: (json["freshness"] as String?) ?? "unknown",
      physicalSafetyVerified: (json["physical_safety_verified"] as bool?) ?? false,
      safetyLimitation:
          (json["safety_limitation"] as String?) ??
          "Modelled flood risk does not prove physical safety.",
    );
  }
}

class PublicShelter {
  const PublicShelter({
    required this.id,
    required this.locationKind,
    required this.facilityType,
    required this.name,
    required this.city,
    required this.addressLine,
    required this.operationalStatus,
    required this.verificationStatus,
    required this.physicalSafetyAssessed,
    required this.publicContact,
    required this.essentialCapabilities,
    required this.isDemo,
    required this.capacity,
    required this.floodRiskContext,
  });

  final String id;
  final String locationKind;
  final String facilityType;
  final String name;
  final String? city;
  final String? addressLine;
  final String operationalStatus;
  final String verificationStatus;
  final bool physicalSafetyAssessed;
  final String? publicContact;
  final Map<String, String> essentialCapabilities;
  final bool isDemo;
  final PublicShelterCapacity capacity;
  final PublicShelterFloodContext floodRiskContext;

  bool get isVerified => verificationStatus == "verified";

  bool get isSafeZone => locationKind == "safe_zone";

  List<String> get confirmedServices {
    final labels = <String>[];
    essentialCapabilities.forEach((key, value) {
      if (value == "available") {
        labels.add(key.replaceAll("_", " "));
      }
    });
    return labels;
  }

  factory PublicShelter.fromJson(Map<String, dynamic> json) {
    final rawCaps = json["essential_capabilities"];
    final caps = <String, String>{};
    if (rawCaps is Map) {
      for (final entry in rawCaps.entries) {
        caps[entry.key.toString()] = entry.value.toString();
      }
    }
    return PublicShelter(
      id: (json["id"] as String?) ?? "",
      locationKind: (json["location_kind"] as String?) ?? "shelter",
      facilityType: (json["facility_type"] as String?) ?? "government_shelter",
      name: (json["name"] as String?) ?? "Unnamed location",
      city: json["city"] as String?,
      addressLine: json["address_line"] as String?,
      operationalStatus: (json["operational_status"] as String?) ?? "unknown",
      verificationStatus: (json["verification_status"] as String?) ?? "unverified",
      physicalSafetyAssessed:
          (json["physical_safety_assessed"] as bool?) ?? false,
      publicContact: json["public_contact"] as String?,
      essentialCapabilities: caps,
      isDemo: (json["is_demo"] as bool?) ?? false,
      capacity: PublicShelterCapacity.fromJson(
        json["capacity"] is Map<String, dynamic>
            ? json["capacity"] as Map<String, dynamic>
            : null,
      ),
      floodRiskContext: PublicShelterFloodContext.fromJson(
        json["flood_risk_context"] is Map<String, dynamic>
            ? json["flood_risk_context"] as Map<String, dynamic>
            : null,
      ),
    );
  }
}
