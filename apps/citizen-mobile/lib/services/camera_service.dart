import "package:flutter/services.dart";
import "package:image_picker/image_picker.dart";
import "package:resqnet_citizen/models/captured_evidence.dart";

enum CameraFailureReason {
  permissionDenied,
  unavailable,
  tooLarge,
  unsupportedFormat,
  failed,
}

class CameraCaptureException implements Exception {
  const CameraCaptureException(this.reason, this.message);

  final CameraFailureReason reason;
  final String message;

  @override
  String toString() => message;
}

/// Camera-only incident evidence capture.
///
/// The gallery is never opened. The returned object holds bytes, not the
/// picker's local file path.
abstract class CameraService {
  /// Returns null when the citizen cancels capture. Throws
  /// [CameraCaptureException] for permission, format, size or device errors.
  Future<CapturedEvidence?> capturePhoto();
}

class ImagePickerCameraService implements CameraService {
  ImagePickerCameraService({ImagePicker? picker})
    : _picker = picker ?? ImagePicker();

  final ImagePicker _picker;
  @override
  Future<CapturedEvidence?> capturePhoto() async {
    final XFile? file;
    try {
      file = await _picker.pickImage(
        source: ImageSource.camera,
        maxWidth: 2048,
        maxHeight: 2048,
        imageQuality: 85,
        requestFullMetadata: false,
      );
    } on PlatformException catch (error) {
      throw _platformError(error);
    } catch (_) {
      throw const CameraCaptureException(
        CameraFailureReason.unavailable,
        "The camera could not be opened. Try again.",
      );
    }

    if (file == null) {
      return null;
    }

    List<int> bytes;
    try {
      bytes = await file.readAsBytes();
    } catch (_) {
      throw const CameraCaptureException(
        CameraFailureReason.failed,
        "The captured photo could not be read. Retake the photo.",
      );
    }
    if (bytes.isEmpty) {
      throw const CameraCaptureException(
        CameraFailureReason.failed,
        "The camera returned an empty photo. Retake the photo.",
      );
    }
    if (bytes.length > maxEvidenceBytes) {
      throw CameraCaptureException(
        CameraFailureReason.tooLarge,
        "The photo is larger than ${formatByteSize(maxEvidenceBytes)}. Retake it at a lower resolution.",
      );
    }
    final mediaType = detectEvidenceMediaType(bytes);
    if (mediaType == null) {
      throw const CameraCaptureException(
        CameraFailureReason.unsupportedFormat,
        "The camera returned an unsupported image format. Only JPEG and PNG photos are accepted.",
      );
    }

    return CapturedEvidence(
      bytes: bytes is Uint8List ? bytes : Uint8List.fromList(bytes),
      mediaType: mediaType,
      capturedAt: DateTime.now().toUtc(),
    );
  }

  CameraCaptureException _platformError(PlatformException error) {
    final code = error.code.toLowerCase();
    if (code.contains("access_denied") || code.contains("restricted")) {
      return const CameraCaptureException(
        CameraFailureReason.permissionDenied,
        "Camera permission was not granted. Enable it in Android app settings, or submit without a photo.",
      );
    }
    if (code.contains("no_available_camera") || code.contains("camera")) {
      return const CameraCaptureException(
        CameraFailureReason.unavailable,
        "No usable camera is available on this device. You can submit without a photo.",
      );
    }
    return const CameraCaptureException(
      CameraFailureReason.failed,
      "The camera could not complete the capture. Try again or submit without a photo.",
    );
  }
}

/// Used by a build that must not open the camera.
class UnavailableCameraService implements CameraService {
  const UnavailableCameraService();

  @override
  Future<CapturedEvidence?> capturePhoto() {
    throw const CameraCaptureException(
      CameraFailureReason.unavailable,
      "Camera capture is not available in this build.",
    );
  }
}
