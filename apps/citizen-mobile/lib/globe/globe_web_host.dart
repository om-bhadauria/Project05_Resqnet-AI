/// Host boundary between Flutter and the renderer-only globe document.
///
/// The production implementation owns an Android `WebView` configured by the
/// native asset interceptor. Tests inject a fake so widget tests never touch a
/// platform channel or a real WebView. No bearer token, credential, or private
/// record ever crosses this boundary; only validated contract messages do.
library;

import "dart:convert";
import "dart:io";

import "package:flutter/material.dart";
import "package:flutter/services.dart";
import "package:webview_flutter/webview_flutter.dart";
import "package:webview_flutter_android/webview_flutter_android.dart";

/// The local HTTPS-style origin served from APK assets.
///
/// Kept in sync with `GlobeWebViewHost.kt`; the native client treats every
/// other document as untrusted and blocks it.
const String globeAssetOrigin = "https://appassets.androidplatform.net";
const String globeIndexUrl = "$globeAssetOrigin/globe/index.html";
const String globeHostChannelName = "ResqnetGlobeHost";
const String globeNativeChannelName = "resqnet.globe/native";

enum GlobeNativeEventType {
  loadError,
  httpError,
  rendererGone,
  popupBlocked,
  permissionDenied,
}

class GlobeNativeEvent {
  const GlobeNativeEvent({required this.type, this.code, this.message});

  final GlobeNativeEventType type;
  final int? code;
  final String? message;

  /// Accepts only the event kinds the native client sends. Unknown shapes are
  /// dropped rather than surfaced.
  static GlobeNativeEvent? fromArguments(Object? raw) {
    if (raw is! Map) {
      return null;
    }
    final type = switch (raw["type"]) {
      "load_error" => GlobeNativeEventType.loadError,
      "http_error" => GlobeNativeEventType.httpError,
      "renderer_gone" => GlobeNativeEventType.rendererGone,
      "popup_blocked" => GlobeNativeEventType.popupBlocked,
      "permission_denied" => GlobeNativeEventType.permissionDenied,
      _ => null,
    };
    if (type == null) {
      return null;
    }
    final rawCode = raw["code"];
    final rawMessage = raw["message"];
    final message = rawMessage is String && rawMessage.trim().isNotEmpty
        ? rawMessage.trim()
        : null;
    return GlobeNativeEvent(
      type: type,
      code: rawCode is int ? rawCode : null,
      message: message != null && message.length > 200
          ? message.substring(0, 200)
          : message,
    );
  }
}

class GlobeWebHostException implements Exception {
  const GlobeWebHostException(this.message);

  final String message;

  @override
  String toString() => message;
}

abstract class GlobeWebHost {
  Widget buildView();

  Future<void> load();

  /// Delivers a validated host message to `window.__resqnetGlobeReceiveV1`.
  Future<void> postMessage(String serialized);

  Future<void> dispose();
}

typedef GlobeWebHostFactory =
    Future<GlobeWebHost> Function({
      required void Function(String rawMessage) onMessage,
      required void Function(GlobeNativeEvent event) onNativeEvent,
    });

Future<GlobeWebHost> defaultGlobeWebHostFactory({
  required void Function(String rawMessage) onMessage,
  required void Function(GlobeNativeEvent event) onNativeEvent,
}) => AndroidGlobeWebHost.create(
  onMessage: onMessage,
  onNativeEvent: onNativeEvent,
);

class AndroidGlobeWebHost implements GlobeWebHost {
  AndroidGlobeWebHost._(this._controller);

  static const MethodChannel _channel = MethodChannel(globeNativeChannelName);

  final WebViewController _controller;
  bool _disposed = false;

  static Future<GlobeWebHost> create({
    required void Function(String rawMessage) onMessage,
    required void Function(GlobeNativeEvent event) onNativeEvent,
  }) async {
    if (!Platform.isAndroid) {
      throw const GlobeWebHostException(
        "The 3D globe is available in the Android application only.",
      );
    }

    late final WebViewController controller;
    try {
      controller = WebViewController();
      await controller.setJavaScriptMode(JavaScriptMode.unrestricted);
      await controller.setBackgroundColor(const Color(0xFF050A12));
      await controller.addJavaScriptChannel(
        globeHostChannelName,
        onMessageReceived: (message) => onMessage(message.message),
      );
    } on Object {
      throw const GlobeWebHostException(
        "The Android WebView could not be initialised.",
      );
    }

    // The native client reports main-frame failures and renderer crashes here.
    _channel.setMethodCallHandler((call) async {
      if (call.method == "nativeEvent") {
        final event = GlobeNativeEvent.fromArguments(call.arguments);
        if (event != null) {
          onNativeEvent(event);
        }
      }
      return null;
    });

    final platform = controller.platform;
    if (platform is! AndroidWebViewController) {
      _channel.setMethodCallHandler(null);
      await _disposeController(controller);
      throw const GlobeWebHostException(
        "The Android WebView integration is unavailable.",
      );
    }

    try {
      // Attaches the asset interceptor and security settings before any load.
      await _channel.invokeMethod<void>("attach", {
        "webViewIdentifier": platform.webViewIdentifier,
      });
    } on PlatformException {
      _channel.setMethodCallHandler(null);
      await _disposeController(controller);
      throw const GlobeWebHostException(
        "The secure globe WebView could not be configured.",
      );
    } on MissingPluginException {
      _channel.setMethodCallHandler(null);
      await _disposeController(controller);
      throw const GlobeWebHostException(
        "The secure globe WebView is not available in this build.",
      );
    }

    return AndroidGlobeWebHost._(controller);
  }

  @override
  Widget buildView() => WebViewWidget(controller: _controller);

  @override
  Future<void> load() => _controller.loadRequest(Uri.parse(globeIndexUrl));

  @override
  Future<void> postMessage(String serialized) async {
    if (_disposed) {
      return;
    }
    final literal = jsonEncode(serialized);
    try {
      await _controller.runJavaScript(
        "if (typeof window.__resqnetGlobeReceiveV1 === 'function') "
        "{ window.__resqnetGlobeReceiveV1($literal); }",
      );
    } on Object {
      // The renderer may have crashed between a request and this reply; the
      // native fallback path owns that state.
    }
  }

  @override
  Future<void> dispose() async {
    if (_disposed) {
      return;
    }
    _disposed = true;
    try {
      await _channel.invokeMethod<void>("dispose");
    } on Object {
      // The activity may already be gone.
    }
    _channel.setMethodCallHandler(null);
    await _disposeController(_controller);
  }

  static Future<void> _disposeController(WebViewController controller) async {
    try {
      await controller.removeJavaScriptChannel(globeHostChannelName);
    } on Object {
      // The channel or the renderer may already be gone.
    }
  }
}
