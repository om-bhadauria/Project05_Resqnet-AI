/// Process-wide guard for the in-app Demo mode.
///
/// Demo mode must never create an HTTP request, even if a future screen is
/// wired incorrectly. The API client checks this before touching its
/// transport, so the guard fails closed at the last possible boundary.
///
/// This is defense in depth, not the only control: Demo also injects
/// `SimulatedReportGateway` and an in-memory session store, and the optional
/// `demoDebug` Android flavor removes the INTERNET permission entirely.
abstract final class NetworkGuard {
  static bool _demoMode = false;

  static bool get demoMode => _demoMode;

  static void enterDemoMode() {
    _demoMode = true;
  }

  /// Called when the Demo application is disposed or by tests.
  static void exitDemoMode() {
    _demoMode = false;
  }

  static void assertNetworkAllowed() {
    if (_demoMode) {
      throw StateError(
        "Demo mode blocks all network access. No request was sent.",
      );
    }
  }
}
