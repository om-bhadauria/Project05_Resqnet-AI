import "dart:async";

import "package:flutter/material.dart";
import "package:resqnet_citizen/services/session_manager.dart";

/// Restores the saved session in the background and clears an expired token.
///
/// This widget never blocks or redirects: public surfaces render immediately,
/// and each protected feature owns its own sign-in prompt. The saved token is
/// still read from encrypted storage, still validated, and still cleared when
/// it expires.
class AuthGate extends StatefulWidget {
  const AuthGate({
    super.key,
    required this.sessionManager,
    required this.child,
  });

  final SessionManager sessionManager;
  final Widget child;

  @override
  State<AuthGate> createState() => _AuthGateState();
}

class _AuthGateState extends State<AuthGate> with WidgetsBindingObserver {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    widget.sessionManager.addListener(_onSessionChanged);
    unawaited(widget.sessionManager.restore());
  }

  @override
  void dispose() {
    widget.sessionManager.removeListener(_onSessionChanged);
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  void _onSessionChanged() {
    _scheduleExpiryClear();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) {
      _scheduleExpiryClear();
    }
  }

  void _scheduleExpiryClear() {
    final manager = widget.sessionManager;
    if (manager.status != SessionStatus.signedIn || manager.isAuthenticated) {
      return;
    }
    // Clear the expired token after the current build/lifecycle callback so
    // listeners are not notified while the tree is building.
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (manager.status == SessionStatus.signedIn &&
          !manager.isAuthenticated) {
        unawaited(manager.handleUnauthorized());
      }
    });
  }

  @override
  Widget build(BuildContext context) => widget.child;
}
