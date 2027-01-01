package io.github.anthology_music.anthology.player

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import io.github.anthology_music.anthology.BuildConfig
import io.github.anthology_music.anthology.ServerStore
import io.github.anthology_music.anthology.offline.AndroidDownloads
import java.io.File

/**
 * The one player of the app's process. It outlives the interface and the service: the service
 * shows it to the system, the plugin to the interface. Use it on the main thread only.
 */
class Playback private constructor(context: Context) {
    private val handler = Handler(Looper.getMainLooper())
    private val server = { ServerStore(context).url() }
    private val listeners = mutableSetOf<() -> Unit>()
    private val downloads = AndroidDownloads.get(context)
    private val connectivity = context.getSystemService(ConnectivityManager::class.java)

    val engine = ExoEngine(context, server, ::storedFile)

    private val scheduler = object : Scheduler {
        override fun now() = SystemClock.elapsedRealtime()

        override fun after(delayMs: Long, task: () -> Unit): () -> Unit {
            val run = Runnable { task() }
            handler.postDelayed(run, delayMs)
            return { handler.removeCallbacks(run) }
        }
    }

    private val source = StoredQueueSource(
        HttpQueueSource(engine.client, server) { handler.post(it) },
        ::store,
        scheduler,
        System::currentTimeMillis,
    )

    val core = PlayerCore(
        engine,
        source,
        scheduler,
        // The proof of the app cannot wait ten minutes.
        if (BuildConfig.PROOF) PROOF_SILENCE_LIMIT_MS else PlayerCore.SILENCE_LIMIT_MS,
    )

    init {
        engine.core = core
        core.listener = {
            shownRevision = source.queueRevision
            listeners.forEach { it() }
        }
        // A file that has come or gone changes what the queue shows as stored.
        downloads.addListener {
            handler.post { if (source.queueRevision != shownRevision) core.refresh() }
        }
        // The system says when there is a network to try, and when there is none.
        connectivity.registerDefaultNetworkCallback(
            object : ConnectivityManager.NetworkCallback() {
                override fun onAvailable(network: Network) {
                    // Without stored files the player is as it was without this.
                    if (source.playsStored) core.onNetworkBack()
                }

                override fun onLost(network: Network) = core.networkLost()
            },
            handler,
        )
    }

    private var shownRevision = 0L

    /** Who to play for; see [PlayerCore.start]. */
    fun start(owner: Owner, ticket: String?) {
        core.start(owner, ticket)
        // A start without any network: no callback says that there is none.
        if (connectivity.activeNetwork == null) core.networkLost()
    }

    /** The store of the account, if it is one of the stored server. */
    private fun store(owner: Owner): OfflineStore? {
        if (!isOfServer(owner.server, server())) return null
        return runCatching { downloads.folder()?.account(owner.account) }.getOrNull()
    }

    private fun storedFile(url: String): File? = downloads.folder()?.file(url.substringAfterLast('/'))
        ?.takeIf { it.toURI().toString() == url }

    fun addListener(listener: () -> Unit) {
        listeners.add(listener)
    }

    fun removeListener(listener: () -> Unit) {
        listeners.remove(listener)
    }

    companion object {
        private const val PROOF_SILENCE_LIMIT_MS = 2 * 60_000L

        private var instance: Playback? = null

        fun get(context: Context): Playback = instance ?: Playback(context.applicationContext).also { instance = it }
    }
}
