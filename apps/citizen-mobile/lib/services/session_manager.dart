import "package:flutter/foundation.dart";
import "package:resqnet_citizen/models/report.dart";
import "package:resqnet_citizen/models/session.dart";
import "package:resqnet_citizen/services/session_store.dart";

enum SessionStatus { restoring, signedOut, signedIn }

/// Owns the citizen session lifecycle.
///
/// Logout is local: the backend exposes no revocation route, so this class
/// never claims that signing out invalidates the token server-side.
class SessionManager extends ChangeNotifier {
  SessionManager({
    required this.gateway,
    required this.store,
    DateTime Function()? clock,
  }) : _clock = clock ?? DateTime.now;

  final ReportGateway gateway;
  final SessionStore store;
  final DateTime Function() _clock;

  SessionStatus _status = SessionStatus.restoring;
  CitizenSession? _session;
  String? _notice;
  String? _lastSubmissionReference;
  bool _storageWarning = false;
  bool _isSigningIn = false;
  bool _restoreStarted = false;

  SessionStatus get status => _status;
  CitizenSession? get session => _session;
  String? get accessToken => _session?.accessToken;
  String? get email => _session?.email;
  DateTime? get expiresAt => _session?.expiresAt;
  String? get notice => _notice;
  String? get lastSubmissionReference => _lastSubmissionReference;
  bool get storageWarning => _storageWarning;
  bool get isSigningIn => _isSigningIn;
  bool get isRestored => _restoreStarted;
  bool get isAuthenticated =>
      _session != null && !_session!.isExpiredAt(_clock());

  Future<void> restore() async {
    if (_restoreStarted) {
      return;
    }
    _restoreStarted = true;
    _status = SessionStatus.restoring;
    notifyListeners();

    try {
      final stored = await store.read();
      if (stored == null) {
        _status = SessionStatus.signedOut;
        notifyListeners();
        return;
      }
      if (stored.role != "citizen") {
        await _clearStoreSafely();
        _notice = "The saved session is not valid. Sign in again.";
        _status = SessionStatus.signedOut;
        notifyListeners();
        return;
      }
      if (stored.isExpiredAt(_clock())) {
        await _clearStoreSafely();
        _notice = "Your saved session expired. Sign in again.";
        _status = SessionStatus.signedOut;
        notifyListeners();
        return;
      }
      _session = stored;
      _status = SessionStatus.signedIn;
      _notice = null;
      notifyListeners();
    } catch (_) {
      // Storage is an external boundary: any failure (including platform or
      // keystore errors) must fail closed without surfacing internals.
      _session = null;
      _notice = "The saved session could not be restored. Sign in again.";
      _status = SessionStatus.signedOut;
      notifyListeners();
    }
  }

  /// Signs in through the existing gateway and persists the session.
  ///
  /// Throws [ReportGatewayException] on failure. If secure storage fails, the
  /// in-memory session is still usable for this process and [storageWarning]
  /// is set; the app never falls back to plaintext storage.
  Future<void> signIn({
    required String email,
    required String password,
  }) async {
    if (_isSigningIn) {
      return;
    }
    _isSigningIn = true;
    notifyListeners();
    try {
      final result = await gateway.login(email: email, password: password);
      if (result.role != "citizen") {
        throw const ReportGatewayException(
          "This account is not authorized to submit citizen reports.",
        );
      }
      final session = CitizenSession(
        accessToken: result.accessToken,
        email: result.email,
        role: result.role,
        expiresAt: _clock().add(Duration(seconds: result.expiresIn)),
      );
      _session = session;
      _status = SessionStatus.signedIn;
      _notice = null;
      _storageWarning = false;
      try {
        await store.write(session);
      } catch (_) {
        _storageWarning = true;
      }
      notifyListeners();
    } finally {
      _isSigningIn = false;
      notifyListeners();
    }
  }

  /// Local sign-out. The token is not revoked on the server.
  Future<void> signOut() async {
    _session = null;
    _lastSubmissionReference = null;
    _storageWarning = false;
    _notice =
        "Signed out on this device. The server session was not revoked.";
    _status = SessionStatus.signedOut;
    notifyListeners();
    await _clearStoreSafely();
  }

  /// Called after a 401 or a locally detected expiry.
  Future<void> handleUnauthorized({String? message}) async {
    final hadSession = _session != null;
    _session = null;
    _lastSubmissionReference = null;
    _storageWarning = false;
    _notice =
        message ??
        (hadSession
            ? "Your session expired or was rejected. Sign in again."
            : "Sign in to continue.");
    _status = SessionStatus.signedOut;
    notifyListeners();
    await _clearStoreSafely();
  }

  void recordSubmission(String reference) {
    final trimmed = reference.trim();
    if (trimmed.isEmpty) {
      return;
    }
    _lastSubmissionReference = trimmed;
    notifyListeners();
  }

  Future<void> clearNotice() async {
    if (_notice == null) {
      return;
    }
    _notice = null;
    notifyListeners();
  }

  Future<void> _clearStoreSafely() async {
    try {
      await store.clear();
    } catch (_) {
      // Local memory is already cleared; storage cleanup is best effort.
    }
  }
}
