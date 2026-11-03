import "package:flutter/material.dart";
import "package:resqnet_citizen/app/app.dart";
import "package:resqnet_citizen/core/app_config.dart";
import "package:resqnet_citizen/core/app_mode.dart";
import "package:resqnet_citizen/demo_app.dart";
import "package:resqnet_citizen/services/http_report_gateway.dart";

/// Single entrypoint for the unified Citizen app.
///
/// Live is the default. Demo is opt-in with
/// `--dart-define=RESQNET_APP_MODE=demo` and is visibly labelled in the UI.
/// Both modes share one navigation shell, session manager, and report flow.
void main() {
  if (resolveCitizenAppMode() == CitizenAppMode.demo) {
    runDemoApp();
    return;
  }
  runLiveApp();
}

void runLiveApp() {
  final baseUrl = resolveApiBaseUrl();
  runApp(
    ResqnetCitizenApp(
      gateway: HttpReportGateway(apiBaseUrl: baseUrl),
      apiBaseUrl: baseUrl,
    ),
  );
}
