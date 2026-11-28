import "package:flutter/material.dart";
import "package:resqnet_citizen/app/theme.dart";
import "package:resqnet_citizen/core/formatters.dart";

enum BadgeTone { neutral, accent, success, warning, danger }

class StatusBadge extends StatelessWidget {
  const StatusBadge({
    super.key,
    required this.label,
    this.tone = BadgeTone.neutral,
  });

  final String label;
  final BadgeTone tone;

  @override
  Widget build(BuildContext context) {
    final (foreground, background, border) = switch (tone) {
      BadgeTone.accent => (
        const Color(0xFF9DE8FF),
        const Color(0x1F68C4E2),
        const Color(0xFF234C66),
      ),
      BadgeTone.success => (
        const Color(0xFFA8F5D0),
        const Color(0x1F5FB99C),
        const Color(0xFF1E523C),
      ),
      BadgeTone.warning => (
        const Color(0xFFFFE2A8),
        const Color(0x1FE0A24E),
        const Color(0xFF5A3E16),
      ),
      BadgeTone.danger => (
        const Color(0xFFFFA6AC),
        const Color(0x1FFF5B65),
        const Color(0xFF631F27),
      ),
      BadgeTone.neutral => (
        AppColors.textSecondary,
        const Color(0x141C2E44),
        AppColors.border,
      ),
    };

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 4),
      decoration: BoxDecoration(
        color: background,
        borderRadius: BorderRadius.circular(999),
        border: Border.all(color: border),
      ),
      child: Text(
        label,
        style: TextStyle(
          color: foreground,
          fontSize: 11,
          fontWeight: FontWeight.w700,
          height: 1.2,
        ),
      ),
    );
  }
}

StatusBadge verificationBadge(String status) {
  final tone = switch (status) {
    "verified" || "corroborated" => BadgeTone.success,
    "under_review" => BadgeTone.warning,
    "rejected" => BadgeTone.danger,
    _ => BadgeTone.neutral,
  };
  return StatusBadge(label: titleCaseToken(status), tone: tone);
}

StatusBadge riskBadge(String risk) {
  final tone = switch (risk) {
    "high" => BadgeTone.danger,
    "elevated" => BadgeTone.warning,
    _ => BadgeTone.neutral,
  };
  return StatusBadge(label: "Risk: ${titleCaseToken(risk)}", tone: tone);
}

StatusBadge observedBadge(String status) {
  final tone = switch (status) {
    "active" => BadgeTone.warning,
    "triaged" => BadgeTone.accent,
    _ => BadgeTone.neutral,
  };
  return StatusBadge(label: titleCaseToken(status), tone: tone);
}

StatusBadge freshnessBadge(String freshness) {
  final tone = switch (freshness) {
    "stale" => BadgeTone.warning,
    "current" => BadgeTone.accent,
    _ => BadgeTone.neutral,
  };
  return StatusBadge(label: titleCaseToken(freshness), tone: tone);
}

class DemoBadge extends StatelessWidget {
  const DemoBadge({super.key});

  @override
  Widget build(BuildContext context) {
    return const StatusBadge(label: "DEMO RECORD", tone: BadgeTone.warning);
  }
}
