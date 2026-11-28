package com.resqnet.citizen

import android.Manifest
import android.app.Activity
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.net.Uri
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel

class NotificationIntentHandler(
    private val activity: Activity,
    private val engine: FlutterEngine,
) : MethodChannel.MethodCallHandler {

    companion object {
        const val CHANNEL_NAME = "resqnet.notifications/native"
        const val NOTIFICATION_CHANNEL_ID = "resqnet_emergency_alerts"
        const val NOTIFICATION_CHANNEL_NAME = "Emergency Disaster Advisories"
        const val NOTIFICATION_CHANNEL_DESC = "High-priority public safety alerts and disaster warnings"
        const val REQUEST_CODE_POST_NOTIFICATIONS = 1001
        const val EXTRA_ALERT_ID = "com.resqnet.citizen.EXTRA_ALERT_ID"
    }

    private val channel = MethodChannel(engine.dartExecutor.binaryMessenger, CHANNEL_NAME)
    private var pendingPermissionResult: MethodChannel.Result? = null

    fun attach() {
        channel.setMethodCallHandler(this)
        createNotificationChannel()
    }

    fun detach() {
        channel.setMethodCallHandler(null)
        pendingPermissionResult = null
    }

    private fun createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val notificationManager = activity.getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager
            if (notificationManager != null) {
                val channel = NotificationChannel(
                    NOTIFICATION_CHANNEL_ID,
                    NOTIFICATION_CHANNEL_NAME,
                    NotificationManager.IMPORTANCE_HIGH
                ).apply {
                    description = NOTIFICATION_CHANNEL_DESC
                    enableLights(true)
                    lightColor = Color.RED
                    enableVibration(true)
                    vibrationPattern = longArrayOf(0, 500, 200, 500)
                    setShowBadge(true)
                }
                notificationManager.createNotificationChannel(channel)
            }
        }
    }

    override fun onMethodCall(call: MethodCall, result: MethodChannel.Result) {
        when (call.method) {
            "checkNotificationPermission" -> {
                val granted = checkPermission()
                result.success(granted)
            }
            "requestNotificationPermission" -> {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                    if (checkPermission()) {
                        result.success(true)
                    } else {
                        pendingPermissionResult = result
                        activity.requestPermissions(
                            arrayOf(Manifest.permission.POST_NOTIFICATIONS),
                            REQUEST_CODE_POST_NOTIFICATIONS
                        )
                    }
                } else {
                    result.success(NotificationManagerCompat.from(activity).areNotificationsEnabled())
                }
            }
            "showLocalNotification" -> {
                val id = call.argument<Int>("id") ?: (System.currentTimeMillis() % 100000).toInt()
                val title = call.argument<String>("title") ?: "Emergency Alert"
                val message = call.argument<String>("message") ?: ""
                val severity = call.argument<String>("severity") ?: "warning"
                val alertId = call.argument<String>("alertId")

                val success = showNotification(id, title, message, severity, alertId)
                result.success(success)
            }
            "launchSmsIntent" -> {
                val phoneNumber = call.argument<String>("phoneNumber") ?: ""
                val message = call.argument<String>("message") ?: ""
                val intentResult = launchSms(phoneNumber, message)
                result.success(intentResult)
            }
            "getInitialAlertId" -> {
                val alertId = activity.intent?.getStringExtra(EXTRA_ALERT_ID)
                result.success(alertId)
            }
            else -> result.notImplemented()
        }
    }

    private fun checkPermission(): Boolean {
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            ContextCompat.checkSelfPermission(
                activity,
                Manifest.permission.POST_NOTIFICATIONS
            ) == PackageManager.PERMISSION_GRANTED
        } else {
            NotificationManagerCompat.from(activity).areNotificationsEnabled()
        }
    }

    private fun showNotification(
        id: Int,
        title: String,
        message: String,
        severity: String,
        alertId: String?
    ): Boolean {
        return try {
            val intent = Intent(activity, MainActivity::class.java).apply {
                flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
                if (alertId != null) {
                    putExtra(EXTRA_ALERT_ID, alertId)
                }
            }

            val pendingIntentFlags = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            } else {
                PendingIntent.FLAG_UPDATE_CURRENT
            }

            val contentPendingIntent = PendingIntent.getActivity(
                activity,
                id,
                intent,
                pendingIntentFlags
            )

            val color = when (severity.lowercase()) {
                "critical", "extreme" -> Color.parseColor("#D32F2F")
                "warning" -> Color.parseColor("#FFA000")
                else -> Color.parseColor("#0288D1")
            }

            val priority = when (severity.lowercase()) {
                "critical", "extreme" -> NotificationCompat.PRIORITY_MAX
                "warning" -> NotificationCompat.PRIORITY_HIGH
                else -> NotificationCompat.PRIORITY_DEFAULT
            }

            val builder = NotificationCompat.Builder(activity, NOTIFICATION_CHANNEL_ID)
                .setSmallIcon(R.mipmap.ic_launcher)
                .setContentTitle(title)
                .setContentText(message)
                .setStyle(NotificationCompat.BigTextStyle().bigText(message))
                .setColor(color)
                .setPriority(priority)
                .setContentIntent(contentPendingIntent)
                .setAutoCancel(true)
                .setCategory(NotificationCompat.CATEGORY_ALARM)
                .setVisibility(NotificationCompat.VISIBILITY_PUBLIC)

            val notificationManager = NotificationManagerCompat.from(activity)
            notificationManager.notify(id, builder.build())
            true
        } catch (e: Exception) {
            false
        }
    }

    private fun launchSms(phoneNumber: String, message: String): Map<String, Any?> {
        return try {
            val uri = Uri.parse("smsto:${Uri.encode(phoneNumber)}")
            val intent = Intent(Intent.ACTION_SENDTO, uri).apply {
                putExtra("sms_body", message)
            }

            if (intent.resolveActivity(activity.packageManager) != null) {
                activity.startActivity(intent)
                mapOf(
                    "success" to true,
                    "status" to "messaging_app_opened",
                    "provider" to "sms_intent"
                )
            } else {
                // Fallback attempt with ACTION_VIEW sms:
                val viewUri = Uri.parse("sms:${Uri.encode(phoneNumber)}?body=${Uri.encode(message)}")
                val fallbackIntent = Intent(Intent.ACTION_VIEW, viewUri)
                if (fallbackIntent.resolveActivity(activity.packageManager) != null) {
                    activity.startActivity(fallbackIntent)
                    mapOf(
                        "success" to true,
                        "status" to "messaging_app_opened",
                        "provider" to "sms_intent"
                    )
                } else {
                    mapOf(
                        "success" to false,
                        "status" to "failed",
                        "error_code" to "no_sms_app",
                        "error_detail" to "No compatible SMS application found on device."
                    )
                }
            }
        } catch (e: Exception) {
            mapOf(
                "success" to false,
                "status" to "failed",
                "error_code" to "intent_launch_failed",
                "error_detail" to (e.message ?: "Failed to launch SMS intent")
            )
        }
    }

    fun onNewIntent(intent: Intent?) {
        val alertId = intent?.getStringExtra(EXTRA_ALERT_ID)
        if (alertId != null) {
            channel.invokeMethod("onNotificationTapped", alertId)
        }
    }

    fun onRequestPermissionsResult(
        requestCode: Int,
        permissions: Array<out String>,
        grantResults: IntArray
    ): Boolean {
        if (requestCode == REQUEST_CODE_POST_NOTIFICATIONS) {
            val granted = grantResults.isNotEmpty() && grantResults[0] == PackageManager.PERMISSION_GRANTED
            pendingPermissionResult?.success(granted)
            pendingPermissionResult = null
            return true
        }
        return false
    }
}
