package io.github.anthology_music.anthology.proof

import android.app.Activity
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.app.job.JobService
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.os.Build
import android.os.Bundle
import android.os.IBinder
import android.os.PersistableBundle
import android.os.PowerManager
import android.util.Log
import androidx.annotation.RequiresApi
import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

/*
 * The proof of task 2.1 of change android-offline: does a transfer go on under the conditions of
 * design decision 3? One slow file is fetched by a user-initiated job (Android 14 on) or by a
 * foreground service, and everything that happens is logged under TAG. Not the app's download.
 *
 * adb shell am start -n <package>/.proof.ProofTransferActivity --es url <url>
 *     [--ez unmetered true] [--ez bind true] [--ez notVpn true] [--ez validated true]
 *     [--ez stay true] [--ez service true]
 */
private const val TAG = "TransferProof"
private const val CHANNEL = "proof-transfer"
private const val JOB = 21

private fun log(text: String) {
    Log.i(TAG, text)
}

private data class Options(
    val url: String,
    /** Require a network that is not metered. */
    val unmetered: Boolean,
    /** Open the connection on the network that the system names, not on the default one. */
    val bind: Boolean,
    /** Keep the builder's default NOT_VPN. */
    val notVpn: Boolean,
    /** Demand the internet, validated: the control for a network without it. */
    val validated: Boolean,
) {
    fun request(): NetworkRequest {
        val builder = NetworkRequest.Builder()
        if (!notVpn) builder.removeCapability(NetworkCapabilities.NET_CAPABILITY_NOT_VPN)
        if (unmetered) builder.addCapability(NetworkCapabilities.NET_CAPABILITY_NOT_METERED)
        if (validated) {
            builder.addCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
            builder.addCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)
        }
        return builder.build()
    }
}

private fun notification(context: Context): Notification {
    context.getSystemService(NotificationManager::class.java)
        .createNotificationChannel(NotificationChannel(CHANNEL, "Proof", NotificationManager.IMPORTANCE_LOW))
    return Notification.Builder(context, CHANNEL)
        .setSmallIcon(android.R.drawable.stat_sys_download)
        .setContentTitle("Transfer proof")
        .setOngoing(true)
        .build()
}

/** Fetches the rest of the file, again and again, until it is whole or `stopped`. */
private class Transfer(
    private val context: Context,
    private val url: String,
    private val network: () -> Network?,
    private val bind: Boolean,
    /** Whether a network that satisfies the request is there; the job is stopped instead. */
    private val allowed: () -> Boolean = { true },
) {
    @Volatile
    var stopped = false

    fun run(): Boolean {
        val target = File(context.filesDir, "proof-transfer.bin")
        var said = 0L
        while (!stopped) {
            if (!allowed()) {
                Thread.sleep(500)
                continue
            }
            try {
                val now = network()
                val address = URL(url)
                val connection = (if (bind && now != null) now.openConnection(address) else address.openConnection())
                    as HttpURLConnection
                connection.connectTimeout = 3000
                connection.readTimeout = 5000
                val from = target.length()
                if (from > 0) connection.setRequestProperty("Range", "bytes=$from-")
                if (connection.responseCode == 416) return true
                connection.inputStream.use { input ->
                    FileOutputStream(target, connection.responseCode == 206).use { out ->
                        val block = ByteArray(16 * 1024)
                        while (!stopped && allowed()) {
                            val read = input.read(block)
                            if (read < 0) return true
                            out.write(block, 0, read)
                            if (System.currentTimeMillis() - said >= 2000) {
                                said = System.currentTimeMillis()
                                log("received ${target.length()}")
                            }
                        }
                    }
                }
                connection.disconnect()
            } catch (error: IOException) {
                log("failed: $error")
                Thread.sleep(2000)
            }
        }
        return false
    }
}

class ProofTransferActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val options = Options(
            url = intent.getStringExtra("url").orEmpty(),
            unmetered = intent.getBooleanExtra("unmetered", false),
            bind = intent.getBooleanExtra("bind", false),
            notVpn = intent.getBooleanExtra("notVpn", false),
            validated = intent.getBooleanExtra("validated", false),
        )
        File(filesDir, "proof-transfer.bin").delete()
        // "service": the way of the older systems on a newer one.
        val job = !intent.getBooleanExtra("service", false)
        if (job && Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            schedule(options)
        } else {
            startForegroundService(
                Intent(this, ProofTransferService::class.java)
                    .putExtra("url", options.url)
                    .putExtra("unmetered", options.unmetered)
                    .putExtra("bind", options.bind)
                    .putExtra("notVpn", options.notVpn)
                    .putExtra("validated", options.validated),
            )
            log("service started")
        }
        // "stay": an activity to swipe away, on a system whose web view cannot run the app.
        if (!intent.getBooleanExtra("stay", false)) finish()
    }

    @RequiresApi(Build.VERSION_CODES.UPSIDE_DOWN_CAKE)
    private fun schedule(options: Options) {
        val extras = PersistableBundle().apply {
            putString("url", options.url)
            putBoolean("bind", options.bind)
        }
        val job = JobInfo.Builder(JOB, ComponentName(this, ProofTransferJob::class.java))
            .setUserInitiated(true)
            .setRequiredNetwork(options.request())
            .setEstimatedNetworkBytes(64L * 1024 * 1024, 0)
            .setExtras(extras)
            .build()
        val result = getSystemService(JobScheduler::class.java).schedule(job)
        log("job scheduled: ${result == JobScheduler.RESULT_SUCCESS}, ${options.request()}")
    }
}

@RequiresApi(Build.VERSION_CODES.UPSIDE_DOWN_CAKE)
class ProofTransferJob : JobService() {
    private var transfer: Transfer? = null

    override fun onStartJob(params: JobParameters): Boolean {
        val extras = params.extras
        log("job starts, network ${params.network}")
        setNotification(params, JOB, notification(this), JOB_END_NOTIFICATION_POLICY_REMOVE)
        val running = Transfer(this, extras.getString("url").orEmpty(), { params.network }, extras.getBoolean("bind"))
        transfer = running
        Thread {
            if (running.run()) {
                log("job done")
                jobFinished(params, false)
            }
        }.start()
        return true
    }

    override fun onNetworkChanged(params: JobParameters) {
        log("job network changed to ${params.network}")
    }

    override fun onStopJob(params: JobParameters): Boolean {
        log("job stopped, reason ${params.stopReason}")
        transfer?.stopped = true
        return true
    }
}

class ProofTransferService : Service() {
    private var transfer: Transfer? = null
    private var callback: ConnectivityManager.NetworkCallback? = null
    private var lock: PowerManager.WakeLock? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        log("service starts, redelivered ${flags and START_FLAG_REDELIVERY != 0}")
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(JOB, notification(this), ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
        } else {
            startForeground(JOB, notification(this))
        }
        if (intent == null || transfer != null) return START_REDELIVER_INTENT
        val options = Options(
            url = intent.getStringExtra("url").orEmpty(),
            unmetered = intent.getBooleanExtra("unmetered", false),
            bind = intent.getBooleanExtra("bind", false),
            notVpn = intent.getBooleanExtra("notVpn", false),
            validated = intent.getBooleanExtra("validated", false),
        )
        lock = getSystemService(PowerManager::class.java)
            .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "anthology:proof")
            .apply { acquire(10 * 60 * 1000L) }
        val networks = mutableSetOf<Network>()
        val found = object : ConnectivityManager.NetworkCallback() {
            override fun onAvailable(network: Network) {
                log("service network available $network")
                synchronized(networks) { networks.add(network) }
            }

            override fun onLost(network: Network) {
                log("service network lost $network")
                synchronized(networks) { networks.remove(network) }
            }
        }
        callback = found
        getSystemService(ConnectivityManager::class.java).registerNetworkCallback(options.request(), found)
        val running = Transfer(
            this,
            options.url,
            { synchronized(networks) { networks.lastOrNull() } },
            options.bind,
        ) { synchronized(networks) { networks.isNotEmpty() } }
        transfer = running
        Thread {
            if (running.run()) {
                log("service done")
                stopSelf()
            }
        }.start()
        return START_REDELIVER_INTENT
    }

    override fun onDestroy() {
        log("service destroyed")
        transfer?.stopped = true
        callback?.let { getSystemService(ConnectivityManager::class.java).unregisterNetworkCallback(it) }
        lock?.takeIf { it.isHeld }?.release()
    }
}
