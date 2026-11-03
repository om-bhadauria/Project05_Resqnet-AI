package com.resqnet.citizen

import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine

class MainActivity : FlutterActivity() {

    private var globeHost: GlobeWebViewHost? = null

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        globeHost = GlobeWebViewHost(flutterEngine, applicationContext.assets).also {
            it.attach()
        }
    }

    override fun onDestroy() {
        globeHost?.detach()
        globeHost = null
        super.onDestroy()
    }
}
