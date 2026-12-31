package io.github.anthology_music.anthology.player

/** Which entries of an answer need an address; asking for one may start a transcode. */
enum class Which { CURRENT, NEXT }

/** What the player tells the server (design of change android-app, decision 5). */
data class Progress(
    /** The entry the player is at; null asks what is current and changes nothing. */
    val entryId: String?,
    /** 1 or -1 for a skip, 0 for a report. */
    val by: Int,
    val positionMs: Long,
    val playing: Boolean,
    val addresses: Set<Which>,
)

/** A signed address and how long it is valid from the answer on. */
data class Address(val url: String, val expiresInMs: Long)

data class Track(val title: String, val artist: String, val album: String, val durationMs: Long, val image: Address?)

/** An entry as an answer names it; `address` is null if it was not asked for or cannot be given. */
data class Entry(val id: String, val track: Track, val address: Address?)

data class Answer(
    val current: Entry?,
    val next: Entry?,
    /** Where the server has `current`. */
    val positionMs: Long,
    /** The device controls a zone: the player has nothing to play. */
    val zone: Boolean,
)

sealed interface Reply {
    data class Answered(val answer: Answer) : Reply

    /** No connection, no answer in time, or a server that cannot answer just now: asked again. */
    data object NoAnswer : Reply

    /** The server does not accept the ticket. */
    data object Refused : Reply

    /** The server does not take the request, and would not take it again. */
    data object Rejected : Reply
}

/**
 * Where the player learns what to play. It keeps the access it needs, also the new one that
 * each answer brings.
 */
interface QueueSource {
    /** `done` is called once, later, on the thread of the core. */
    fun progress(request: Progress, done: (Reply) -> Unit)

    /** The access to use from now on; null drops it. */
    fun ticket(ticket: String?)
}
