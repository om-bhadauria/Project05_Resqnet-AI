import "package:resqnet_citizen/models/report.dart";

/// A deterministic, local-only gateway for the standalone Demo variant.
///
/// It has no HTTP client, no API base URL, and no access token. Each
/// submission returns a clearly simulated reference.
class SimulatedReportGateway implements ReportGateway {
  SimulatedReportGateway({int initialSequence = 0})
    : _sequence = initialSequence;

  int _sequence;

  @override
  GatewayMode get mode => GatewayMode.simulated;

  @override
  bool get requiresAuthentication => false;

  @override
  Future<LoginResult> login({
    required String email,
    required String password,
  }) async {
    throw const ReportGatewayException(
      "The standalone demo does not use sign-in.",
    );
  }

  @override
  Future<SubmissionResult> submit({
    required ReportDraft draft,
    String? accessToken,
  }) async {
    _sequence += 1;
    return SubmissionResult(
      reference: "DEMO-${_sequence.toString().padLeft(4, "0")}",
      simulated: true,
    );
  }
}
