import "dart:convert";

import "package:flutter_secure_storage/flutter_secure_storage.dart";
import "package:resqnet_citizen/models/offline_report.dart";

abstract class OfflineReportStore {
  Future<List<OfflineReport>> loadAll();
  Future<void> save(OfflineReport report);
  Future<void> remove(String id);
  Future<void> clear();
}

class SecureOfflineReportStore implements OfflineReportStore {
  SecureOfflineReportStore({FlutterSecureStorage? storage})
    : _storage = storage ?? const FlutterSecureStorage();

  static const String key = "resqnet.citizen.offline_reports.v1";

  final FlutterSecureStorage _storage;

  @override
  Future<List<OfflineReport>> loadAll() async {
    final raw = await _storage.read(key: key);
    if (raw == null || raw.isEmpty) {
      return [];
    }
    try {
      final decoded = jsonDecode(raw);
      if (decoded is List) {
        return decoded
            .whereType<Map<String, dynamic>>()
            .map(OfflineReport.fromJson)
            .toList();
      }
    } catch (_) {
      // Malformed storage blob is treated as empty; will not crash app.
    }
    return [];
  }

  @override
  Future<void> save(OfflineReport report) async {
    final reports = await loadAll();
    final index = reports.indexWhere((r) => r.id == report.id);
    if (index >= 0) {
      reports[index] = report;
    } else {
      reports.add(report);
    }
    final raw = jsonEncode(reports.map((r) => r.toJson()).toList());
    await _storage.write(key: key, value: raw);
  }

  @override
  Future<void> remove(String id) async {
    final reports = await loadAll();
    final filtered = reports.where((r) => r.id != id).toList();
    final raw = jsonEncode(filtered.map((r) => r.toJson()).toList());
    await _storage.write(key: key, value: raw);
  }

  @override
  Future<void> clear() async {
    await _storage.delete(key: key);
  }
}

class InMemoryOfflineReportStore implements OfflineReportStore {
  InMemoryOfflineReportStore({List<OfflineReport>? initial}) {
    if (initial != null) {
      for (final r in initial) {
        _items[r.id] = r;
      }
    }
  }

  final Map<String, OfflineReport> _items = {};
  int saveCalls = 0;
  int removeCalls = 0;
  int clearCalls = 0;

  @override
  Future<List<OfflineReport>> loadAll() async {
    return _items.values.toList();
  }

  @override
  Future<void> save(OfflineReport report) async {
    saveCalls += 1;
    _items[report.id] = report;
  }

  @override
  Future<void> remove(String id) async {
    removeCalls += 1;
    _items.remove(id);
  }

  @override
  Future<void> clear() async {
    clearCalls += 1;
    _items.clear();
  }
}
