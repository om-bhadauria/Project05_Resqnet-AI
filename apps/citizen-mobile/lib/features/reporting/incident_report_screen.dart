import "dart:async";

import "package:flutter/material.dart";
import "package:resqnet_citizen/app/theme.dart";
import "package:resqnet_citizen/core/api_client.dart";
import "package:resqnet_citizen/globe/globe_location.dart";
import "package:resqnet_citizen/models/captured_evidence.dart";
import "package:resqnet_citizen/models/report.dart";
import "package:resqnet_citizen/services/camera_service.dart";
import "package:resqnet_citizen/services/incident_evidence_repository.dart";
import "package:resqnet_citizen/services/location_service.dart";
import "package:resqnet_citizen/services/report_sync_service.dart";
import "package:resqnet_citizen/services/session_manager.dart";
import "package:resqnet_citizen/shared/badges.dart";
import "package:resqnet_citizen/shared/state_views.dart";

class IncidentReportScreen extends StatefulWidget {
  const IncidentReportScreen({
    super.key,
    required this.gateway,
    required this.sessionManager,
    required this.locationService,
    required this.cameraService,
    required this.evidenceRepository,
    required this.onViewStatus,
    this.syncService,
    this.apiBaseUrl,
    this.pendingLocation,
  });

  final ReportGateway gateway;
  final SessionManager sessionManager;
  final LocationService locationService;
  final CameraService cameraService;
  final IncidentEvidenceRepository evidenceRepository;
  final ValueChanged<String> onViewStatus;
  final ReportSyncService? syncService;
  final String? apiBaseUrl;

  /// Set by the shell when the citizen confirms a point chosen on the globe.
  /// The form consumes the value once and never submits by itself.
  final ValueNotifier<GlobeLocation?>? pendingLocation;

  @override
  State<IncidentReportScreen> createState() => _IncidentReportScreenState();
}

class _IncidentReportScreenState extends State<IncidentReportScreen> {
  final _formKey = GlobalKey<FormState>();
  final _descriptionController = TextEditingController();
  final _locationController = TextEditingController();
  final _latitudeController = TextEditingController();
  final _longitudeController = TextEditingController();
  IncidentType _incidentType = IncidentType.urbanWaterlogging;
  bool _isSubmitting = false;
  String? _feedbackMessage;
  bool _feedbackIsError = false;
  bool _feedbackIsWarning = false;
  String? _reference;
  bool _canViewStatus = false;
  String? _locationNotice;

  LocationFix? _acquiredLocation;
  bool _isLocating = false;
  String? _locationError;

  CapturedEvidence? _evidence;
  bool _isCapturing = false;
  String? _evidenceCaptureError;
  bool _isUploadingEvidence = false;
  double? _evidenceUploadProgress;
  bool _evidenceUploadFailed = false;

  bool get _isDemo => widget.gateway.mode == GatewayMode.simulated;

  bool get _requiresAuthentication => widget.gateway.requiresAuthentication;

  /// A pending photo can be retaken or removed only when no submission or
  /// upload is in flight and the upload has not already failed; a failed
  /// upload offers retry/discard in the feedback panel instead.
  bool get _evidenceEditable =>
      !_isSubmitting && !_isUploadingEvidence && !_evidenceUploadFailed;

  @override
  void initState() {
    super.initState();
    widget.pendingLocation?.addListener(_onPendingLocationChanged);
    widget.syncService?.addListener(_onSyncChanged);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      _onPendingLocationChanged();
    });
  }

  @override
  void dispose() {
    widget.pendingLocation?.removeListener(_onPendingLocationChanged);
    widget.syncService?.removeListener(_onSyncChanged);
    _descriptionController.dispose();
    _locationController.dispose();
    _latitudeController.dispose();
    _longitudeController.dispose();
    super.dispose();
  }

  void _onSyncChanged() {
    if (mounted) {
      setState(() {});
    }
  }

  void _onPendingLocationChanged() {
    unawaited(_applyPendingLocation());
  }

  Future<void> _applyPendingLocation() async {
    final notifier = widget.pendingLocation;
    final location = notifier?.value;
    if (location == null || !mounted) {
      return;
    }
    notifier!.value = null;

    final latitude = location.latitude.toStringAsFixed(5);
    final longitude = location.longitude.toStringAsFixed(5);
    final existingLatitude = _latitudeController.text.trim();
    final existingLongitude = _longitudeController.text.trim();

    if (existingLatitude == latitude && existingLongitude == longitude) {
      _showGlobeLocationNotice();
      return;
    }
    if (existingLatitude.isNotEmpty || existingLongitude.isNotEmpty) {
      final replace = await _confirmCoordinateReplacement(
        existingLatitude,
        existingLongitude,
        sourceLabel: "the point selected on the globe",
      );
      if (replace != true || !mounted) {
        return;
      }
    }

    setState(() {
      _latitudeController.text = latitude;
      _longitudeController.text = longitude;
      _acquiredLocation = null;
      _locationError = null;
      _locationNotice =
          "Coordinates added from the 3D globe. Review them before submitting; nothing has been sent.";
    });
  }

  void _showGlobeLocationNotice() {
    setState(() {
      _locationNotice =
          "Coordinates added from the 3D globe. Review them before submitting; nothing has been sent.";
    });
  }

  Future<bool?> _confirmCoordinateReplacement(
    String existingLatitude,
    String existingLongitude, {
    required String sourceLabel,
  }) {
    return showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        key: const Key("globeReplaceLocationDialog"),
        title: const Text("Replace entered coordinates?"),
        content: Text(
          "The form already has $existingLatitude, $existingLongitude. "
          "Replace those values with $sourceLabel?",
        ),
        actions: [
          TextButton(
            key: const Key("globeKeepCoordinates"),
            onPressed: () => Navigator.of(dialogContext).pop(false),
            child: const Text("Keep entered"),
          ),
          TextButton(
            key: const Key("globeReplaceCoordinates"),
            onPressed: () => Navigator.of(dialogContext).pop(true),
            child: const Text("Replace"),
          ),
        ],
      ),
    );
  }

  void _onCoordinatesChanged() {
    final fix = _acquiredLocation;
    if (fix == null) {
      return;
    }
    final sameLatitude =
        _latitudeController.text.trim() == fix.latitude.toStringAsFixed(5);
    final sameLongitude =
        _longitudeController.text.trim() == fix.longitude.toStringAsFixed(5);
    if (!sameLatitude || !sameLongitude) {
      setState(() {
        _acquiredLocation = null;
      });
    }
  }

  Future<void> _captureCurrentLocation() async {
    if (_isLocating || _isSubmitting) {
      return;
    }
    setState(() {
      _isLocating = true;
      _locationError = null;
    });

    try {
      final fix = await widget.locationService.currentLocation();
      if (!mounted) {
        return;
      }
      final latitude = fix.latitude.toStringAsFixed(5);
      final longitude = fix.longitude.toStringAsFixed(5);
      final existingLatitude = _latitudeController.text.trim();
      final existingLongitude = _longitudeController.text.trim();
      if ((existingLatitude.isNotEmpty || existingLongitude.isNotEmpty) &&
          (existingLatitude != latitude || existingLongitude != longitude)) {
        final replace = await _confirmCoordinateReplacement(
          existingLatitude,
          existingLongitude,
          sourceLabel: "your current location",
        );
        if (replace != true || !mounted) {
          return;
        }
      }
      setState(() {
        _latitudeController.text = latitude;
        _longitudeController.text = longitude;
        _acquiredLocation = fix;
        _locationError = null;
        _locationNotice = null;
      });
    } on LocationException catch (error) {
      if (!mounted) {
        return;
      }
      setState(() {
        _locationError = error.message;
      });
    } catch (_) {
      if (!mounted) {
        return;
      }
      setState(() {
        _locationError =
            "The current location could not be read. Try again or enter coordinates manually.";
      });
    } finally {
      if (mounted) {
        setState(() {
          _isLocating = false;
        });
      }
    }
  }

  void _clearAcquiredLocation() {
    setState(() {
      _acquiredLocation = null;
      _locationError = null;
      _locationNotice = null;
      _latitudeController.clear();
      _longitudeController.clear();
    });
  }

  String _acquiredLocationMessage(LocationFix fix) {
    final accuracy = fix.accuracyMeters == null
        ? ""
        : " (±${fix.accuracyMeters!.toStringAsFixed(0)} m)";
    return "Current location applied: "
        "${fix.latitude.toStringAsFixed(5)}, "
        "${fix.longitude.toStringAsFixed(5)}$accuracy. "
        "Review before submitting; nothing has been sent.";
  }

  Future<void> _captureEvidence() async {
    if (_isCapturing || _isSubmitting || _isUploadingEvidence) {
      return;
    }
    setState(() {
      _isCapturing = true;
      _evidenceCaptureError = null;
    });

    try {
      final captured = await widget.cameraService.capturePhoto();
      if (!mounted) {
        return;
      }
      if (captured != null) {
        setState(() {
          _evidence = captured;
          _evidenceCaptureError = null;
          _evidenceUploadFailed = false;
        });
      }
    } on CameraCaptureException catch (error) {
      if (!mounted) {
        return;
      }
      setState(() {
        _evidenceCaptureError = error.message;
      });
    } catch (_) {
      if (!mounted) {
        return;
      }
      setState(() {
        _evidenceCaptureError =
            "The camera could not complete the capture. Try again or submit without a photo.";
      });
    } finally {
      if (mounted) {
        setState(() {
          _isCapturing = false;
        });
      }
    }
  }

  void _removeEvidence() {
    if (_isSubmitting || _isUploadingEvidence) {
      return;
    }
    setState(() {
      _evidence = null;
      _evidenceCaptureError = null;
      _evidenceUploadFailed = false;
    });
  }

  Future<void> _submit() async {
    if (!_formKey.currentState!.validate()) {
      return;
    }

    if (_requiresAuthentication) {
      if (widget.sessionManager.accessToken == null) {
        setState(() {
          _feedbackIsError = true;
          _feedbackIsWarning = false;
          _feedbackMessage =
              "Sign in with a citizen account before submitting a report.";
          _canViewStatus = false;
        });
        return;
      }
      // The session manager owns the clock used for expiry decisions, so the
      // form does not use a second, inconsistent time source.
      if (!widget.sessionManager.isAuthenticated) {
        await widget.sessionManager.handleUnauthorized();
        return;
      }
    }

    if (_evidenceUploadFailed && _evidence != null && _reference != null) {
      setState(() {
        _feedbackIsError = false;
        _feedbackIsWarning = true;
        _feedbackMessage =
            "The previous report's photo is still pending. Retry or discard it before submitting another report; a new submission would create a second report.";
      });
      return;
    }

    final latText = _latitudeController.text.trim();
    final lonText = _longitudeController.text.trim();
    double? latitude;
    double? longitude;

    if (latText.isNotEmpty || lonText.isNotEmpty) {
      if (latText.isEmpty || lonText.isEmpty) {
        setState(() {
          _feedbackIsError = true;
          _feedbackIsWarning = false;
          _feedbackMessage =
              "Both latitude and longitude must be provided together, or leave both empty.";
          _canViewStatus = false;
        });
        return;
      }
      latitude = double.tryParse(latText);
      longitude = double.tryParse(lonText);
      if (latitude == null ||
          !latitude.isFinite ||
          latitude < -90.0 ||
          latitude > 90.0) {
        setState(() {
          _feedbackIsError = true;
          _feedbackIsWarning = false;
          _feedbackMessage =
              "Latitude must be a valid number between -90 and 90.";
          _canViewStatus = false;
        });
        return;
      }
      if (longitude == null ||
          !longitude.isFinite ||
          longitude < -180.0 ||
          longitude > 180.0) {
        setState(() {
          _feedbackIsError = true;
          _feedbackIsWarning = false;
          _feedbackMessage =
              "Longitude must be a valid number between -180 and 180.";
          _canViewStatus = false;
        });
        return;
      }
    }

    final evidenceToUpload = _isDemo ? null : _evidence;
    if (evidenceToUpload != null &&
        evidenceToUpload.byteSize > maxEvidenceBytes) {
      setState(() {
        _feedbackIsError = true;
        _feedbackIsWarning = false;
        _feedbackMessage =
            "The photo is larger than ${formatByteSize(maxEvidenceBytes)}. Remove or retake it before submitting.";
        _canViewStatus = false;
      });
      return;
    }

    setState(() {
      _isSubmitting = true;
      _feedbackMessage = null;
      _feedbackIsError = false;
      _feedbackIsWarning = false;
      _reference = null;
      _canViewStatus = false;
      _evidenceUploadFailed = false;
      _evidenceUploadProgress = null;
    });

    try {
      final response = await widget.gateway.submit(
        draft: ReportDraft(
          category: _incidentType.apiValue,
          description: _descriptionController.text.trim(),
          locationText: _locationController.text.trim(),
          latitude: latitude,
          longitude: longitude,
        ),
        accessToken: widget.sessionManager.accessToken,
      );

      if (!mounted) {
        return;
      }
      if (!response.simulated) {
        widget.sessionManager.recordSubmission(response.reference);
      }
      setState(() {
        _feedbackIsError = false;
        _feedbackIsWarning = false;
        _reference = response.reference;
        _canViewStatus = !response.simulated && response.reference.isNotEmpty;
        if (response.simulated) {
          _feedbackMessage =
              "SIMULATION — NOT SENT. Local demonstration reference: ${response.reference}. Nothing was sent to a server and no emergency service was contacted.";
          _evidence = null;
        } else if (evidenceToUpload != null) {
          _feedbackMessage =
              "Operational report submitted and recorded as unverified. Reference: ${response.reference}. Uploading photo evidence…";
        } else {
          _feedbackMessage =
              "Operational report submitted and recorded as unverified. It does not trigger emergency services. Reference: ${response.reference}";
        }
        _descriptionController.clear();
        _locationController.clear();
        _latitudeController.clear();
        _longitudeController.clear();
        _locationNotice = null;
        _acquiredLocation = null;
        _locationError = null;
      });

      if (!response.simulated && evidenceToUpload != null) {
        await _uploadEvidence(response.reference, evidenceToUpload);
      }
    } on ReportGatewayException catch (error) {
      if (!mounted) {
        return;
      }
      if (error.isUnauthorized) {
        await widget.sessionManager.handleUnauthorized();
        return;
      }
      final duplicateReference = error.incidentId;
      if (error.isDuplicate) {
        if (duplicateReference != null) {
          widget.sessionManager.recordSubmission(duplicateReference);
        }
        setState(() {
          _feedbackIsError = false;
          _feedbackIsWarning = false;
          _reference = duplicateReference;
          _canViewStatus = duplicateReference != null;
          _feedbackMessage = duplicateReference == null
              ? "An identical report was submitted recently, but the existing reference was not returned. Submit a new report only if this one is different."
              : "This report matches an existing report submitted recently. Its reference has been preserved: $duplicateReference. No second report was created.";
        });
        if (duplicateReference != null && evidenceToUpload != null) {
          await _uploadEvidence(duplicateReference, evidenceToUpload);
        }
        return;
      }
      if (error.statusCode == null && widget.syncService != null) {
        await widget.syncService!.enqueueForSync(
          draft: ReportDraft(
            category: _incidentType.apiValue,
            description: _descriptionController.text.trim(),
            locationText: _locationController.text.trim(),
            latitude: latitude,
            longitude: longitude,
          ),
          evidence: evidenceToUpload,
          autoSync: false,
        );
        setState(() {
          _feedbackIsError = false;
          _feedbackIsWarning = true;
          _feedbackMessage =
              "Network unreachable. Report saved to offline queue with status: Pending synchronization. It will automatically submit once connectivity is restored.";
          _descriptionController.clear();
          _locationController.clear();
          _latitudeController.clear();
          _longitudeController.clear();
          _locationNotice = null;
          _acquiredLocation = null;
          _locationError = null;
          _evidence = null;
          _canViewStatus = false;
        });
        return;
      }
      setState(() {
        _feedbackIsError = true;
        _feedbackIsWarning = false;
        _feedbackMessage = error.message;
        _canViewStatus = false;
      });
    } finally {
      if (mounted) {
        setState(() {
          _isSubmitting = false;
        });
      }
    }
  }

  Future<void> _saveDraft() async {
    final desc = _descriptionController.text.trim();
    if (desc.isEmpty) {
      setState(() {
        _feedbackIsError = true;
        _feedbackIsWarning = false;
        _feedbackMessage = "Enter a description before saving a draft.";
      });
      return;
    }
    final latText = _latitudeController.text.trim();
    final lonText = _longitudeController.text.trim();
    double? latitude;
    double? longitude;
    if (latText.isNotEmpty && lonText.isNotEmpty) {
      latitude = double.tryParse(latText);
      longitude = double.tryParse(lonText);
    }

    final draft = ReportDraft(
      category: _incidentType.apiValue,
      description: desc,
      locationText: _locationController.text.trim(),
      latitude: latitude,
      longitude: longitude,
    );

    if (widget.syncService != null) {
      await widget.syncService!.saveDraft(
        draft: draft,
        evidence: _evidence,
      );
      setState(() {
        _feedbackIsError = false;
        _feedbackIsWarning = false;
        _feedbackMessage = "Report draft saved locally with status: Draft.";
      });
    }
  }

  Future<void> _uploadEvidence(
    String reference,
    CapturedEvidence evidence,
  ) async {
    final accessToken = widget.sessionManager.accessToken;
    if (accessToken == null || accessToken.isEmpty) {
      await widget.sessionManager.handleUnauthorized();
      return;
    }

    setState(() {
      _isUploadingEvidence = true;
      _evidenceUploadFailed = false;
      _evidenceUploadProgress = 0;
      _feedbackIsError = false;
      _feedbackIsWarning = false;
      _feedbackMessage =
          "Report recorded. Uploading photo evidence… Reference: $reference";
    });

    try {
      await widget.evidenceRepository.uploadEvidence(
        incidentId: reference,
        accessToken: accessToken,
        bytes: evidence.bytes,
        contentType: evidence.mediaType.contentType,
        onProgress: (sent, total) {
          if (!mounted || total <= 0) {
            return;
          }
          setState(() {
            _evidenceUploadProgress = (sent / total).clamp(0.0, 1.0);
          });
        },
      );
      if (!mounted) {
        return;
      }
      setState(() {
        _evidence = null;
        _evidenceUploadFailed = false;
        _evidenceUploadProgress = null;
        _feedbackIsError = false;
        _feedbackIsWarning = false;
        _feedbackMessage =
            "Operational report submitted. Photo evidence was uploaded and attached. Reference: $reference";
      });
    } on ApiException catch (error) {
      if (!mounted) {
        return;
      }
      if (error.isUnauthorized) {
        await widget.sessionManager.handleUnauthorized();
        return;
      }
      _showEvidenceUploadFailure(reference, error.message);
    } catch (_) {
      if (!mounted) {
        return;
      }
      _showEvidenceUploadFailure(
        reference,
        "The photo could not be uploaded. Check the connection and retry.",
      );
    } finally {
      if (mounted) {
        setState(() {
          _isUploadingEvidence = false;
          _evidenceUploadProgress = null;
        });
      }
    }
  }

  void _showEvidenceUploadFailure(String reference, String reason) {
    setState(() {
      _evidenceUploadFailed = true;
      _feedbackIsError = false;
      _feedbackIsWarning = true;
      _feedbackMessage =
          "Operational report submitted and recorded as unverified. Reference: $reference. The photo evidence was NOT uploaded: $reason The report exists; retry the photo upload only, which will not create another report.";
    });
  }

  Future<void> _retryEvidenceUpload() async {
    final reference = _reference;
    final evidence = _evidence;
    if (reference == null ||
        evidence == null ||
        _isSubmitting ||
        _isUploadingEvidence) {
      return;
    }
    setState(() {
      _isSubmitting = true;
    });
    try {
      await _uploadEvidence(reference, evidence);
    } finally {
      if (mounted) {
        setState(() {
          _isSubmitting = false;
        });
      }
    }
  }

  void _discardPendingEvidence() {
    if (_isSubmitting || _isUploadingEvidence || _reference == null) {
      return;
    }
    setState(() {
      _evidence = null;
      _evidenceUploadFailed = false;
      _evidenceUploadProgress = null;
      _feedbackIsError = false;
      _feedbackIsWarning = false;
      _feedbackMessage =
          "Pending photo discarded. The operational report remains submitted with reference: $_reference";
    });
  }

  @override
  Widget build(BuildContext context) {
    final feedbackColor = _feedbackIsError
        ? AppColors.error
        : _feedbackIsWarning
        ? AppColors.warning
        : _isDemo
        ? AppColors.warning
        : AppColors.accent;
    final feedbackBackground = _feedbackIsError
        ? const Color(0x1AFF5B65)
        : _feedbackIsWarning
        ? const Color(0x1FE0A24E)
        : _isDemo
        ? const Color(0x1FE0A24E)
        : const Color(0x1F68C4E2);

    return SafeArea(
      key: const Key("reportScreen"),
      child: PageWidth(
        child: ListView(
          padding: const EdgeInsets.fromLTRB(20, 18, 20, 32),
          children: [
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                Chip(
                  key: const Key("modeBanner"),
                  label: Text(
                    _isDemo
                        ? "STANDALONE DEMO · SIMULATION ONLY · NOTHING IS SENT"
                        : "PROTOTYPE · NO LIVE EMERGENCY DISPATCH",
                  ),
                  labelStyle: const TextStyle(
                    color: AppColors.demo,
                    fontWeight: FontWeight.w700,
                    fontSize: 11,
                  ),
                  side: const BorderSide(color: Color(0xFF7A5420)),
                ),
                if (!_isDemo && _requiresAuthentication)
                  const StatusBadge(label: "AUTHENTICATED"),
              ],
            ),
            const SizedBox(height: 16),
            const Text(
              "Report an observed incident",
              style: TextStyle(fontSize: 24, fontWeight: FontWeight.w800),
            ),
            const SizedBox(height: 8),
            Text(
              _isDemo
                  ? "This standalone demonstration simulates a citizen report. Nothing is sent to a server and no emergency service is notified."
                  : "This prototype sends an operational report to the RESQNET API only. Submitted reports start unverified and never trigger emergency dispatch.",
              style: const TextStyle(
                color: AppColors.textSecondary,
                height: 1.45,
              ),
            ),
            if (!_isDemo) ...[
              const SizedBox(height: 14),
              if (widget.apiBaseUrl != null)
                Text(
                  "API: ${widget.apiBaseUrl}",
                  style: const TextStyle(
                    fontSize: 12,
                    color: AppColors.muted,
                  ),
                ),
              const SizedBox(height: 6),
              Text(
                widget.sessionManager.email == null
                    ? "Authenticated citizen session required."
                    : "Signed in as ${widget.sessionManager.email}",
                style: const TextStyle(
                  fontSize: 12.5,
                  color: AppColors.accent,
                  fontWeight: FontWeight.w600,
                ),
              ),
            ],
            if (!_isDemo &&
                widget.syncService != null &&
                widget.syncService!.pendingCount > 0) ...[
              const SizedBox(height: 14),
              Container(
                key: const Key("offlineSyncQueueBanner"),
                padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
                decoration: BoxDecoration(
                  color: const Color(0x1FE0A24E),
                  borderRadius: BorderRadius.circular(10),
                  border: Border.all(color: const Color(0xFF5A3E16)),
                ),
                child: Row(
                  children: [
                    const Icon(Icons.cloud_off, size: 20, color: Color(0xFFFFE2A8)),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Text(
                        "${widget.syncService!.pendingCount} report(s) pending synchronization",
                        style: const TextStyle(
                          color: Color(0xFFFFE2A8),
                          fontSize: 12.5,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                    ),
                    TextButton(
                      key: const Key("syncNowButton"),
                      onPressed: widget.syncService!.isSyncing
                          ? null
                          : () => widget.syncService!.syncAll(),
                      child: Text(
                        widget.syncService!.isSyncing ? "Syncing…" : "Sync now",
                        style: const TextStyle(fontSize: 12),
                      ),
                    ),
                  ],
                ),
              ),
            ],
            const SizedBox(height: 20),
            Form(
              key: _formKey,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  DropdownButtonFormField<IncidentType>(
                    initialValue: _incidentType,
                    isExpanded: true,
                    borderRadius: BorderRadius.circular(12),
                    dropdownColor: AppColors.surfaceRaised,
                    decoration: const InputDecoration(
                      labelText: "Incident type",
                    ),
                    items: IncidentType.values
                        .map(
                          (type) => DropdownMenuItem(
                            value: type,
                            child: Text(type.label),
                          ),
                        )
                        .toList(),
                    onChanged: _isSubmitting
                        ? null
                        : (value) {
                            if (value != null) {
                              setState(() {
                                _incidentType = value;
                              });
                            }
                          },
                  ),
                  const SizedBox(height: 16),
                  TextFormField(
                    key: const Key("descriptionField"),
                    controller: _descriptionController,
                    enabled: !_isSubmitting,
                    minLines: 4,
                    maxLines: 6,
                    maxLength: 1000,
                    textInputAction: TextInputAction.newline,
                    decoration: const InputDecoration(
                      labelText: "What did you observe?",
                      hintText:
                          "Describe the flood or waterlogging situation.",
                    ),
                    validator: (value) {
                      if (value == null || value.trim().length < 10) {
                        return "Enter at least 10 characters.";
                      }
                      return null;
                    },
                  ),
                  const SizedBox(height: 8),
                  TextFormField(
                    key: const Key("locationField"),
                    controller: _locationController,
                    enabled: !_isSubmitting,
                    maxLength: 200,
                    decoration: const InputDecoration(
                      labelText: "Location text (optional)",
                      hintText: "For example, Central Underpass",
                    ),
                  ),
                  if (_locationNotice != null) ...[
                    const SizedBox(height: 12),
                    InlineNotice(
                      key: const Key("reportGlobeLocationNotice"),
                      message: _locationNotice!,
                    ),
                  ],
                  const SizedBox(height: 12),
                  Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Expanded(
                        child: TextFormField(
                          key: const Key("latitudeField"),
                          controller: _latitudeController,
                          enabled: !_isSubmitting,
                          onChanged: (_) => _onCoordinatesChanged(),
                          keyboardType:
                              const TextInputType.numberWithOptions(
                                decimal: true,
                                signed: true,
                              ),
                          decoration: const InputDecoration(
                            labelText: "Latitude (WGS84)",
                            hintText: "e.g. 12.9716",
                          ),
                          validator: (value) {
                            final val = value?.trim() ?? "";
                            final other = _longitudeController.text.trim();
                            if (val.isEmpty && other.isNotEmpty) {
                              return "Required with lon";
                            }
                            if (val.isNotEmpty) {
                              final num = double.tryParse(val);
                              if (num == null ||
                                  !num.isFinite ||
                                  num < -90.0 ||
                                  num > 90.0) {
                                return "-90.0 to 90.0";
                              }
                            }
                            return null;
                          },
                        ),
                      ),
                      const SizedBox(width: 12),
                      Expanded(
                        child: TextFormField(
                          key: const Key("longitudeField"),
                          controller: _longitudeController,
                          enabled: !_isSubmitting,
                          onChanged: (_) => _onCoordinatesChanged(),
                          keyboardType:
                              const TextInputType.numberWithOptions(
                                decimal: true,
                                signed: true,
                              ),
                          decoration: const InputDecoration(
                            labelText: "Longitude (WGS84)",
                            hintText: "e.g. 77.5946",
                          ),
                          validator: (value) {
                            final val = value?.trim() ?? "";
                            final other = _latitudeController.text.trim();
                            if (val.isEmpty && other.isNotEmpty) {
                              return "Required with lat";
                            }
                            if (val.isNotEmpty) {
                              final num = double.tryParse(val);
                              if (num == null ||
                                  !num.isFinite ||
                                  num < -180.0 ||
                                  num > 180.0) {
                                return "-180.0 to 180.0";
                              }
                            }
                            return null;
                          },
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 6),
                  const Text(
                    "Optional GPS point. Use the device location or enter valid WGS84 coordinates; nothing is sent until you submit.",
                    style: TextStyle(fontSize: 12, color: AppColors.muted),
                  ),
                  const SizedBox(height: 10),
                  if (_isDemo)
                    const InlineNotice(
                      key: Key("demoCaptureNotice"),
                      message:
                          "Current-location capture and photo evidence are disabled in Demo mode. Demo requests no location or camera permission and sends nothing.",
                      tone: NoticeTone.demo,
                    )
                  else ...[
                    Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: [
                        OutlinedButton.icon(
                          key: const Key("useCurrentLocationButton"),
                          onPressed: _isSubmitting || _isLocating
                              ? null
                              : _captureCurrentLocation,
                          icon: _isLocating
                              ? const SizedBox(
                                  width: 16,
                                  height: 16,
                                  child: CircularProgressIndicator(
                                    strokeWidth: 2,
                                  ),
                                )
                              : const Icon(Icons.my_location, size: 18),
                          label: Text(
                            _isLocating
                                ? "Getting location…"
                                : "Use my current location",
                          ),
                        ),
                        if (_acquiredLocation != null)
                          TextButton(
                            key: const Key("clearLocationButton"),
                            onPressed: _isSubmitting
                                ? null
                                : _clearAcquiredLocation,
                            child: const Text("Clear GPS point"),
                          ),
                      ],
                    ),
                    if (_isLocating) ...[
                      const SizedBox(height: 8),
                      const LinearProgressIndicator(
                        key: Key("locationProgress"),
                      ),
                    ],
                    if (_acquiredLocation != null) ...[
                      const SizedBox(height: 10),
                      InlineNotice(
                        key: const Key("gpsAcquiredNotice"),
                        message: _acquiredLocationMessage(_acquiredLocation!),
                      ),
                    ],
                    if (_locationError != null) ...[
                      const SizedBox(height: 10),
                      InlineNotice(
                        key: const Key("locationErrorNotice"),
                        message: _locationError!,
                        tone: NoticeTone.danger,
                      ),
                    ],
                  ],
                  const SizedBox(height: 18),
                  const Divider(),
                  const SizedBox(height: 14),
                  const AppSectionHeader(
                    title: "Photo evidence (optional)",
                    subtitle:
                        "Camera only. The photo is uploaded only after the report is accepted. JPEG or PNG, up to 5 MB.",
                  ),
                  const SizedBox(height: 10),
                  if (_isDemo)
                    const Text(
                      "Photo evidence is unavailable in Demo mode.",
                      style: TextStyle(
                        fontSize: 12,
                        color: AppColors.muted,
                      ),
                    )
                  else if (_evidence == null) ...[
                    OutlinedButton.icon(
                      key: const Key("captureEvidenceButton"),
                      onPressed: _isSubmitting || _isCapturing
                          ? null
                          : _captureEvidence,
                      icon: _isCapturing
                          ? const SizedBox(
                              width: 16,
                              height: 16,
                              child: CircularProgressIndicator(strokeWidth: 2),
                            )
                          : const Icon(Icons.photo_camera_outlined, size: 18),
                      label: Text(
                        _isCapturing ? "Opening camera…" : "Take photo",
                      ),
                    ),
                  ] else ...[
                    ClipRRect(
                      borderRadius: BorderRadius.circular(12),
                      child: Image.memory(
                        _evidence!.bytes,
                        key: const Key("evidencePreview"),
                        height: 180,
                        width: double.infinity,
                        fit: BoxFit.cover,
                        gaplessPlayback: true,
                        errorBuilder: (context, error, stackTrace) =>
                            const SizedBox(
                              height: 120,
                              child: Center(
                                child: Text(
                                  "The captured photo cannot be previewed.",
                                  style: TextStyle(color: AppColors.muted),
                                ),
                              ),
                            ),
                      ),
                    ),
                    const SizedBox(height: 8),
                    Text(
                      _reference == null || _isSubmitting || _isUploadingEvidence
                          ? "${_evidence!.mediaType.label} · ${_evidence!.sizeLabel}. "
                                "Held in memory only until accepted for upload."
                          : "${_evidence!.mediaType.label} · ${_evidence!.sizeLabel}. "
                                "The previous report is already submitted; this photo is held in memory and uploaded only if you submit another report.",
                      style: const TextStyle(
                        fontSize: 12,
                        color: AppColors.muted,
                      ),
                    ),
                    if (_evidenceEditable) ...[
                      const SizedBox(height: 8),
                      Wrap(
                        spacing: 8,
                        runSpacing: 8,
                        children: [
                          OutlinedButton(
                            key: const Key("retakeEvidenceButton"),
                            onPressed: _isSubmitting || _isCapturing
                                ? null
                                : _captureEvidence,
                            child: const Text("Retake"),
                          ),
                          TextButton(
                            key: const Key("removeEvidenceButton"),
                            onPressed: _isSubmitting ? null : _removeEvidence,
                            child: const Text("Remove photo"),
                          ),
                        ],
                      ),
                    ],
                  ],
                  if (_evidenceCaptureError != null) ...[
                    const SizedBox(height: 10),
                    InlineNotice(
                      key: const Key("evidenceCaptureError"),
                      message: _evidenceCaptureError!,
                      tone: NoticeTone.danger,
                    ),
                  ],
                  const SizedBox(height: 18),
                  FilledButton(
                    key: const Key("submitButton"),
                    onPressed: _isSubmitting || _isLocating || _isCapturing
                        ? null
                        : _submit,
                    child: Text(
                      _isUploadingEvidence
                          ? "Uploading photo…"
                          : _isSubmitting
                          ? _isDemo
                                ? "Simulating report…"
                                : "Submitting report…"
                          : _isDemo
                          ? "Simulate report submission"
                          : "Submit report",
                    ),
                  ),
                  if (!_isDemo && widget.syncService != null) ...[
                    const SizedBox(height: 10),
                    OutlinedButton(
                      key: const Key("saveDraftButton"),
                      onPressed: _isSubmitting || _isLocating || _isCapturing
                          ? null
                          : _saveDraft,
                      child: const Text("Save as draft"),
                    ),
                  ],
                ],
              ),
            ),
            if (_feedbackMessage != null) ...[
              const SizedBox(height: 20),
              Semantics(
                liveRegion: true,
                child: Container(
                  key: const Key("reportFeedback"),
                  padding: const EdgeInsets.all(16),
                  decoration: BoxDecoration(
                    border: Border.all(color: feedbackColor),
                    borderRadius: BorderRadius.circular(14),
                    color: feedbackBackground,
                    boxShadow: const [
                      BoxShadow(
                        color: Color(0x24000000),
                        blurRadius: 10,
                        offset: Offset(0, 3),
                      ),
                    ],
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        _feedbackMessage!,
                        style: TextStyle(
                          color: feedbackColor,
                          height: 1.45,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                      if (_isUploadingEvidence) ...[
                        const SizedBox(height: 10),
                        LinearProgressIndicator(
                          key: const Key("evidenceUploadProgress"),
                          value: _evidenceUploadProgress,
                        ),
                        const SizedBox(height: 6),
                        Text(
                          _evidenceUploadProgress == null
                              ? "Uploading photo evidence…"
                              : "${(_evidenceUploadProgress! * 100).round()}% uploaded",
                          style: const TextStyle(
                            fontSize: 12,
                            color: AppColors.textSecondary,
                          ),
                        ),
                      ],
                      if (_evidenceUploadFailed &&
                          _reference != null &&
                          _evidence != null) ...[
                        const SizedBox(height: 10),
                        Wrap(
                          spacing: 8,
                          runSpacing: 8,
                          children: [
                            OutlinedButton(
                              key: const Key("retryEvidenceUploadButton"),
                              onPressed:
                                  _isSubmitting || _isUploadingEvidence
                                  ? null
                                  : _retryEvidenceUpload,
                              child: const Text("Retry photo upload"),
                            ),
                            TextButton(
                              key: const Key("discardPendingEvidenceButton"),
                              onPressed: _isSubmitting || _isUploadingEvidence
                                  ? null
                                  : _discardPendingEvidence,
                              child: const Text("Discard photo"),
                            ),
                          ],
                        ),
                      ],
                      if (_canViewStatus && _reference != null) ...[
                        const SizedBox(height: 10),
                        OutlinedButton(
                          key: const Key("viewStatusButton"),
                          onPressed: () => widget.onViewStatus(_reference!),
                          child: const Text("View public status"),
                        ),
                      ],
                    ],
                  ),
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}
