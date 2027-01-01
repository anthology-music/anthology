package io.github.anthology_music.anthology.offline

import android.app.job.JobParameters
import android.app.job.JobService
import android.os.Build
import android.os.Handler
import android.os.Looper
import androidx.annotation.RequiresApi
import kotlin.concurrent.thread

/**
 * The user-initiated data transfer job. The system stops it when its network goes and starts it
 * again with the next one that suits, also if the app is closed by then.
 */
@RequiresApi(Build.VERSION_CODES.UPSIDE_DOWN_CAKE)
class DownloadJob : JobService() {
    private val main = Handler(Looper.getMainLooper())
    private var session: Session? = null
    private var notification: DownloadNotification? = null
    private var update: (() -> Unit)? = null

    override fun onStartJob(params: JobParameters): Boolean {
        val downloads = AndroidDownloads.get(this)
        val notification = DownloadNotification(this, downloads)
        setNotification(params, AndroidDownloads.JOB, notification.build(), JOB_END_NOTIFICATION_POLICY_REMOVE)
        unlisten()
        val shown = { notification.update(AndroidDownloads.JOB) }
        this.notification = notification
        update = shown
        downloads.addListener(shown)
        work(params)
        return true
    }

    override fun onNetworkChanged(params: JobParameters) {
        session?.cancel()
        work(params)
    }

    override fun onStopJob(params: JobParameters): Boolean {
        session?.cancel()
        session = null
        unlisten()
        return AndroidDownloads.get(this).state()?.unfinished == true
    }

    private fun work(params: JobParameters) {
        val network = params.network ?: return jobFinished(params, true)
        val downloads = AndroidDownloads.get(this)
        val next = AndroidDownloads.session(this, network)
        session = next
        thread(name = "downloads") {
            val outcome = downloads.run(next)
            main.post {
                // Stopped or on another network meanwhile: not this run's to say.
                if (session === next) {
                    session = null
                    unlisten()
                    jobFinished(params, outcome == Outcome.RETRY)
                }
            }
        }
    }

    private fun unlisten() {
        update?.let(AndroidDownloads.get(this)::removeListener)
        update = null
        notification?.close()
        notification = null
    }
}
