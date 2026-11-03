import "package:flutter/material.dart";
import "package:resqnet_citizen/app/theme.dart";
import "package:resqnet_citizen/core/formatters.dart";
import "package:resqnet_citizen/features/auth/login_screen.dart";
import "package:resqnet_citizen/services/session_manager.dart";
import "package:resqnet_citizen/shared/state_views.dart";

class ProfileScreen extends StatelessWidget {
  const ProfileScreen({
    super.key,
    required this.sessionManager,
    required this.isDemo,
  });

  final SessionManager sessionManager;
  final bool isDemo;

  Future<void> _confirmSignOut(BuildContext context) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) {
        return AlertDialog(
          title: const Text("Sign out?"),
          content: const Text(
            "This clears the saved session from this device. The server exposes no token revocation route, so the token remains valid until it expires. It is not revoked by signing out here.",
          ),
          actions: [
            TextButton(
              key: const Key("cancelSignOutButton"),
              onPressed: () => Navigator.of(dialogContext).pop(false),
              child: const Text("Cancel"),
            ),
            FilledButton(
              key: const Key("confirmSignOutButton"),
              onPressed: () => Navigator.of(dialogContext).pop(true),
              child: const Text("Sign out"),
            ),
          ],
        );
      },
    );
    if (confirmed == true) {
      await sessionManager.signOut();
    }
  }

  @override
  Widget build(BuildContext context) {
    return SafeArea(
      key: const Key("profileScreen"),
      child: PageWidth(
        child: AnimatedBuilder(
          animation: sessionManager,
          builder: (context, _) {
            final restoring =
                !isDemo && sessionManager.status == SessionStatus.restoring;
            final guest =
                !isDemo && !restoring && !sessionManager.isAuthenticated;
            return ListView(
              padding: const EdgeInsets.fromLTRB(20, 18, 20, 32),
              children: [
                const Text(
                  "Profile",
                  style: TextStyle(fontSize: 26, fontWeight: FontWeight.w900),
                ),
                const SizedBox(height: 4),
                Text(
                  guest
                      ? "Guest access and account sign-in."
                      : "Account and session controls.",
                  style: const TextStyle(
                    color: AppColors.muted,
                    fontSize: 12.5,
                    height: 1.4,
                  ),
                ),
                const SizedBox(height: 16),
                if (restoring)
                  const SectionCard(
                    key: Key("profileSessionRestoring"),
                    child: LoadingState(label: "Checking the saved session…"),
                  )
                else if (guest) ...[
                  const _GuestCard(),
                  const SizedBox(height: 12),
                  SectionCard(
                    key: const Key("profileSignInCard"),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        const AppSectionHeader(
                          title: "Citizen sign-in",
                          subtitle:
                              "Sign in only for reporting, your report history and account controls.",
                        ),
                        const SizedBox(height: 12),
                        LoginScreen(
                          sessionManager: sessionManager,
                          compact: true,
                        ),
                      ],
                    ),
                  ),
                ] else
                  SectionCard(
                    key: const Key("profileAccountCard"),
                    child: _accountDetails(),
                  ),
                if (!isDemo && sessionManager.storageWarning) ...[
                  const SizedBox(height: 12),
                  const InlineNotice(
                    message:
                        "The secured session could not be written to storage. You remain signed in for this process only; no plaintext fallback is used.",
                    tone: NoticeTone.warning,
                  ),
                ],
                const SizedBox(height: 12),
                const _PrivacyCard(),
                const SizedBox(height: 12),
                _SessionCard(
                  isDemo: isDemo,
                  guest: guest,
                  onSignOut: () => _confirmSignOut(context),
                ),
                const SizedBox(height: 12),
                const _AboutCard(),
              ],
            );
          },
        ),
      ),
    );
  }

  Widget _accountDetails() {
    final storageLabel = isDemo
        ? "Demo mode · no persisted credentials"
        : sessionManager.storageWarning
        ? "Session held in memory only · secure storage unavailable"
        : "Android Keystore-backed encrypted storage";
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            const CircleAvatar(
              radius: 22,
              backgroundColor: Color(0xFF1C3B55),
              child: Icon(Icons.person_outline, color: AppColors.accent),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text(
                    "Citizen account",
                    style: TextStyle(
                      fontSize: 16,
                      fontWeight: FontWeight.w800,
                    ),
                  ),
                  const SizedBox(height: 2),
                  Text(
                    isDemo
                        ? "Standalone Demo"
                        : "Authenticated on this device",
                    style: const TextStyle(
                      color: AppColors.muted,
                      fontSize: 12.5,
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
        const SizedBox(height: 14),
        InfoRow(
          label: "Email",
          value: isDemo
              ? "Not signed in (Demo)"
              : sessionManager.email ?? "Not available",
        ),
        InfoRow(label: "Role", value: isDemo ? "Demo visitor" : "Citizen"),
        InfoRow(
          label: "Session expires",
          value: isDemo
              ? "Not applicable"
              : formatTimestamp(sessionManager.expiresAt),
        ),
        InfoRow(label: "Storage", value: storageLabel),
      ],
    );
  }
}

class _GuestCard extends StatelessWidget {
  const _GuestCard();

  @override
  Widget build(BuildContext context) {
    return SectionCard(
      key: const Key("profileGuestCard"),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const CircleAvatar(
                radius: 22,
                backgroundColor: Color(0xFF1C3B55),
                child: Icon(Icons.explore_outlined, color: AppColors.accent),
              ),
              const SizedBox(width: 12),
              const Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      "Browsing as a guest",
                      style: TextStyle(
                        fontSize: 16,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                    SizedBox(height: 2),
                    Text(
                      "No account required for public reads",
                      style: TextStyle(
                        color: AppColors.muted,
                        fontSize: 12.5,
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
          const SizedBox(height: 12),
          const Text(
            "The public overview, official events, privacy-reduced public reports and the 3D globe are available without signing in. Reporting, My Reports, private evidence and account controls require a citizen account.",
            style: TextStyle(
              color: AppColors.textSecondary,
              height: 1.5,
            ),
          ),
        ],
      ),
    );
  }
}

class _PrivacyCard extends StatelessWidget {
  const _PrivacyCard();

  @override
  Widget build(BuildContext context) {
    return const SectionCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          AppSectionHeader(title: "Security and privacy"),
          SizedBox(height: 8),
          _Bullet(
            text:
                "The access token is stored only in encrypted storage and is never shown on screen or written to logs.",
          ),
          _Bullet(
            text:
                "Reports you submit start unverified. Submission is not confirmation and never triggers emergency dispatch.",
          ),
          _Bullet(
            text:
                "Public read surfaces expose only the backend's privacy-reduced projection.",
          ),
          _Bullet(
            text:
                "Location and camera permissions are requested only when you start a capture. Photo evidence is attached only after a report is accepted and is readable only by your signed-in account.",
          ),
          _Bullet(
            text:
                "Push notifications and SOS are not part of this phase.",
          ),
        ],
      ),
    );
  }
}

class _SessionCard extends StatelessWidget {
  const _SessionCard({
    required this.isDemo,
    required this.guest,
    required this.onSignOut,
  });

  final bool isDemo;
  final bool guest;
  final VoidCallback onSignOut;

  @override
  Widget build(BuildContext context) {
    final String message;
    if (isDemo) {
      message =
          "The Demo variant never signs in and never contacts the API. There is no session to clear.";
    } else if (guest) {
      message =
          "No session is stored on this device. Sign in above to submit reports or open My Reports. Public reads remain available to guests.";
    } else {
      message =
          "Signing out clears the local session only. The backend does not expose a token revocation route in this phase.";
    }

    return SectionCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const AppSectionHeader(title: "Session"),
          const SizedBox(height: 8),
          Text(
            message,
            style: const TextStyle(
              color: AppColors.textSecondary,
              height: 1.5,
            ),
          ),
          if (!isDemo && !guest) ...[
            const SizedBox(height: 14),
            OutlinedButton.icon(
              key: const Key("profileSignOutButton"),
              onPressed: onSignOut,
              icon: const Icon(Icons.logout),
              label: const Text("Sign out on this device"),
              style: OutlinedButton.styleFrom(
                foregroundColor: AppColors.error,
                side: const BorderSide(color: Color(0xFF6B2A31)),
              ),
            ),
          ],
        ],
      ),
    );
  }
}

class _AboutCard extends StatelessWidget {
  const _AboutCard();

  @override
  Widget build(BuildContext context) {
    return const SectionCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          AppSectionHeader(title: "About"),
          SizedBox(height: 8),
          Text(
            "RESQNET AI citizen mobile · Prototype 0.1.0\nThis application is not an emergency dispatch service.",
            style: TextStyle(
              color: AppColors.muted,
              fontSize: 12,
              height: 1.5,
            ),
          ),
        ],
      ),
    );
  }
}

class _Bullet extends StatelessWidget {
  const _Bullet({required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Padding(
            padding: EdgeInsets.only(top: 6),
            child: Icon(
              Icons.circle,
              size: 5,
              color: AppColors.accent,
            ),
          ),
          const SizedBox(width: 9),
          Expanded(
            child: Text(
              text,
              style: const TextStyle(
                color: AppColors.textSecondary,
                height: 1.45,
                fontSize: 13,
              ),
            ),
          ),
        ],
      ),
    );
  }
}
