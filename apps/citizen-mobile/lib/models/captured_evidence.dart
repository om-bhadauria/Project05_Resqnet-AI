import "dart:typed_data";

/// Mirrors the backend default evidence limit. The server remains
/// authoritative and may be configured lower; its 413 response wins.
const int maxEvidenceBytes = 5 * 1024 * 1024;

enum EvidenceMediaType {
  jpeg("image/jpeg", "JPEG", "jpg"),
  png("image/png", "PNG", "png");

  const EvidenceMediaType(this.contentType, this.label, this.extension);

  final String contentType;
  final String label;
  final String extension;
}

/// A photo held only in memory until the signed-in citizen uploads it.
///
/// The picker's local file path is deliberately not stored: the form cannot
/// leak a device path into the UI, logs or the globe bridge.
class CapturedEvidence {
  CapturedEvidence({
    required Uint8List bytes,
    required this.mediaType,
    required this.capturedAt,
  }) : bytes = Uint8List.fromList(bytes);

  final Uint8List bytes;
  final EvidenceMediaType mediaType;
  final DateTime capturedAt;

  int get byteSize => bytes.length;

  String get sizeLabel => formatByteSize(byteSize);
}

/// Detects the supported formats from their leading bytes.
///
/// A camera file's extension or declared type is never trusted on its own;
/// the backend performs the same check authoritatively.
EvidenceMediaType? detectEvidenceMediaType(List<int> bytes) {
  if (bytes.length >= 3 &&
      bytes[0] == 0xFF &&
      bytes[1] == 0xD8 &&
      bytes[2] == 0xFF) {
    return EvidenceMediaType.jpeg;
  }
  const pngSignature = <int>[0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A];
  if (bytes.length >= pngSignature.length) {
    for (var i = 0; i < pngSignature.length; i += 1) {
      if (bytes[i] != pngSignature[i]) {
        return null;
      }
    }
    return EvidenceMediaType.png;
  }
  return null;
}

String formatByteSize(int bytes) {
  if (bytes < 1024) {
    return "$bytes B";
  }
  final kib = bytes / 1024;
  if (kib < 1024) {
    return "${kib.toStringAsFixed(0)} KB";
  }
  final mib = kib / 1024;
  return "${mib.toStringAsFixed(1)} MB";
}
