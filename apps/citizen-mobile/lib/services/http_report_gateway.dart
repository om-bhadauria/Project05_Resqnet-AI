import "package:resqnet_citizen/core/api_client.dart";
import "package:resqnet_citizen/core/api_transport.dart";
import "package:resqnet_citizen/models/report.dart";

class HttpReportGateway implements ReportGateway {
  HttpReportGateway({
    required String apiBaseUrl,
    ApiTransport? transport,
    ApiClient? client,
  }) : _client =
           client ?? ApiClient(apiBaseUrl: apiBaseUrl, transport: transport);

  final ApiClient _client;

  @override
  GatewayMode get mode => GatewayMode.live;

  @override
  bool get requiresAuthentication => true;

  @override
  Future<LoginResult> login({
    required String email,
    required String password,
  }) async {
    late final Map<String, dynamic> decoded;
    try {
      decoded = await _client.postJson("/auth/login", {
        "email": email,
        "password": password,
      });
    } on ApiException catch (error) {
      throw _safeLoginError(error);
    }

    final data = decoded["data"];
    if (data is! Map<String, dynamic>) {
      throw const ReportGatewayException(
        "The RESQNET API returned an unexpected sign-in response.",
      );
    }
    final user = data["user"];
    if (user is! Map<String, dynamic>) {
      throw const ReportGatewayException(
        "The RESQNET API returned an unexpected sign-in response.",
      );
    }
    final token = data["access_token"];
    final expiresIn = data["expires_in"];
    final role = user["role"];
    final userEmail = user["email"];
    if (token is! String ||
        token.isEmpty ||
        role is! String ||
        userEmail is! String ||
        expiresIn is! int ||
        expiresIn <= 0) {
      throw const ReportGatewayException(
        "The RESQNET API returned an unexpected sign-in response.",
      );
    }
    return LoginResult(
      accessToken: token,
      role: role,
      email: userEmail,
      expiresIn: expiresIn,
    );
  }

  ReportGatewayException _safeLoginError(ApiException error) {
    switch (error.statusCode) {
      case 400:
      case 401:
        return ReportGatewayException(
          "Email or password was not accepted.",
          statusCode: error.statusCode,
        );
      case 403:
        return ReportGatewayException(
          "This account is not permitted to sign in here.",
          statusCode: error.statusCode,
        );
      case 429:
        return ReportGatewayException(
          "Too many sign-in attempts. Try again later.",
          statusCode: error.statusCode,
        );
      default:
        if (error.statusCode == null) {
          return ReportGatewayException(error.message);
        }
        return ReportGatewayException(
          "Unable to sign in right now. Try again later.",
          statusCode: error.statusCode,
        );
    }
  }

  @override
  Future<SubmissionResult> submit({
    required ReportDraft draft,
    String? accessToken,
  }) async {
    if (accessToken == null || accessToken.isEmpty) {
      throw const ReportGatewayException("Sign in before submitting a report.");
    }
    if ((draft.latitude == null) != (draft.longitude == null)) {
      throw const ReportGatewayException(
        "Both latitude and longitude must be provided together, or leave both empty.",
      );
    }

    final payload = <String, dynamic>{
      "category": draft.category,
      "description": draft.description,
    };
    if (draft.locationText.isNotEmpty) {
      payload["location_text"] = draft.locationText;
    }
    if (draft.hasCoordinates) {
      payload["latitude"] = draft.latitude;
      payload["longitude"] = draft.longitude;
    }

    late final Map<String, dynamic> decoded;
    try {
      decoded = await _client.postJson(
        "/incidents",
        payload,
        accessToken: accessToken,
      );
    } on ApiException catch (error) {
      if (error.isDuplicate) {
        throw ReportGatewayException(
          "An identical report was submitted recently. Its existing reference was preserved.",
          statusCode: error.statusCode,
          code: error.code,
          incidentId: error.duplicateIncidentId,
        );
      }
      throw ReportGatewayException(
        error.message,
        statusCode: error.statusCode,
        code: error.code,
      );
    }

    final data = decoded["data"];
    final id = data is Map<String, dynamic> ? data["id"] : null;
    if (id is! String || id.isEmpty) {
      throw const ReportGatewayException(
        "The RESQNET API returned an unexpected submission response.",
      );
    }
    return SubmissionResult(reference: id, simulated: false);
  }
}
