import "package:flutter/material.dart";
import "package:resqnet_citizen/app/theme.dart";
import "package:resqnet_citizen/models/report.dart";
import "package:resqnet_citizen/services/session_manager.dart";
import "package:resqnet_citizen/shared/state_views.dart";

/// Citizen sign-in.
///
/// In [compact] mode only the notice and form are returned so a protected
/// feature can embed them in place. The full mode is the in-tab prompt shown
/// when a guest opens a protected feature; it never replaces the whole app.
class LoginScreen extends StatefulWidget {
  const LoginScreen({
    super.key,
    required this.sessionManager,
    this.title = "Citizen sign-in",
    this.introduction = "Use a citizen account provisioned by the RESQNET operator.",
    this.publicAccessMessage,
    this.onBrowsePublic,
    this.compact = false,
  });

  final SessionManager sessionManager;
  final String title;
  final String introduction;
  final String? publicAccessMessage;
  final VoidCallback? onBrowsePublic;
  final bool compact;

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _formKey = GlobalKey<FormState>();
  final _emailController = TextEditingController();
  final _passwordController = TextEditingController();
  bool _submitting = false;
  String? _error;

  @override
  void dispose() {
    _emailController.dispose();
    _passwordController.dispose();
    super.dispose();
  }

  Future<void> _signIn() async {
    if (_submitting || !_formKey.currentState!.validate()) {
      return;
    }
    setState(() {
      _submitting = true;
      _error = null;
    });
    try {
      await widget.sessionManager.signIn(
        email: _emailController.text.trim(),
        password: _passwordController.text,
      );
      if (mounted) {
        _passwordController.clear();
      }
    } on ReportGatewayException catch (error) {
      if (mounted) {
        setState(() {
          _error = error.message;
        });
      }
    } on Exception {
      if (mounted) {
        setState(() {
          _error = "Sign-in failed. Check the connection and try again.";
        });
      }
    } finally {
      if (mounted) {
        setState(() {
          _submitting = false;
        });
      }
    }
  }

  Widget _buildForm() {
    return Form(
      key: _formKey,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          TextFormField(
            key: const Key("emailField"),
            controller: _emailController,
            enabled: !_submitting,
            keyboardType: TextInputType.emailAddress,
            textInputAction: TextInputAction.next,
            autofillHints: const [AutofillHints.username],
            decoration: const InputDecoration(labelText: "Citizen email"),
            validator: (value) {
              final email = value?.trim() ?? "";
              if (!email.contains("@") ||
                  email.startsWith("@") ||
                  email.endsWith("@")) {
                return "Enter a valid email address.";
              }
              return null;
            },
          ),
          const SizedBox(height: 12),
          TextFormField(
            key: const Key("passwordField"),
            controller: _passwordController,
            enabled: !_submitting,
            obscureText: true,
            autocorrect: false,
            enableSuggestions: false,
            textInputAction: TextInputAction.done,
            autofillHints: const [AutofillHints.password],
            onFieldSubmitted: (_) => _signIn(),
            decoration: const InputDecoration(labelText: "Password"),
            validator: (value) {
              if (value == null || value.length < 12) {
                return "Enter at least 12 characters.";
              }
              return null;
            },
          ),
          if (_error != null) ...[
            const SizedBox(height: 14),
            Container(
              key: const Key("loginError"),
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: const Color(0x1AFF5B65),
                borderRadius: BorderRadius.circular(10),
                border: Border.all(color: const Color(0xFF6B2A31)),
              ),
              child: Text(
                _error!,
                style: const TextStyle(
                  color: Color(0xFFFFA0A7),
                  height: 1.4,
                ),
              ),
            ),
          ],
          const SizedBox(height: 20),
          FilledButton(
            key: const Key("signInButton"),
            onPressed: _submitting ? null : _signIn,
            child: Text(_submitting ? "Signing in…" : "Sign in"),
          ),
        ],
      ),
    );
  }

  Widget _buildNotice() {
    final notice = widget.sessionManager.notice;
    if (notice == null) {
      return const SizedBox.shrink();
    }
    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: InlineNotice(message: notice, tone: NoticeTone.warning),
    );
  }

  @override
  Widget build(BuildContext context) {
    if (widget.compact) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          _buildNotice(),
          _buildForm(),
        ],
      );
    }

    return SafeArea(
      key: const Key("signInPrompt"),
      child: PageWidth(
        child: ListView(
          padding: const EdgeInsets.fromLTRB(20, 18, 20, 32),
          children: [
            Row(
              children: [
                Container(
                  width: 42,
                  height: 42,
                  decoration: BoxDecoration(
                    color: const Color(0x1F60D6FF),
                    borderRadius: BorderRadius.circular(13),
                    border: Border.all(color: const Color(0xFF2D5E78)),
                  ),
                  child: const Icon(
                    Icons.crisis_alert,
                    color: AppColors.accent,
                    size: 23,
                  ),
                ),
                const SizedBox(width: 11),
                const Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      "RESQNET AI",
                      style: TextStyle(
                        fontSize: 16.5,
                        fontWeight: FontWeight.w900,
                        letterSpacing: 1.2,
                      ),
                    ),
                    Text(
                      "CITIZEN",
                      style: TextStyle(
                        fontSize: 10.5,
                        fontWeight: FontWeight.w700,
                        letterSpacing: 1.6,
                        color: AppColors.muted,
                      ),
                    ),
                  ],
                ),
              ],
            ),
            const SizedBox(height: 22),
            Text(
              widget.title,
              style: const TextStyle(
                fontSize: 25,
                fontWeight: FontWeight.w900,
              ),
            ),
            const SizedBox(height: 6),
            Text(
              widget.introduction,
              style: const TextStyle(
                color: AppColors.textSecondary,
                fontSize: 13.5,
                height: 1.45,
              ),
            ),
            if (widget.publicAccessMessage != null) ...[
              const SizedBox(height: 14),
              InlineNotice(message: widget.publicAccessMessage!),
            ],
            const SizedBox(height: 16),
            _buildNotice(),
            const SectionCard(
              child: InlineNotice(
                message:
                    "Prototype · reports are unverified and never trigger emergency dispatch.",
              ),
            ),
            const SizedBox(height: 12),
            SectionCard(
              key: const Key("signInFormCard"),
              child: _buildForm(),
            ),
            if (widget.onBrowsePublic != null) ...[
              const SizedBox(height: 8),
              TextButton.icon(
                key: const Key("browsePublicButton"),
                onPressed: widget.onBrowsePublic,
                icon: const Icon(Icons.public),
                label: const Text("Browse the public dashboard"),
              ),
            ],
            const SizedBox(height: 18),
            const Text(
              "Registration and password reset are not available in this prototype. Session sign-out is local; the server exposes no token revocation route.",
              style: TextStyle(
                color: AppColors.muted,
                fontSize: 12,
                height: 1.5,
              ),
            ),
          ],
        ),
      ),
    );
  }
}
