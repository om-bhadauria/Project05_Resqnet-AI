import "package:flutter/material.dart";
import "package:resqnet_citizen/app/theme.dart";
import "package:resqnet_citizen/core/api_client.dart";
import "package:resqnet_citizen/models/public_shelter.dart";
import "package:resqnet_citizen/services/shelter_repository.dart";
import "package:resqnet_citizen/shared/badges.dart";
import "package:resqnet_citizen/shared/state_views.dart";

class SheltersScreen extends StatefulWidget {
  const SheltersScreen({
    super.key,
    required this.repository,
    required this.isDemo,
  });

  final ShelterReadRepository repository;
  final bool isDemo;

  @override
  State<SheltersScreen> createState() => _SheltersScreenState();
}

class _SheltersScreenState extends State<SheltersScreen> {
  List<PublicShelter> _shelters = const [];
  bool _loading = false;
  String? _error;
  String _kindFilter = "all";

  @override
  void initState() {
    super.initState();
    if (!widget.isDemo) {
      _load();
    }
  }

  Future<void> _load() async {
    if (_loading) {
      return;
    }
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final rows = await widget.repository.fetchPublicShelters();
      if (!mounted) {
        return;
      }
      setState(() {
        _shelters = rows.where((item) => item.isVerified).toList();
      });
    } on ApiException catch (error) {
      if (!mounted) {
        return;
      }
      setState(() {
        _error = error.message;
      });
    } on Exception {
      if (!mounted) {
        return;
      }
      setState(() {
        _error =
            "Verified shelters and safe zones could not be loaded right now.";
      });
    } finally {
      if (mounted) {
        setState(() {
          _loading = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final visible = _shelters.where((item) {
      if (_kindFilter == "shelter") {
        return item.locationKind == "shelter";
      }
      if (_kindFilter == "safe_zone") {
        return item.locationKind == "safe_zone";
      }
      return true;
    }).toList();

    return Scaffold(
      key: const Key("sheltersScreen"),
      appBar: AppBar(
        title: const Text("Verified Shelters & Safe Zones"),
        actions: [
          if (!widget.isDemo)
            IconButton(
              icon: const Icon(Icons.refresh),
              tooltip: "Refresh verified shelters",
              onPressed: _load,
            ),
        ],
      ),
      body: SafeArea(
        child: PageWidth(
          child: ListView(
            padding: const EdgeInsets.fromLTRB(18, 12, 18, 28),
            children: [
              const InlineNotice(
                message:
                    "Shows only authority-verified shelters and designated safe zones. Missing capacity is displayed as Unknown, and low flood-risk scores never guarantee structural or physical safety.",
              ),
              const SizedBox(height: 12),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  ChoiceChip(
                    label: const Text("All Verified"),
                    selected: _kindFilter == "all",
                    onSelected: (_) => setState(() => _kindFilter = "all"),
                  ),
                  ChoiceChip(
                    label: const Text("Shelters"),
                    selected: _kindFilter == "shelter",
                    onSelected: (_) => setState(() => _kindFilter = "shelter"),
                  ),
                  ChoiceChip(
                    label: const Text("Safe Zones"),
                    selected: _kindFilter == "safe_zone",
                    onSelected: (_) =>
                        setState(() => _kindFilter = "safe_zone"),
                  ),
                ],
              ),
              const SizedBox(height: 14),
              if (widget.isDemo)
                const SectionCard(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        "Demo mode offline",
                        style: TextStyle(
                          fontWeight: FontWeight.w800,
                          fontSize: 15,
                        ),
                      ),
                      SizedBox(height: 6),
                      Text(
                        "Demo mode blocks live network requests and never fabricates emergency shelters or spot counts. Connect a live backend to view authority-verified public shelters.",
                        style: TextStyle(color: AppColors.textSecondary),
                      ),
                    ],
                  ),
                )
              else if (_loading && visible.isEmpty)
                const Center(
                  child: Padding(
                    padding: EdgeInsets.all(24),
                    child: CircularProgressIndicator(),
                  ),
                )
              else if (_error != null && visible.isEmpty)
                SectionCard(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        _error!,
                        style: const TextStyle(color: AppColors.error),
                      ),
                      const SizedBox(height: 10),
                      OutlinedButton.icon(
                        onPressed: _load,
                        icon: const Icon(Icons.refresh),
                        label: const Text("Retry"),
                      ),
                    ],
                  ),
                )
              else if (visible.isEmpty)
                const SectionCard(
                  child: Text(
                    "No authority-verified shelters or designated safe zones match the active filter. Unverified or pending entries are excluded.",
                    style: TextStyle(color: AppColors.textSecondary),
                  ),
                )
              else
                ...visible.map((shelter) => _ShelterCard(shelter: shelter)),
            ],
          ),
        ),
      ),
    );
  }
}

class _ShelterCard extends StatelessWidget {
  const _ShelterCard({required this.shelter});

  final PublicShelter shelter;

  @override
  Widget build(BuildContext context) {
    final availLabel = PublicShelterCapacity.formatSpotCount(
      shelter.capacity.availableCapacity,
    );
    final totalLabel = PublicShelterCapacity.formatSpotCount(
      shelter.capacity.totalCapacity,
    );
    final services = shelter.confirmedServices;
    final opTone = switch (shelter.operationalStatus) {
      "operational" => BadgeTone.success,
      "limited_capacity" => BadgeTone.warning,
      "temporarily_unavailable" || "closed" => BadgeTone.danger,
      _ => BadgeTone.neutral,
    };

    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: SectionCard(
        key: Key("publicShelter-${shelter.id}"),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Expanded(
                  child: Text(
                    shelter.name,
                    style: const TextStyle(
                      fontSize: 15,
                      fontWeight: FontWeight.w800,
                    ),
                  ),
                ),
                const SizedBox(width: 8),
                StatusBadge(
                  label: shelter.isSafeZone ? "SAFE ZONE" : "SHELTER",
                  tone: shelter.isSafeZone
                      ? BadgeTone.accent
                      : BadgeTone.neutral,
                ),
              ],
            ),
            const SizedBox(height: 6),
            Wrap(
              spacing: 6,
              runSpacing: 6,
              children: [
                StatusBadge(
                  label: shelter.operationalStatus.replaceAll("_", " "),
                  tone: opTone,
                ),
                StatusBadge(
                  label: shelter.physicalSafetyAssessed
                      ? "Physical safety assessed"
                      : "Physical safety NOT verified",
                  tone: shelter.physicalSafetyAssessed
                      ? BadgeTone.success
                      : BadgeTone.warning,
                ),
                if (shelter.isDemo)
                  const StatusBadge(label: "DEMO", tone: BadgeTone.warning),
              ],
            ),
            const SizedBox(height: 8),
            Text(
              "Spots available: $availLabel / $totalLabel · Capacity ${shelter.capacity.capacityVerificationStatus} (${shelter.capacity.freshness})",
              style: const TextStyle(
                color: AppColors.textPrimary,
                fontSize: 12.5,
                fontWeight: FontWeight.w600,
              ),
            ),
            const SizedBox(height: 4),
            Text(
              "Flood context: ${shelter.floodRiskContext.riskLevel ?? "unassessed"} (${shelter.floodRiskContext.freshness}) — ${shelter.floodRiskContext.safetyLimitation}",
              style: const TextStyle(
                color: AppColors.textSecondary,
                fontSize: 12,
              ),
            ),
            if (services.isNotEmpty) ...[
              const SizedBox(height: 6),
              Text(
                "Confirmed services: ${services.join(", ")}",
                style: const TextStyle(
                  color: AppColors.textSecondary,
                  fontSize: 12,
                ),
              ),
            ],
            if (shelter.city != null || shelter.addressLine != null) ...[
              const SizedBox(height: 4),
              Text(
                [shelter.addressLine, shelter.city]
                    .whereType<String>()
                    .where((part) => part.isNotEmpty)
                    .join(", "),
                style: const TextStyle(color: AppColors.muted, fontSize: 12),
              ),
            ],
            if (shelter.publicContact != null) ...[
              const SizedBox(height: 4),
              Text(
                "Public contact: ${shelter.publicContact}",
                style: const TextStyle(color: AppColors.accent, fontSize: 12),
              ),
            ],
          ],
        ),
      ),
    );
  }
}
