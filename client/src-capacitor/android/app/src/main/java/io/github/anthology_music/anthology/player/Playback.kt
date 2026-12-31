package io.github.anthology_music.anthology.player

import android.content.Context
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import io.github.anthology_music.anthology.BuildConfig
import io.github.anthology_music.anthology.ServerStore

/**
 * The one player of the app's process. It outlives the interface and the service: the service
 * shows it to the system, the plugin to the interface. Use it on the main thread only.
 */
class Playback private constructor(context: Context) {
    private val handler = Handler(Looper.getMainLooper())
    private val server = { ServerStore(context).url() }
    private val listeners = mutableSetOf<() -> Unit>()

    val engine = ExoEngine(context, server)

    private val scheduler = object : Scheduler {
        override fun now() = SystemClock.elapsedRealtime()

        override fun after(delayMs: Long, task: () -> Unit): () -> Unit {
            val run = Runnable { task() }
            handler.postDelayed(run, delayMs)
            return { handler.removeCallbacks(run) }
        }
    }

    val core = PlayerCore(
        engine,
        HttpQueueSource(engine.client, server) { handler.post(it) },
        scheduler,
        // The proof of the app cannot wait ten minutes.
        if (BuildConfig.PROOF) PROOF_SILENCE_LIMIT_MS else PlayerCore.SILENCE_LIMIT_MS,
    )

    init {
        engine.core = core
        core.listener = { listeners.forEach { it() } }
    }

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
