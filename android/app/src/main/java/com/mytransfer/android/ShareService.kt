package com.mytransfer.android

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat

class ShareService : Service() {
    private var server: ShareHttpServer? = null
    private val handler = Handler(Looper.getMainLooper())
    private val cleanup = object : Runnable {
        override fun run() {
            ShareRepository.get(this@ShareService).removeExpired()
            handler.postDelayed(this, 60_000)
        }
    }

    override fun onCreate() {
        super.onCreate()
        createChannel()
        val openApp = PendingIntent.getActivity(
            this,
            0,
            Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        val stopSharing = PendingIntent.getService(
            this,
            1,
            Intent(this, ShareService::class.java).setAction(ACTION_STOP),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        val notification = NotificationCompat.Builder(this, CHANNEL)
            .setSmallIcon(android.R.drawable.stat_sys_upload)
            .setContentTitle("MyTransfer is ready")
            .setContentText("Files can be downloaded while this service is running")
            .setContentIntent(openApp)
            .addAction(0, "Stop sharing", stopSharing)
            .setOngoing(true)
            .build()
        ServiceCompat.startForeground(
            this,
            NOTIFICATION_ID,
            notification,
            if (Build.VERSION.SDK_INT >= 34) ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE else 0,
        )

        val repository = ShareRepository.get(this)
        repository.removeExpired()
        val wakeLock = getSystemService(PowerManager::class.java)
            .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "$packageName:transfer")
            .apply { setReferenceCounted(true) }
        try {
            server = ShareHttpServer(contentResolver, repository, wakeLock).also { it.start() }
        } catch (error: Exception) {
            Log.e(TAG, "Could not start file server", error)
            stopSelf()
            return
        }
        repository.setServerRunning(true)
        handler.postDelayed(cleanup, 60_000)
    }

    override fun onDestroy() {
        handler.removeCallbacks(cleanup)
        server?.stop()
        server = null
        ShareRepository.get(this).setServerRunning(false)
        super.onDestroy()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            stopSelf()
            return START_NOT_STICKY
        }
        return START_STICKY
    }
    override fun onBind(intent: Intent?): IBinder? = null

    private fun createChannel() {
        getSystemService(NotificationManager::class.java).createNotificationChannel(
            NotificationChannel(CHANNEL, "File sharing", NotificationManager.IMPORTANCE_LOW),
        )
    }

    companion object {
        private const val CHANNEL = "sharing"
        private const val NOTIFICATION_ID = 1
        private const val ACTION_STOP = "com.mytransfer.android.STOP_SHARING"
        private const val TAG = "MyTransferService"
    }
}
