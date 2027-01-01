package io.github.anthology_music.anthology.offline

import okhttp3.Call
import okhttp3.OkHttpClient
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/**
 * One try to work on the order: over one network, until it is done, fails for the moment or is
 * cancelled. `client` is [bound] to that network.
 */
class Session(val client: OkHttpClient, val metered: Boolean) {
    private val ended = CountDownLatch(1)

    @Volatile
    private var call: Call? = null

    /** What to do to end the downloads that run, set by the run. */
    @Volatile
    internal var interrupt: () -> Unit = {}

    val cancelled get() = ended.count == 0L

    fun cancel() {
        ended.countDown()
        call?.cancel()
        interrupt()
    }

    /** False if it was cancelled meanwhile. */
    internal fun sleep(ms: Long): Boolean = !ended.await(ms, TimeUnit.MILLISECONDS)

    internal fun asking(next: Call): Call {
        call = next
        if (cancelled) next.cancel()
        return next
    }
}
