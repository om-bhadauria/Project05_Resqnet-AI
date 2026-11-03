/// Flutter side of the typed globe bridge.
///
/// The host owns the WebView channel; this class only validates inbound
/// messages, serializes outbound snapshots, and reports rejections. It never
/// carries a bearer token, calls the backend, or exposes an API surface to the
/// WebView.
library;

import "dart:convert";

import "package:resqnet_citizen/globe/globe_contract.dart";

typedef GlobeMessageSender = void Function(String serialized);

class GlobeBridge {
  GlobeBridge({required this.send, this.onMessage, this.onRejected});

  /// Injected native channel writer (for example a `JavaScriptChannel`).
  final GlobeMessageSender send;
  final void Function(GlobeModuleMessage message)? onMessage;
  final void Function(GlobeContractException error)? onRejected;

  bool _disposed = false;

  bool get isDisposed => _disposed;

  /// Validates one module message. Accepts a decoded object or a JSON string.
  bool handleIncoming(Object? raw) {
    if (_disposed) {
      return false;
    }
    try {
      final message = raw is String
          ? GlobeModuleMessage.fromJson(raw)
          : GlobeModuleMessage.parse(raw);
      onMessage?.call(message);
      return true;
    } on GlobeContractException catch (error) {
      onRejected?.call(error);
      return false;
    } on Object {
      onRejected?.call(
        const GlobeContractException(
          "invalid_json",
          r"$",
          "The message could not be decoded.",
        ),
      );
      return false;
    }
  }

  /// Serializes a validated host snapshot. Invalid messages are rejected
  /// instead of being sent.
  bool sendMessage(GlobeHostMessage message) {
    if (_disposed) {
      return false;
    }
    try {
      send(jsonEncode(message.toJson()));
      return true;
    } on GlobeContractException catch (error) {
      onRejected?.call(error);
      return false;
    } on JsonUnsupportedObjectError {
      onRejected?.call(
        const GlobeContractException(
          "invalid_payload",
          r"$",
          "The message could not be serialized.",
        ),
      );
      return false;
    }
  }

  void dispose() {
    _disposed = true;
  }
}
