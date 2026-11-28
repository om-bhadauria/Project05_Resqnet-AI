import "dart:async";

import "package:flutter/foundation.dart";
import "package:resqnet_citizen/models/captured_evidence.dart";
import "package:resqnet_citizen/models/offline_report.dart";
import "package:resqnet_citizen/models/report.dart";
import "package:resqnet_citizen/services/incident_evidence_repository.dart";
import "package:resqnet_citizen/services/offline_report_store.dart";
import "package:resqnet_citizen/services/session_manager.dart";

/// Coordinates offline report persistence, queuing, retry logic, and synchronization.
class ReportSyncService extends ChangeNotifier {
  ReportSyncService({
    required this.store,
    required this.gateway,
    required this.sessionManager,
    required this.evidenceRepository,
  });

  final OfflineReportStore store;
  final ReportGateway gateway;
  final SessionManager sessionManager;
  final IncidentEvidenceRepository evidenceRepository;

  final List<OfflineReport> _reports = [];
  bool _isSyncing = false;
  bool _isInitialized = false;
  String? _lastError;

  List<OfflineReport> get reports => List.unmodifiable(_reports);

  List<OfflineReport> get pendingReports =>
      _reports
          .where(
            (r) =>
                r.status == OfflineReportStatus.pendingSync ||
                r.status == OfflineReportStatus.failedSync ||
                (r.status == OfflineReportStatus.submitted &&
                    r.hasPhoto &&
                    r.photoStatus == OfflinePhotoStatus.failed),
          )
          .toList();

  List<OfflineReport> get drafts =>
      _reports.where((r) => r.status == OfflineReportStatus.draft).toList();

  int get pendingCount => pendingReports.length;
  bool get isSyncing => _isSyncing;
  bool get isInitialized => _isInitialized;
  String? get lastError => _lastError;

  Future<void> initialize() async {
    if (_isInitialized) {
      return;
    }
    _reports.clear();
    final loaded = await store.loadAll();
    _reports.addAll(loaded);
    _isInitialized = true;
    notifyListeners();
  }

  OfflineReport? getReport(String id) {
    try {
      return _reports.firstWhere((r) => r.id == id);
    } catch (_) {
      return null;
    }
  }

  Future<OfflineReport> saveDraft({
    required ReportDraft draft,
    CapturedEvidence? evidence,
    String? id,
  }) async {
    final reportId = id ?? "draft_${DateTime.now().millisecondsSinceEpoch}";
    final existing = getReport(reportId);

    OfflineReport report;
    if (existing != null) {
      report = existing.copyWith(
        category: draft.category,
        description: draft.description,
        locationText: draft.locationText,
        latitude: draft.latitude,
        longitude: draft.longitude,
        status: OfflineReportStatus.draft,
        syncError: null,
      );
    } else {
      report = OfflineReport.fromDraft(
        draft,
        id: reportId,
        status: OfflineReportStatus.draft,
        evidence: evidence,
      );
    }

    _upsertInMemory(report);
    await store.save(report);
    notifyListeners();
    return report;
  }

  Future<OfflineReport> enqueueForSync({
    required ReportDraft draft,
    CapturedEvidence? evidence,
    String? id,
    bool autoSync = true,
  }) async {
    final reportId = id ?? "report_${DateTime.now().millisecondsSinceEpoch}";
    final existing = getReport(reportId);

    OfflineReport report;
    if (existing != null) {
      report = existing.copyWith(
        category: draft.category,
        description: draft.description,
        locationText: draft.locationText,
        latitude: draft.latitude,
        longitude: draft.longitude,
        status: OfflineReportStatus.pendingSync,
        syncError: null,
      );
    } else {
      report = OfflineReport.fromDraft(
        draft,
        id: reportId,
        status: OfflineReportStatus.pendingSync,
        evidence: evidence,
      );
    }

    _upsertInMemory(report);
    await store.save(report);
    notifyListeners();

    if (autoSync && sessionManager.isAuthenticated) {
      unawaited(syncReport(report.id));
    }

    return report;
  }

  Future<bool> syncReport(String reportId) async {
    final initial = getReport(reportId);
    if (initial == null) {
      return false;
    }
    var report = initial;

    if (!sessionManager.isAuthenticated) {
      report = report.copyWith(
        status: OfflineReportStatus.failedSync,
        syncError: "Sign-in required to synchronize.",
      );
      _upsertInMemory(report);
      await store.save(report);
      notifyListeners();
      return false;
    }

    final token = sessionManager.accessToken;
    if (token == null || token.isEmpty) {
      return false;
    }

    _isSyncing = true;
    notifyListeners();

    try {
      // 1. Submit the incident report if not yet recorded on server
      if (report.serverReference == null) {
        try {
          final result = await gateway.submit(
            draft: report.toDraft(),
            accessToken: token,
          );
          report = report.copyWith(
            status: OfflineReportStatus.submitted,
            serverReference: result.reference,
            clearSyncError: true,
            retryCount: report.retryCount + 1,
          );
          if (!result.simulated && result.reference.isNotEmpty) {
            sessionManager.recordSubmission(result.reference);
          }
        } on ReportGatewayException catch (error) {
          if (error.isDuplicate) {
            final existingRef = error.incidentId ?? "duplicate_recorded";
            report = report.copyWith(
              status: OfflineReportStatus.submitted,
              serverReference: existingRef,
              clearSyncError: true,
            );
            sessionManager.recordSubmission(existingRef);
          } else if (error.isUnauthorized) {
            await sessionManager.handleUnauthorized();
            report = report.copyWith(
              status: OfflineReportStatus.failedSync,
              syncError: "Your session expired. Please sign in again.",
              retryCount: report.retryCount + 1,
            );
            _upsertInMemory(report);
            await store.save(report);
            return false;
          } else {
            report = report.copyWith(
              status: OfflineReportStatus.failedSync,
              syncError: error.message,
              retryCount: report.retryCount + 1,
            );
            _upsertInMemory(report);
            await store.save(report);
            return false;
          }
        } catch (error) {
          report = report.copyWith(
            status: OfflineReportStatus.failedSync,
            syncError: error.toString(),
            retryCount: report.retryCount + 1,
          );
          _upsertInMemory(report);
          await store.save(report);
          return false;
        }
      }

      // 2. Upload photo evidence if pending and server reference exists
      if (report.serverReference != null &&
          report.hasPhoto &&
          report.photoStatus != OfflinePhotoStatus.uploaded) {
        final photoBytes = report.photoBytes;
        if (photoBytes != null && photoBytes.isNotEmpty) {
          try {
            await evidenceRepository.uploadEvidence(
              incidentId: report.serverReference!,
              accessToken: token,
              bytes: photoBytes,
              contentType: report.photoContentType ?? "image/jpeg",
            );
            report = report.copyWith(
              photoStatus: OfflinePhotoStatus.uploaded,
              clearSyncError: true,
            );
          } catch (error) {
            report = report.copyWith(
              photoStatus: OfflinePhotoStatus.failed,
              syncError: "Report submitted, photo upload failed: $error",
            );
          }
        }
      }

      _upsertInMemory(report);
      await store.save(report);
      return report.status == OfflineReportStatus.submitted;
    } finally {
      _isSyncing = false;
      notifyListeners();
    }
  }

  Future<void> retryReport(String reportId) async {
    var report = getReport(reportId);
    if (report == null) {
      return;
    }
    report = report.copyWith(
      status: report.serverReference == null
          ? OfflineReportStatus.pendingSync
          : OfflineReportStatus.submitted,
      clearSyncError: true,
      photoStatus: report.hasPhoto && report.photoStatus == OfflinePhotoStatus.failed
          ? OfflinePhotoStatus.pending
          : report.photoStatus,
    );
    _upsertInMemory(report);
    await store.save(report);
    notifyListeners();
    await syncReport(reportId);
  }

  Future<void> syncAll() async {
    if (_isSyncing) {
      return;
    }
    final toSync = List<OfflineReport>.from(pendingReports);
    for (final r in toSync) {
      await syncReport(r.id);
    }
  }

  Future<void> deleteReport(String id) async {
    _reports.removeWhere((r) => r.id == id);
    await store.remove(id);
    notifyListeners();
  }

  Future<void> clearCompleted() async {
    final completedIds = _reports
        .where(
          (r) =>
              r.status == OfflineReportStatus.submitted &&
              (!r.hasPhoto || r.photoStatus == OfflinePhotoStatus.uploaded),
        )
        .map((r) => r.id)
        .toList();

    for (final id in completedIds) {
      await deleteReport(id);
    }
  }

  void _upsertInMemory(OfflineReport report) {
    final idx = _reports.indexWhere((r) => r.id == report.id);
    if (idx >= 0) {
      _reports[idx] = report;
    } else {
      _reports.add(report);
    }
  }
}
