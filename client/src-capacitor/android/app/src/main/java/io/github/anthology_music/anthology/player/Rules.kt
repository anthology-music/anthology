package io.github.anthology_music.anthology.player

import java.net.URI

/**
 * Why a load failed: `network` (no answer, 502 to 504), `expired` (the address was refused) or
 * `source`. `status` is the answer's, `transport` says that the request or its body failed.
 */
fun failureOf(status: Int?, transport: Boolean): Failure = when {
    status == 401 || status == 403 -> Failure.EXPIRED
    status in 502..504 -> Failure.NETWORK
    status != null -> Failure.SOURCE
    transport -> Failure.NETWORK
    else -> Failure.SOURCE
}

/**
 * Whether the media player tries a failed load again. While the audio focus is lent away it does so
 * after every failure: stopping at one would give the focus up, so that it never comes back.
 */
fun retries(failure: Failure, interrupted: Boolean): Boolean = failure == Failure.NETWORK || interrupted

/** What the system is told the player does, where that differs from the media player. */
enum class Shown { AS_IS, LOADING, PAUSED }

/**
 * While sound is wanted and the media player has nothing to play (no answer yet, an entry that is
 * skipped), it is loading: so the service stays in the foreground. A track that is over with
 * nothing after it and no wish for sound is paused.
 */
fun shownAs(wanted: Boolean, holds: Boolean, idle: Boolean, ended: Boolean): Shown = when {
    !holds -> Shown.AS_IS
    wanted && (idle || ended) -> Shown.LOADING
    !wanted && ended -> Shown.PAUSED
    else -> Shown.AS_IS
}

/** Who may control playback: the app itself and the system's controllers. */
fun admits(own: String, controller: String, trusted: Boolean): Boolean = controller == own || trusted

/** Whether a progress request with this answer can never succeed by being repeated. */
fun isFinal(status: Int): Boolean = status in 400..499 && status != 401 && status != 408 && status != 429

/** The full address of a path that the server names below its own; null for anything else. */
fun below(server: String?, path: String): String? {
    if (server == null || !path.startsWith("/")) return null
    return server.trimEnd('/') + path
}

/** Whether `url` lies on the server: the player and its covers go nowhere else. */
fun isOfServer(url: String, server: String?): Boolean {
    val wanted = server?.let(::originOf) ?: return false
    return originOf(url) == wanted
}

private fun originOf(url: String): Triple<String, String, Int>? {
    val uri = runCatching { URI(url) }.getOrNull() ?: return null
    val scheme = uri.scheme?.lowercase() ?: return null
    val host = uri.host?.lowercase() ?: return null
    val default = when (scheme) {
        "http" -> 80
        "https" -> 443
        else -> return null
    }
    if (uri.userInfo != null) return null
    return Triple(scheme, host, if (uri.port == -1) default else uri.port)
}

/** The decoder that each original format needs; WAV is read without one. */
private val DECODERS = mapOf(
    "aac" to "audio/mp4a-latm",
    "alac" to "audio/alac",
    "flac" to "audio/flac",
    "mp3" to "audio/mpeg",
    "opus" to "audio/opus",
    "vorbis" to "audio/vorbis",
)

/**
 * The formats of the server that this device plays, from the types of its audio decoders. AIFF is
 * never named: the media library has no reader for its container.
 */
fun playableFormats(decoders: Set<String>): List<String> {
    val types = decoders.map { it.lowercase() }.toSet()
    return (DECODERS.filterValues { it in types }.keys + "wav").sorted()
}
