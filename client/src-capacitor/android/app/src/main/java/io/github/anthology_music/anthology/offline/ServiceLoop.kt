package io.github.anthology_music.anthology.offline

/** The networks the service may use, as the system reports them. */
interface Networks {
    /**
     * A try over the default network, once it suits the order; null if none does within
     * `timeoutMs`. The session is cancelled when that network stops suiting.
     */
    fun await(timeoutMs: Long): Session?
}

/**
 * What the foreground service does before Android 14 (design of change android-offline, decision
 * 3), where no job waits for a network: it pauses while the default network does not suit the
 * order, and tries again after a failure, for up to ten minutes without progress; then it ends.
 * The next start of the app goes on.
 */
class ServiceLoop(
    private val downloads: Downloads,
    private val networks: Networks,
    private val now: () -> Long,
    private val pause: (Long) -> Unit,
) {
    fun run() {
        var since = now()
        var progress = progress()
        var delay = FIRST_RETRY_MS
        while (true) {
            if (downloads.state()?.unfinished != true) return
            val left = PATIENCE_MS - (now() - since)
            if (left <= 0) return
            val session = networks.await(left) ?: return
            if (downloads.run(session) == Outcome.DONE) return
            val reached = progress()
            if (reached != progress) {
                progress = reached
                since = now()
                delay = FIRST_RETRY_MS
            }
            // A network that stopped to suit is waited for in `await`, not here.
            if (!session.cancelled) {
                pause(delay)
                delay = (delay * 2).coerceAtMost(LAST_RETRY_MS)
            }
        }
    }

    private fun progress() = downloads.state()?.let { it.done to it.received }

    companion object {
        const val PATIENCE_MS = 10 * 60_000L
        const val FIRST_RETRY_MS = 5_000L
        const val LAST_RETRY_MS = 60_000L
    }
}
