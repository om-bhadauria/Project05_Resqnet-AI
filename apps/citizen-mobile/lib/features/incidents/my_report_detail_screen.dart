import "dart:typed_data";

import "package:flutter/material.dart";
import "package:resqnet_citizen/app/theme.dart";
import "package:resqnet_citizen/core/api_client.dart";
import "package:resqnet_citizen/core/formatters.dart";
import "package:resqnet_citizen/models/captured_evidence.dart";
import "package:resqnet_citizen/models/incident_evidence.dart";
import "package:resqnet_citizen/models/owned_incident.dart";
import "package:resqnet_citizen/services/incident_evidence_repository.dart";
import "package:resqnet_citizen/services/session_manager.dart";
import "package:resqnet_citizen/shared/badges.dart";
import "package:resqnet_citizen/shared/state_views.dart";

/// Details of one report owned by the signed-in citizen.
///
/// The record is the authenticated own-history projection returned by
/// `/incidents/mine`; it is not the public projection and must not be shared
/// as if it were publicly visible. Photo evidence is fetched only through the
/// authenticated evidence routes and only after this screen is opened.
class MyReportDetailScreen extends StatefulWidget {
  const MyReportDetailScreen({
    super.key,
    required this.incident,
    required this.evidenceRepository,
    required this.sessionManager,
    required this.isDemo,
  });

  final OwnedIncident incident;
  final IncidentEvidenceRepository evidenceRepository;
  final SessionManager sessionManager;
  final bool isDemo;

  @override
  State<MyReportDetailScreen> createState() => _MyReportDetailScreenState();
}

class _MyReportDetailScreenState extends State<MyReportDetailScreen> {
  IncidentEvidence? _evidence;
  Uint8List? _imageBytes;
  bool _loading = false;
  bool _loadingImage = false;
  String? _error;
  String? _imageError;

  @override
  void initState() {
    super.initState();
    if (!widget.isDemo) {
      _loadEvidence();
    }
  }

  String get _coordinates {
    final latitude = widget.incident.latitude;
    final longitude = widget.incident.longitude;
    if (latitude == null || longitude == null) {
      return "Not provided";
    }
    return "${latitude.toStringAsFixed(5)}, ${longitude.toStringAsFixed(5)}";
  }

  Future<void> _loadEvidence() async {
    final accessToken = widget.sessionManager.accessToken;
    if (accessToken == null || accessToken.isEmpty) {
      await widget.sessionManager.handleUnauthorized();
      return;
    }
    if (_loading) {
      return;
    }
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final evidence = await widget.evidenceRepository.fetchEvidence(
        incidentId: widget.incident.id,
        accessToken: accessToken,
      );
      if (!mounted) {
        return;
      }
      setState(() {
        _evidence = evidence;
        _imageBytes = null;
        _imageError = null;
        _loading = false;
      });
      if (evidence != null) {
        await _loadImage(evidence, accessToken);
      }
    } on ApiException catch (error) {
      if (!mounted) {
        return;
      }
      if (error.isUnauthorized) {
        await _handleUnauthorized();
        return;
      }
      setState(() {
        _loading = false;
        _error = error.message;
      });
    } catch (_) {
      if (!mounted) {
        return;
      }
      setState(() {
        _loading = false;
        _error =
            "Photo evidence could not be loaded. Check the connection and retry.";
      });
    }
  }

  Future<void> _loadImage(
    IncidentEvidence evidence,
    String accessToken,
  ) async {
    setState(() {
      _loadingImage = true;
      _imageError = null;
    });
    try {
      final bytes = await widget.evidenceRepository.fetchEvidenceContent(
        incidentId: widget.incident.id,
        evidenceId: evidence.id,
        accessToken: accessToken,
      );
      if (!mounted) {
        return;
      }
      setState(() {
        _imageBytes = bytes;
      });
    } on ApiException catch (error) {
      if (!mounted) {
        return;
      }
      if (error.isUnauthorized) {
        await _handleUnauthorized();
        return;
      }
      setState(() {
        _imageError = error.message;
      });
    } catch (_) {
      if (!mounted) {
        return;
      }
      setState(() {
        _imageError = "The photo could not be loaded. Retry the evidence fetch.";
      });
    } finally {
      if (mounted) {
        setState(() {
          _loadingImage = false;
        });
      }
    }
  }

  Future<void> _handleUnauthorized() async {
    await widget.sessionManager.handleUnauthorized();
    if (!mounted) {
      return;
    }
    Navigator.of(context).popUntil((route) => route.isFirst);
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      key: const Key("myReportDetailScreen"),
      appBar: AppBar(title: const Text("Report details")),
      body: SafeArea(
        child: PageWidth(
          child: ListView(
            padding: const EdgeInsets.fromLTRB(20, 12, 20, 32),
            children: [
              const InlineNotice(
                message:
                    "Your own submission. This view includes the description and coordinates you provided and is not the public projection.",
              ),
              const SizedBox(height: 16),
              SectionCard(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Wrap(
                      spacing: 6,
                      runSpacing: 6,
                      children: [
                        StatusBadge(
                          label: widget.incident.categoryLabel,
                          tone: BadgeTone.accent,
                        ),
                        if (widget.incident.isDemo) const DemoBadge(),
                        verificationBadge(widget.incident.verificationStatus),
                        observedBadge(widget.incident.observedStatus),
                        riskBadge(widget.incident.estimatedRisk),
                      ],
                    ),
                    const SizedBox(height: 12),
                    Text(
                      widget.incident.description,
                      key: const Key("myReportDetailDescription"),
                      style: const TextStyle(
                        color: AppColors.textPrimary,
                        fontSize: 16,
                        height: 1.45,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                  ],
                ),
              ),
              const SizedBox(height: 12),
              SectionCard(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const AppSectionHeader(title: "Report record"),
                    const SizedBox(height: 10),
                    InfoRow(label: "Reference", value: widget.incident.id),
                    InfoRow(
                      label: "Location",
                      value: widget.incident.locationLabel,
                    ),
                    InfoRow(label: "Coordinates", value: _coordinates),
                    InfoRow(
                      label: "Observed at",
                      value: formatTimestamp(widget.incident.observedAt),
                    ),
                    InfoRow(
                      label: "Reported at",
                      value: formatTimestamp(widget.incident.reportedAt),
                    ),
                    InfoRow(
                      label: "Verification",
                      value: widget.incident.verificationLabel,
                    ),
                    InfoRow(
                      label: "Observation",
                      value: widget.incident.observedStatusLabel,
                    ),
                    InfoRow(
                      label: "Estimated risk",
                      value: widget.incident.riskLabel,
                    ),
                    InfoRow(
                      label: "Record type",
                      value: widget.incident.isDemo
                          ? "Demo / simulation record"
                          : "Operational citizen report",
                    ),
                  ],
                ),
              ),
              if (!widget.isDemo) ...[
                const SizedBox(height: 12),
                _evidenceSection(),
              ],
              const SizedBox(height: 12),
              const SectionCard(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    AppSectionHeader(title: "What this does not mean"),
                    SizedBox(height: 8),
                    Text(
                      "A submitted report starts unverified. Its presence here is not confirmation that conditions exist, and an unverified or unknown status is not a safety signal. Follow instructions from local authorities.",
                      style: TextStyle(
                        color: AppColors.textSecondary,
                        height: 1.5,
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _evidenceSection() {
    if (_loading) {
      return const SectionCard(
        key: Key("myReportEvidenceLoading"),
        child: LoadingState(label: "Checking for photo evidence…"),
      );
    }
    if (_error != null) {
      return SectionCard(
        key: const Key("myReportEvidenceError"),
        child: ErrorState(message: _error!, onRetry: _loadEvidence),
      );
    }
    final evidence = _evidence;
    if (evidence == null) {
      return const SectionCard(
        key: Key("myReportEvidenceEmpty"),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            AppSectionHeader(title: "Photo evidence"),
            SizedBox(height: 8),
            Text(
              "No photo evidence is attached to this report.",
              style: TextStyle(
                color: AppColors.textSecondary,
                height: 1.5,
              ),
            ),
          ],
        ),
      );
    }

    return SectionCard(
      key: const Key("myReportEvidenceSection"),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          AppSectionHeader(
            title: "Photo evidence",
            actionLabel: _loadingImage ? null : "Refresh",
            actionKey: const Key("myReportEvidenceRefresh"),
            onAction: _loadingImage ? null : _loadEvidence,
          ),
          const SizedBox(height: 10),
          if (_loadingImage)
            const LoadingState(label: "Loading your photo evidence…")
          else if (_imageError != null)
            ErrorState(
              message: _imageError!,
              onRetry: () {
                final accessToken = widget.sessionManager.accessToken;
                if (accessToken == null || accessToken.isEmpty) {
                  _handleUnauthorized();
                  return;
                }
                _loadImage(evidence, accessToken);
              },
            )
          else if (_imageBytes != null)
            ClipRRect(
              borderRadius: BorderRadius.circular(12),
              child: Image.memory(
                _imageBytes!,
                key: const Key("myReportEvidenceImage"),
                width: double.infinity,
                fit: BoxFit.contain,
                gaplessPlayback: true,
                errorBuilder: (context, error, stackTrace) => const Padding(
                  padding: EdgeInsets.symmetric(vertical: 20),
                  child: Text(
                    "The evidence image could not be rendered.",
                    style: TextStyle(color: AppColors.muted),
                  ),
                ),
              ),
            ),
          const SizedBox(height: 10),
          InfoRow(label: "Type", value: evidence.typeLabel),
          InfoRow(
            label: "Size",
            value: formatByteSize(evidence.byteSize),
          ),
          InfoRow(
            label: "Uploaded",
            value: formatTimestamp(evidence.uploadedAt),
          ),
          const Text(
            "Evidence is available only to your signed-in account through the authenticated API.",
            style: TextStyle(
              color: AppColors.muted,
              fontSize: 11.5,
              height: 1.45,
            ),
          ),
        ],
      ),
    );
  }
}
