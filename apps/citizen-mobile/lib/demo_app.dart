import "package:flutter/material.dart";
import "package:resqnet_citizen/app/app.dart";
import "package:resqnet_citizen/models/report.dart";
import "package:resqnet_citizen/services/session_store.dart";
import "package:resqnet_citizen/services/simulated_report_gateway.dart";

/// The only gateway factory used by the standalone Demo variant.
///
/// It deliberately returns [SimulatedReportGateway], which has no HTTP
/// transport and no API base URL. Keeping this in one small function makes
/// the Demo entrypoint easy to test.
ReportGateway createDemoGateway() => SimulatedReportGateway();

void runDemoApp() {
  runApp(
    ResqnetCitizenApp(
      gateway: createDemoGateway(),
      sessionStore: InMemorySessionStore(),
    ),
  );
}
