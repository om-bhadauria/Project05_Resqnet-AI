package com.resqnet.citizen

import android.annotation.SuppressLint
import android.content.res.AssetManager
import android.graphics.Color
import android.net.Uri
import android.view.View
import android.webkit.CookieManager
import android.webkit.RenderProcessGoneDetail
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel
import io.flutter.plugins.webviewflutter.WebViewFlutterAndroidExternalApi
import java.io.ByteArrayInputStream
import java.io.IOException

/**
 * Gives the renderer-only globe WebView a locked-down local origin.
 *
 * The bundle is served from `https://appassets.androidplatform.net/globe/...`
 * by intercepting requests and reading APK assets, so ES modules and module
 * workers never depend on `file://`. Only that origin and path may become the
 * document; external requests (map tiles and imagery) remain ordinary
 * subresources. File/content access, geolocation, popups, downloads and
 * third-party cookies are disabled. No token or session value is ever passed
 * to this class.
 */
class GlobeWebViewHost(
    private val engine: FlutterEngine,
    private val assets: AssetManager,
) : MethodChannel.MethodCallHandler {

    companion object {
        const val CHANNEL = "resqnet.globe/native"
        const val HOST = "appassets.androidplatform.net"
        const val PATH_PREFIX = "/globe/"
        const val ASSET_ROOT = "flutter_assets/assets/globe"
        private const val MAX_ASSET_PATH = 200
        private val SAFE_ASSET_PATH = Regex("^[A-Za-z0-9._/-]+$")
    }

    private val channel = MethodChannel(engine.dartExecutor.binaryMessenger, CHANNEL)
    private var webView: WebView? = null
    private var attachedIdentifier: Long? = null

    fun attach() {
        channel.setMethodCallHandler(this)
    }

    fun detach() {
        channel.setMethodCallHandler(null)
        webView = null
        attachedIdentifier = null
    }

    override fun onMethodCall(call: MethodCall, result: MethodChannel.Result) {
        when (call.method) {
            "attach" -> attachWebView(call, result)
            "reload" -> {
                webView?.reload()
                result.success(null)
            }
            "dispose" -> {
                webView = null
                attachedIdentifier = null
                result.success(null)
            }
            else -> result.notImplemented()
        }
    }

    private fun attachWebView(call: MethodCall, result: MethodChannel.Result) {
        val identifier = (call.argument<Number>("webViewIdentifier"))?.toLong()
        if (identifier == null || identifier <= 0L) {
            result.error("bad_arguments", "A positive WebView identifier is required.", null)
            return
        }
        val view = WebViewFlutterAndroidExternalApi.getWebView(engine, identifier)
        if (view == null) {
            result.error("webview_not_found", "The plugin WebView could not be resolved.", null)
            return
        }
        configure(view)
        webView = view
        attachedIdentifier = identifier
        result.success(null)
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun configure(view: WebView) {
        // Explicitly guarantee hardware acceleration for WebGL / MapLibre 3D canvas backing store.
        view.setLayerType(View.LAYER_TYPE_HARDWARE, null)

        val settings = view.settings
        // JavaScript is required by the MapLibre renderer and is restricted to
        // the local document by the navigation policy below.
        settings.javaScriptEnabled = true
        settings.domStorageEnabled = true
        settings.databaseEnabled = true
        settings.useWideViewPort = true
        settings.loadWithOverviewMode = true
        settings.allowFileAccess = false
        settings.allowContentAccess = false
        @Suppress("DEPRECATION")
        settings.allowFileAccessFromFileURLs = false
        @Suppress("DEPRECATION")
        settings.allowUniversalAccessFromFileURLs = false
        settings.setGeolocationEnabled(false)
        settings.javaScriptCanOpenWindowsAutomatically = false
        settings.setSupportMultipleWindows(false)
        settings.mediaPlaybackRequiresUserGesture = true
        settings.mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
        settings.cacheMode = WebSettings.LOAD_DEFAULT

        view.isVerticalScrollBarEnabled = false
        view.setBackgroundColor(Color.parseColor("#050A12"))
        // No file chooser, download, or window bridge is exposed.
        view.setDownloadListener { _, _, _, _, _ -> }
        CookieManager.getInstance().apply {
            setAcceptCookie(false)
            setAcceptThirdPartyCookies(view, false)
        }

        view.setWebViewClient(GlobeWebViewClient())
        // The webview_flutter plugin owns the WebChromeClient and rejects a
        // replacement (it must be its SecureWebChromeClient). Its default
        // denies permission requests, and new windows are disabled above, so
        // no chrome override is needed.
    }

    private inner class GlobeWebViewClient : WebViewClient() {

        override fun shouldInterceptRequest(
            view: WebView,
            request: WebResourceRequest,
        ): WebResourceResponse? {
            val uri = request.url
            if (isGlobeOrigin(uri)) {
                if (request.method.equals("OPTIONS", ignoreCase = true)) {
                    return WebResourceResponse(
                        "text/plain",
                        "UTF-8",
                        204,
                        "No Content",
                        mapOf(
                            "Cache-Control" to "no-cache",
                            "Access-Control-Allow-Origin" to "*",
                            "Access-Control-Allow-Methods" to "GET, HEAD, OPTIONS",
                            "Access-Control-Allow-Headers" to "*",
                        ),
                        ByteArrayInputStream(ByteArray(0)),
                    )
                }
                return localResource(uri)
            }
            if (uri.scheme == "https" && uri.host == HOST) {
                // Nothing else is exposed on the asset host.
                return notFound()
            }
            return super.shouldInterceptRequest(view, request)
        }

        override fun shouldOverrideUrlLoading(
            view: WebView,
            request: WebResourceRequest,
        ): Boolean = !isGlobeDocument(request.url)

        @Suppress("DEPRECATION")
        override fun shouldOverrideUrlLoading(view: WebView, url: String?): Boolean =
            url == null || !isGlobeDocument(Uri.parse(url))

        override fun onReceivedError(
            view: WebView,
            request: WebResourceRequest,
            error: WebResourceError,
        ) {
            if (request.isForMainFrame || isGlobeOrigin(request.url)) {
                report(
                    "load_error",
                    mapOf(
                        "code" to error.errorCode,
                        "message" to (error.description?.toString()?.take(200) ?: ""),
                    ),
                )
            }
        }

        override fun onReceivedHttpError(
            view: WebView,
            request: WebResourceRequest,
            errorResponse: WebResourceResponse,
        ) {
            if (request.isForMainFrame || isGlobeOrigin(request.url)) {
                report(
                    "http_error",
                    mapOf(
                        "code" to errorResponse.statusCode,
                        "message" to (errorResponse.reasonPhrase?.take(120) ?: ""),
                    ),
                )
            }
        }

        override fun onRenderProcessGone(
            view: WebView,
            detail: RenderProcessGoneDetail?,
        ): Boolean {
            webView = null
            attachedIdentifier = null
            report("renderer_gone", emptyMap())
            // The crashed renderer is unrecoverable; let Flutter show its
            // fallback and rebuild the WebView instead of killing the app.
            return true
        }
    }

    private fun isGlobeOrigin(uri: Uri): Boolean {
        if (uri.scheme != "https" || uri.host != HOST || uri.userInfo != null) {
            return false
        }
        if (uri.port != -1 && uri.port != 443) {
            return false
        }
        val path = uri.path ?: return false
        return path == "/globe" || path.startsWith(PATH_PREFIX)
    }

    private fun isGlobeDocument(uri: Uri): Boolean = isGlobeOrigin(uri)

    private fun localResource(uri: Uri): WebResourceResponse {
        val path = uri.path ?: return notFound()
        var relative = when {
            path == "/globe" -> "index.html"
            path == "/globe/" -> "index.html"
            path.startsWith(PATH_PREFIX) -> path.removePrefix(PATH_PREFIX)
            else -> return notFound()
        }
        if (relative.isEmpty()) {
            relative = "index.html"
        }
        if (relative.length > MAX_ASSET_PATH ||
            !SAFE_ASSET_PATH.matches(relative) ||
            relative.contains("..") ||
            relative.contains("\\") ||
            relative.startsWith("/")
        ) {
            return notFound()
        }

        val assetPath = "$ASSET_ROOT/$relative"
        return try {
            val stream = assets.open(assetPath, AssetManager.ACCESS_STREAMING)
            val encoding = if (isTextual(relative)) "UTF-8" else null
            WebResourceResponse(
                mimeTypeFor(relative),
                encoding,
                200,
                "OK",
                mapOf(
                    "Cache-Control" to "no-cache",
                    "X-Content-Type-Options" to "nosniff",
                    "Access-Control-Allow-Origin" to "*",
                    "Access-Control-Allow-Methods" to "GET, HEAD, OPTIONS",
                    "Access-Control-Allow-Headers" to "*",
                ),
                stream,
            )
        } catch (_: IOException) {
            notFound()
        }
    }

    private fun notFound(): WebResourceResponse =
        WebResourceResponse(
            "text/plain",
            "UTF-8",
            404,
            "Not Found",
            mapOf("Cache-Control" to "no-store"),
            ByteArrayInputStream(ByteArray(0)),
        )

    private fun isTextual(path: String): Boolean =
        path.endsWith(".html") ||
            path.endsWith(".js") ||
            path.endsWith(".mjs") ||
            path.endsWith(".css") ||
            path.endsWith(".json") ||
            path.endsWith(".svg") ||
            path.endsWith(".map")

    private fun mimeTypeFor(path: String): String = when {
        path.endsWith(".html") -> "text/html"
        path.endsWith(".js") || path.endsWith(".mjs") -> "text/javascript"
        path.endsWith(".css") -> "text/css"
        path.endsWith(".json") || path.endsWith(".map") -> "application/json"
        path.endsWith(".svg") -> "image/svg+xml"
        path.endsWith(".png") -> "image/png"
        path.endsWith(".jpg") || path.endsWith(".jpeg") -> "image/jpeg"
        path.endsWith(".webp") -> "image/webp"
        path.endsWith(".woff2") -> "font/woff2"
        path.endsWith(".woff") -> "font/woff"
        path.endsWith(".ttf") -> "font/ttf"
        else -> "application/octet-stream"
    }

    private fun report(type: String, fields: Map<String, Any?>) {
        val payload = HashMap<String, Any?>(fields)
        payload["type"] = type
        try {
            channel.invokeMethod("nativeEvent", payload)
        } catch (_: Exception) {
            // The Dart side may already be gone; nothing to report to.
        }
    }
}
