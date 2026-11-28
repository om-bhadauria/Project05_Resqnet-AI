package com.resqnet.citizen

import android.content.Intent
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine

class MainActivity : FlutterActivity() {

    private var globeHost: GlobeWebViewHost? = null
    private var notificationHandler: NotificationIntentHandler? = null

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        globeHost = GlobeWebViewHost(flutterEngine, applicationContext.assets).also {
            it.attach()
        }
        notificationHandler = NotificationIntentHandler(this, flutterEngine).also {
            it.attach()
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        notificationHandler?.onNewIntent(intent)
    }

    override fun onRequestPermissionsResult(
        requestCode: Int,
        permissions: Array<out String>,
        grantResults: IntArray
    ) {
        if (notificationHandler?.onRequestPermissionsResult(requestCode, permissions, grantResults) == true) {
            return
        }
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
    }

    override fun onDestroy() {
        globeHost?.detach()
        globeHost = null
        notificationHandler?.detach()
        notificationHandler = null
        super.onDestroy()
    }
}
