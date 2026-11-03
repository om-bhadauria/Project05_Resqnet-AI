/// One binary can start in Live or Demo mode, but Demo must be an explicit
/// developer/QA choice. The default is always Live so a release build cannot
/// silently become a simulator.
enum CitizenAppMode { live, demo }

const _configuredAppMode = String.fromEnvironment(
  "RESQNET_APP_MODE",
  defaultValue: "live",
);

/// Parses `--dart-define=RESQNET_APP_MODE=demo`. An unknown value throws
/// instead of falling back, so a typo cannot change the application's mode.
CitizenAppMode resolveCitizenAppMode({String? rawValue}) {
  final value = (rawValue ?? _configuredAppMode).trim().toLowerCase();
  if (value.isEmpty || value == "live") {
    return CitizenAppMode.live;
  }
  if (value == "demo") {
    return CitizenAppMode.demo;
  }
  throw ArgumentError.value(
    rawValue ?? _configuredAppMode,
    "RESQNET_APP_MODE",
    'Expected "live" or "demo".',
  );
}
