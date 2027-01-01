package io.github.anthology_music.anthology.offline

import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager
import android.os.SystemClock
import android.util.Log
import kotlin.concurrent.thread

/**
 * The foreground service `dataSync` before Android 14, with a wake lock. It follows the default
 * network as a job of a newer system does ([ServiceLoop]).
 */
class DownloadService : Service() {
    private val main = Handler(Looper.getMainLooper())
    private var working = false

    /** A start that came while the loop was ending. */
    private var again = false
    private var lastStart = 0
    private var wake: PowerManager.WakeLock? = null
    private var listener: (() -> Unit)? = null
    private var shown: DownloadNotification? = null
    private val networks = DefaultNetwork()

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val downloads = AndroidDownloads.get(this)
        val notification = shown ?: DownloadNotification(this, downloads).also { shown = it }
        try {
            show(notification)
        } catch (refused: IllegalStateException) {
            // Started again by the system in the background, where Android 12 and later may refuse
            // it: the next start of the app goes on.
            Log.w("Anthology", "the downloads may not run now: $refused")
            stopSelf(startId)
            return START_NOT_STICKY
        }
        live = this
        lastStart = startId
        if (listener != null) {
            if (working) again = true else work(downloads)
            // The new order may suit a network that the old one did not.
            networks.wake()
            return START_STICKY
        }
        val lock = getSystemService(PowerManager::class.java)
            .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "anthology:downloads")
            .apply { setReferenceCounted(false) }
        wake = lock
        lock.acquire(AWAKE_MS)
        val changed = {
            lock.acquire(AWAKE_MS)
            notification.update(AndroidDownloads.JOB)
        }
        listener = changed
        downloads.addListener(changed)
        getSystemService(ConnectivityManager::class.java).registerDefaultNetworkCallback(networks)
        work(downloads)
        return START_STICKY
    }

    private fun show(notification: DownloadNotification) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(AndroidDownloads.JOB, notification.build(), ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
        } else {
            startForeground(AndroidDownloads.JOB, notification.build())
        }
    }

    private fun work(downloads: Downloads) {
        again = false
        working = true
        thread(name = "downloads") {
            ServiceLoop(downloads, networks, SystemClock::elapsedRealtime, networks::pause).run()
            main.post {
                working = false
                if (again && !networks.closed) {
                    work(downloads)
                } else {
                    // Not if a newer start is on its way.
                    stopSelf(lastStart)
                }
            }
        }
    }

    override fun onDestroy() {
        if (live === this) live = null
        networks.close()
        shown?.close()
        listener?.let {
            AndroidDownloads.get(this).removeListener(it)
            getSystemService(ConnectivityManager::class.java).unregisterNetworkCallback(networks)
        }
        listener = null
        wake?.takeIf { it.isHeld }?.release()
        super.onDestroy()
    }

    /** The app's default network, once it suits the order. */
    private inner class DefaultNetwork :
        ConnectivityManager.NetworkCallback(),
        Networks {
        private val lock = Object()
        private var current: Pair<Network, NetworkCapabilities>? = null
        private var used: Pair<Network, Session>? = null

        @Volatile
        var closed = false
            private set

        override fun onCapabilitiesChanged(network: Network, networkCapabilities: NetworkCapabilities) {
            synchronized(lock) {
                current = network to networkCapabilities
                used?.let { (of, session) -> if (of != network || !suits(networkCapabilities)) session.cancel() }
                lock.notifyAll()
            }
        }

        override fun onLost(network: Network) {
            synchronized(lock) {
                if (current?.first == network) current = null
                used?.let { (of, session) -> if (of == network) session.cancel() }
                lock.notifyAll()
            }
        }

        override fun await(timeoutMs: Long): Session? = synchronized(lock) {
            val until = SystemClock.elapsedRealtime() + timeoutMs
            while (!closed && AndroidDownloads.get(this@DownloadService).state()?.unfinished == true) {
                val found = current
                if (found != null && suits(found.second)) {
                    val session = AndroidDownloads.session(this@DownloadService, found.first)
                    used = found.first to session
                    return session
                }
                val left = until - SystemClock.elapsedRealtime()
                if (left <= 0) break
                lock.wait(left)
            }
            null
        }

        /** Until the time is over, the network changes or the service ends. */
        fun pause(ms: Long) = synchronized(lock) { if (!closed) lock.wait(ms) }

        /** Look again whether there is anything to do. */
        fun wake() = synchronized(lock) { lock.notifyAll() }

        fun close() = synchronized(lock) {
            closed = true
            used?.second?.cancel()
            lock.notifyAll()
        }

        private fun suits(capabilities: NetworkCapabilities) =
            AndroidDownloads.get(this@DownloadService).state()?.unmeteredOnly != true ||
                AndroidDownloads.unmetered(capabilities)
    }

    companion object {
        @Volatile
        private var live: DownloadService? = null

        /** The order has ended or was stopped: a service that waits for a network ends itself. */
        fun wake() {
            live?.networks?.wake()
        }

        /** Renewed by every sign of the downloads. */
        private const val AWAKE_MS = 10 * 60_000L
    }
}
