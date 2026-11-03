import "dart:async";

import "package:geolocator/geolocator.dart";

enum LocationFailureReason {
  permissionDenied,
  permissionDeniedForever,
  serviceDisabled,
  timeout,
  unavailable,
  invalidFix,
}

class LocationException implements Exception {
  const LocationException(this.reason, this.message);

  final LocationFailureReason reason;
  final String message;

  @override
  String toString() => message;
}

class LocationFix {
  const LocationFix({
    required this.latitude,
    required this.longitude,
    required this.capturedAt,
    this.accuracyMeters,
  });

  final double latitude;
  final double longitude;
  final double? accuracyMeters;
  final DateTime capturedAt;

  bool get isValid =>
      latitude.isFinite &&
      longitude.isFinite &&
      latitude >= -90.0 &&
      latitude <= 90.0 &&
      longitude >= -180.0 &&
      longitude <= 180.0;
}

/// One-shot device location capture.
///
/// Implementations must only be called from an explicit citizen action. No
/// implementation starts a position stream or tracks in the background.
abstract class LocationService {
  Future<LocationFix> currentLocation();
}

class GeolocatorLocationService implements LocationService {
  const GeolocatorLocationService({
    this.timeout = const Duration(seconds: 20),
  });

  final Duration timeout;

  @override
  Future<LocationFix> currentLocation() async {
    final serviceEnabled = await Geolocator.isLocationServiceEnabled();
    if (!serviceEnabled) {
      throw const LocationException(
        LocationFailureReason.serviceDisabled,
        "Location services are turned off on this device. Turn them on and try again.",
      );
    }

    var permission = await Geolocator.checkPermission();
    if (permission == LocationPermission.denied) {
      permission = await Geolocator.requestPermission();
    }
    if (permission == LocationPermission.denied) {
      throw const LocationException(
        LocationFailureReason.permissionDenied,
        "Location permission was not granted. You can retry, or enter coordinates manually.",
      );
    }
    if (permission == LocationPermission.deniedForever) {
      throw const LocationException(
        LocationFailureReason.permissionDeniedForever,
        "Location permission is permanently denied. Enable it in Android app settings, or enter coordinates manually.",
      );
    }
    if (permission == LocationPermission.unableToDetermine) {
      throw const LocationException(
        LocationFailureReason.unavailable,
        "This device could not determine its location permission state. Try again or enter coordinates manually.",
      );
    }

    try {
      final position = await Geolocator.getCurrentPosition(
        locationSettings: LocationSettings(
          accuracy: LocationAccuracy.high,
          timeLimit: timeout,
        ),
      ).timeout(timeout);
      final fix = LocationFix(
        latitude: position.latitude,
        longitude: position.longitude,
        accuracyMeters: position.accuracy.isFinite ? position.accuracy : null,
        capturedAt: position.timestamp.toUtc(),
      );
      if (!fix.isValid) {
        throw const LocationException(
          LocationFailureReason.invalidFix,
          "The device returned coordinates outside the valid WGS84 range. Try again or enter coordinates manually.",
        );
      }
      return fix;
    } on TimeoutException {
      throw const LocationException(
        LocationFailureReason.timeout,
        "Getting the current location timed out. Move to an open area and retry.",
      );
    } on PermissionDeniedException {
      throw const LocationException(
        LocationFailureReason.permissionDenied,
        "Location permission was not granted. You can retry, or enter coordinates manually.",
      );
    } on LocationServiceDisabledException {
      throw const LocationException(
        LocationFailureReason.serviceDisabled,
        "Location services are turned off on this device. Turn them on and try again.",
      );
    } on LocationException {
      rethrow;
    } catch (_) {
      throw const LocationException(
        LocationFailureReason.unavailable,
        "The current location could not be read. Try again or enter coordinates manually.",
      );
    }
  }
}

/// Used where device location is intentionally unavailable, such as a
/// build that must not request location permission.
class UnavailableLocationService implements LocationService {
  const UnavailableLocationService();

  @override
  Future<LocationFix> currentLocation() {
    throw const LocationException(
      LocationFailureReason.unavailable,
      "Current location is not available in this build. Enter coordinates manually.",
    );
  }
}
