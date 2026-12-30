package io.github.anthology_music.anthology.player

import android.content.Context
import android.os.Handler
import android.os.Looper

/**
 * The one player of the app's process. It outlives the interface and the service: the service
 * shows it to the system, the plugin to the interface. Use it on the main thread only.
 */
class Playback private constructor(context: Context) {
    val engine = ExoEngine(context)
    private val wantedListeners = mutableSetOf<(Boolean) -> Unit>()
    private val handler = Handler(Looper.getMainLooper())

    val core = PlayerCore(
        engine,
        { delayMs, task ->
            val run = Runnable { task() }
            handler.postDelayed(run, delayMs)
            val cancel: () -> Unit = { handler.removeCallbacks(run) }
            cancel
        },
        { wanted -> wantedListeners.forEach { it(wanted) } },
    )

    init {
        engine.core = core
    }

    fun addWantedListener(listener: (Boolean) -> Unit) {
        wantedListeners.add(listener)
        listener(core.wanted)
    }

    fun removeWantedListener(listener: (Boolean) -> Unit) {
        wantedListeners.remove(listener)
    }

    companion object {
        private var instance: Playback? = null

        fun get(context: Context): Playback =
            instance ?: Playback(context.applicationContext).also { instance = it }
    }
}
