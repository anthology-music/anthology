package io.github.anthology_music.anthology.offline

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.graphics.drawable.Icon
import android.os.SystemClock
import io.github.anthology_music.anthology.MainActivity
import io.github.anthology_music.anthology.R
import kotlin.concurrent.thread

/** The notification of the downloads: how many files are there, and "Stop". */
class DownloadNotification(private val context: Context, private val downloads: Downloads) {
    private var shownAt = 0L
    private var closed = false

    fun build(): Notification {
        context.getSystemService(NotificationManager::class.java).createNotificationChannel(
            NotificationChannel(
                CHANNEL,
                context.getString(R.string.downloads_channel),
                NotificationManager.IMPORTANCE_LOW,
            ),
        )
        val state = downloads.state()
        val stop = PendingIntent.getBroadcast(
            context,
            0,
            Intent(context, DownloadStop::class.java),
            PendingIntent.FLAG_IMMUTABLE,
        )
        val open = PendingIntent.getActivity(
            context,
            0,
            Intent(context, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE,
        )
        val builder = Notification.Builder(context, CHANNEL)
            .setSmallIcon(android.R.drawable.stat_sys_download)
            .setContentTitle(context.getString(R.string.downloads_title))
            .setContentIntent(open)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .addAction(
                Notification.Action.Builder(
                    Icon.createWithResource(context, android.R.drawable.ic_menu_close_clear_cancel),
                    context.getString(R.string.downloads_stop),
                    stop,
                ).build(),
            )
        if (state != null) {
            builder.setContentText(context.getString(R.string.downloads_files, state.done, state.total))
                .setProgress(state.total, state.done, false)
        }
        return builder.build()
    }

    /** Show the state anew, at most once a second. Without the permission nothing is shown. */
    @Synchronized
    fun update(id: Int) {
        val now = SystemClock.elapsedRealtime()
        if (closed || now - shownAt < EVERY_MS) return
        shownAt = now
        context.getSystemService(NotificationManager::class.java).notify(id, build())
    }

    /** Show nothing more: a late update would leave a notification that nobody takes away. */
    @Synchronized
    fun close() {
        closed = true
    }

    private companion object {
        const val CHANNEL = "downloads"
        const val EVERY_MS = 1_000L
    }
}

/** "Stop" in the notification. */
class DownloadStop : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val downloads = AndroidDownloads.get(context)
        thread { downloads.stop() }
    }
}
