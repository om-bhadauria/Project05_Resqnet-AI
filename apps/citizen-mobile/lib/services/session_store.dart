import "dart:convert";

import "package:flutter_secure_storage/flutter_secure_storage.dart";
import "package:resqnet_citizen/models/session.dart";

abstract class SessionStore {
  Future<CitizenSession?> read();

  Future<void> write(CitizenSession session);

  Future<void> clear();
}

/// Persists the session as one encrypted blob in Android Keystore-backed
/// storage. Only the session record is stored; no password is ever written.
class SecureSessionStore implements SessionStore {
  SecureSessionStore({FlutterSecureStorage? storage})
    : _storage = storage ?? const FlutterSecureStorage();

  static const key = "resqnet.citizen.session.v1";

  final FlutterSecureStorage _storage;

  @override
  Future<CitizenSession?> read() async {
    final raw = await _storage.read(key: key);
    if (raw == null || raw.isEmpty) {
      return null;
    }
    try {
      final decoded = jsonDecode(raw);
      if (decoded is Map<String, dynamic>) {
        return CitizenSession.fromJson(decoded);
      }
    } on FormatException {
      // A malformed record is treated as absent, never surfaced.
    }
    try {
      await clear();
    } on Exception {
      // Best effort: the caller still treats the session as absent.
    }
    return null;
  }

  @override
  Future<void> write(CitizenSession session) {
    return _storage.write(key: key, value: jsonEncode(session.toJson()));
  }

  @override
  Future<void> clear() {
    return _storage.delete(key: key);
  }
}

/// In-memory store for Demo mode and tests. It is not used by the Live app.
class InMemorySessionStore implements SessionStore {
  InMemorySessionStore({CitizenSession? initial}) : _session = initial;

  CitizenSession? _session;

  int readCalls = 0;
  int writeCalls = 0;
  int clearCalls = 0;

  CitizenSession? get current => _session;

  @override
  Future<CitizenSession?> read() async {
    readCalls += 1;
    return _session;
  }

  @override
  Future<void> write(CitizenSession session) async {
    writeCalls += 1;
    _session = session;
  }

  @override
  Future<void> clear() async {
    clearCalls += 1;
    _session = null;
  }
}
