import "package:flutter/material.dart";
import "package:resqnet_citizen/app/theme.dart";
import "package:resqnet_citizen/shared/state_views.dart";

/// Static, non-operational safety guidance.
///
/// No emergency numbers, live alerts or dispatch actions are fabricated here.
class EmergencyInfoScreen extends StatelessWidget {
  const EmergencyInfoScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text("Emergency information")),
      body: SafeArea(
        child: PageWidth(
          child: ListView(
            key: const Key("emergencyInfoScreen"),
            padding: const EdgeInsets.fromLTRB(20, 12, 20, 32),
            children: const [
              InlineNotice(
                message:
                    "This app does not dispatch emergency services. If you are in immediate danger, contact your local emergency services directly.",
                tone: NoticeTone.warning,
              ),
              SizedBox(height: 14),
              _InfoCard(
                icon: Icons.water_drop_outlined,
                title: "Flood safety",
                points: [
                  "Move to higher ground and stay away from fast-moving water.",
                  "Do not walk or drive through floodwater; depth and currents are hard to judge.",
                  "Avoid contact with electrical equipment or power lines in or near water.",
                  "Follow instructions from local authorities over any app content.",
                ],
              ),
              SizedBox(height: 12),
              _InfoCard(
                icon: Icons.water_damage_outlined,
                title: "Urban waterlogging",
                points: [
                  "Avoid underpasses, basements and low-lying roads during heavy rain.",
                  "Do not remove drain covers or enter standing water to clear debris.",
                  "Use well-lit alternate routes and tell someone where you are going.",
                ],
              ),
              SizedBox(height: 12),
              _InfoCard(
                icon: Icons.campaign_outlined,
                title: "Reporting safely",
                points: [
                  "Describe only what you can observe from a safe position; never enter danger to report.",
                  "Your report starts unverified. It may be reviewed later and is not a rescue request.",
                  "The prototype does not provide 24/7 monitoring or guaranteed response.",
                  "Do not include personal information about other people in a public-facing report.",
                ],
              ),
              SizedBox(height: 12),
              _InfoCard(
                icon: Icons.info_outline,
                title: "About this information",
                points: [
                  "This is general preparedness guidance, not an official alert or evacuation order.",
                  "Official disaster events shown elsewhere in the app come from registered providers and retain their source attribution.",
                  "An empty feed does not mean conditions are safe.",
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _InfoCard extends StatelessWidget {
  const _InfoCard({
    required this.icon,
    required this.title,
    required this.points,
  });

  final IconData icon;
  final String title;
  final List<String> points;

  @override
  Widget build(BuildContext context) {
    return SectionCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(icon, color: AppColors.accent, size: 20),
              const SizedBox(width: 9),
              Expanded(
                child: Text(
                  title,
                  style: const TextStyle(
                    fontSize: 16,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 10),
          for (final point in points)
            Padding(
              padding: const EdgeInsets.only(bottom: 7),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Padding(
                    padding: EdgeInsets.only(top: 6),
                    child: Icon(
                      Icons.circle,
                      size: 5,
                      color: AppColors.muted,
                    ),
                  ),
                  const SizedBox(width: 9),
                  Expanded(
                    child: Text(
                      point,
                      style: const TextStyle(
                        color: AppColors.textSecondary,
                        height: 1.45,
                        fontSize: 13,
                      ),
                    ),
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }
}
