import "package:flutter_test/flutter_test.dart";
import "package:resqnet_citizen/core/app_mode.dart";

void main() {
  group("Unified app mode", () {
    test("defaults to Live", () {
      expect(resolveCitizenAppMode(rawValue: ""), CitizenAppMode.live);
      expect(resolveCitizenAppMode(rawValue: "live"), CitizenAppMode.live);
      expect(resolveCitizenAppMode(rawValue: " LIVE "), CitizenAppMode.live);
    });

    test("Demo requires an explicit value", () {
      expect(resolveCitizenAppMode(rawValue: "demo"), CitizenAppMode.demo);
      expect(resolveCitizenAppMode(rawValue: "Demo"), CitizenAppMode.demo);
    });

    test("an unknown mode fails instead of silently changing behavior", () {
      expect(
        () => resolveCitizenAppMode(rawValue: "demoo"),
        throwsA(isA<ArgumentError>()),
      );
    });
  });
}
