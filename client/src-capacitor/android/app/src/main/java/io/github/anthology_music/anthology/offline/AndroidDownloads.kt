package io.github.anthology_music.anthology.offline

import android.app.job.JobInfo
import android.app.job.JobScheduler
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.os.Build
import android.util.Log
import androidx.annotation.RequiresApi
import io.github.anthology_music.anthology.KeystoreSealer
import io.github.anthology_music.anthology.ServerStore
import okhttp3.OkHttpClient
import java.util.concurrent.TimeUnit

/** The downloads of the app's process, and what the system needs for them. */
object AndroidDownloads {
    const val JOB = 2001

    private var shared: Downloads? = null

    private val client by lazy {
        OkHttpClient.Builder()
            .connectTimeout(CONNECT_S, TimeUnit.SECONDS)
            .readTimeout(READ_S, TimeUnit.SECONDS)
            .build()
    }

    @Synchronized
    fun get(context: Context): Downloads = shared ?: run {
        val app = context.applicationContext
        val server = { ServerStore(app).url() }
        Downloads(
            { server()?.let(OfflineFolders.of(app)::of) },
            server,
            KeystoreSealer(),
            SystemRunner(app),
            loaded = LoadedByPlayer,
        ).also { shared = it }
    }

    /** Whether the system does not count what goes over a network with these capabilities. */
    fun unmetered(capabilities: NetworkCapabilities): Boolean =
        capabilities.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_METERED) ||
            (
                Build.VERSION.SDK_INT >= Build.VERSION_CODES.R &&
                    capabilities.hasCapability(NetworkCapabilities.NET_CAPABILITY_TEMPORARILY_NOT_METERED)
                )

    /** A try over this network and no other. */
    fun session(context: Context, network: Network): Session {
        val capabilities = context.getSystemService(ConnectivityManager::class.java).getNetworkCapabilities(network)
        return Session(
            bound(client, network.socketFactory) { network.getAllByName(it).toList() },
            capabilities == null || !unmetered(capabilities),
        )
    }

    /**
     * A user-initiated data transfer job from Android 14 on, a foreground service before it
     * (design of change android-offline, decision 3).
     */
    private class SystemRunner(private val context: Context) : Runner {
        override fun start(unmeteredOnly: Boolean, bytes: Long) {
            // The system refuses when the app has just left the screen: the next time it is seen.
            runCatching {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
                    schedule(unmeteredOnly, bytes)
                } else {
                    context.startForegroundService(Intent(context, DownloadService::class.java))
                }
            }.onFailure { Log.w(TAG, "the downloads could not be started: $it") }
        }

        override fun stop() {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
                context.getSystemService(JobScheduler::class.java).cancel(JOB)
            } else {
                // Never `stopService`: the system ends the app if the service has been asked for
                // and is stopped before it could show its notification.
                DownloadService.wake()
            }
        }

        @RequiresApi(Build.VERSION_CODES.UPSIDE_DOWN_CAKE)
        private fun schedule(unmeteredOnly: Boolean, bytes: Long) {
            // Neither the internet nor a check of it: a server at home may be reached without.
            // And not the builder's NOT_VPN, or a job never starts behind a VPN.
            val network = NetworkRequest.Builder()
                .removeCapability(NetworkCapabilities.NET_CAPABILITY_NOT_VPN)
            if (unmeteredOnly) network.addCapability(NetworkCapabilities.NET_CAPABILITY_NOT_METERED)
            val job = JobInfo.Builder(JOB, ComponentName(context, DownloadJob::class.java))
                .setUserInitiated(true)
                .setRequiredNetwork(network.build())
                .setEstimatedNetworkBytes(bytes.coerceAtLeast(1), 0)
                .build()
            val result = context.getSystemService(JobScheduler::class.java).schedule(job)
            if (result != JobScheduler.RESULT_SUCCESS) Log.w(TAG, "the system did not take the job")
        }
    }

    private const val TAG = "Anthology"
    private const val CONNECT_S = 10L
    private const val READ_S = 60L
}
