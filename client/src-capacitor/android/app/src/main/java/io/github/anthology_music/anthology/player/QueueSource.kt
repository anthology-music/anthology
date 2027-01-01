package io.github.anthology_music.anthology.player

/** Which entries of an answer need an address; asking for one may start a transcode. */
enum class Which { CURRENT, NEXT }

/** Sound is wanted and there is none because of the network: just now, or for 15 seconds. */
enum class Starved { NOW, LONG }

/** What the player tells the server (design of change android-app, decision 5). */
data class Progress(
    /** The entry the player is at; null asks what is current and changes nothing. */
    val entryId: String?,
    /** 1 or -1 for a skip, 0 for a report. */
    val by: Int,
    val positionMs: Long,
    val playing: Boolean,
    val addresses: Set<Which>,
    // The following are set only for a source that keeps the queue itself (`playsStored`).
    /**
     * The entry the core is at now: it goes on to a prepared entry by itself, and may not be sent
     * back or cut off.
     */
    val at: String? = null,
    /** The ID of the play of `entryId`, so that one play is one whoever counts it. */
    val playId: String? = null,
    val starved: Starved? = null,
    /** "Next", "previous" or an entry that cannot be played: on to another stored entry. */
    val pressed: Boolean = false,
    /** Filled by the source: by entry ID the key of the file that the device has. */
    val stored: Map<String, String> = emptyMap(),
)

/**
 * A signed address and how long it is valid from the answer on, or the address of a stored file,
 * whose name is its `identity` (null: a stream). Two files of a track are never mixed.
 */
data class Address(val url: String, val expiresInMs: Long, val identity: String? = null)

data class Track(val title: String, val artist: String, val album: String, val durationMs: Long, val image: Address?)

/** An entry as an answer names it; `address` is null if it was not asked for or cannot be given. */
data class Entry(
    val id: String,
    val track: Track,
    val address: Address?,
    val trackId: String? = null,
    /** Names what the server would deliver; null without an original or from an older server. */
    val fileKey: String? = null,
)

data class Answer(
    val current: Entry?,
    val next: Entry?,
    /** Where the server has `current`. */
    val positionMs: Long,
    /** The device controls a zone: the player has nothing to play. */
    val zone: Boolean,
    val queueVersion: Long? = null,
    /**
     * Made by the device: an entry without an address is not stored, which does not say that it
     * cannot be delivered.
     */
    val fromDevice: Boolean = false,
    /** The device does not know what follows `current`: `next` being null says nothing. */
    val openEnd: Boolean = false,
    /** The answer to a return: the entry of the app is gone from the same queue. */
    val entryGone: Boolean = false,
)

sealed interface Reply {
    data class Answered(val answer: Answer) : Reply

    /** No connection, no answer in time, or a server that cannot answer just now: asked again. */
    data object NoAnswer : Reply

    /** The sign-in of the ticket has ended (`revoked`). */
    data object Refused : Reply

    /** The server does not accept the ticket for another reason: too old, or not one of its. */
    data object InvalidTicket : Reply

    /** The server does not take the request, and would not take it again. */
    data object Rejected : Reply
}

/** What a source may ask of the player; all on the thread of the core. */
interface SourceListener {
    val currentId: String?
    val positionMs: Long
    val wanted: Boolean

    /** The source learned something while the core waited. */
    fun askAgain()

    /** New entry IDs after a takeover, without touching the audio. */
    fun rename(old: String, new: String)

    /** The sign-in has ended. */
    fun refused()

    /** Something that the snapshot shows is different. */
    fun changed() {}
}

/**
 * Where the player learns what to play. It keeps the access it needs, also the new one that
 * each answer brings. The members with defaults are those of a source that keeps the queue and
 * can answer without the server ([StoredQueueSource]).
 */
interface QueueSource {
    /** `done` is called once, later, on the thread of the core. */
    fun progress(request: Progress, done: (Reply) -> Unit)

    /** The access to use from now on; null drops it. */
    fun ticket(ticket: String?)

    /** The account has stored files to play, also without a ticket. */
    val playsStored: Boolean get() = false

    /** There is no connection: the source answers from the device. */
    val alone: Boolean get() = false

    /** The server refused the ticket: the interface has to bring one. */
    val ticketNeeded: Boolean get() = false

    fun attach(listener: SourceListener) {}

    /** Who the player plays for from now on. */
    fun owner(owner: Owner?) {}

    /** The core is at this entry now; returns the ID of its play. */
    fun current(entryId: String): String? = null

    /** Where the current entry is: every 15 seconds and at every stop. */
    fun position(entryId: String, positionMs: Long) {}

    /** The interface started or chose something at the server: the copy of the queue is old. */
    fun replaced() {}

    /** Try to reach the server now. */
    fun retry() {}

    /** Done with true once the server is reached and knows what happened without it. */
    fun reach(done: (Boolean) -> Unit) = done(true)

    /** A stored file cannot be read; true if the source will not name it again. */
    fun unreadable(name: String): Boolean = false

    /** The system has no network. */
    fun networkLost() {}

    /** Plays that happened without the server and are not sent yet. */
    val unsentPlays: Int get() = 0

    /** Raised whenever [storedQueue] would answer something else but the current entry. */
    val queueRevision: Long get() = 0

    fun storedQueue(): StoredQueue = StoredQueue(0, null, emptyList())

    /** [storedQueue] once the IDs that a return has changed are all there. */
    fun settledQueue(done: (StoredQueue) -> Unit) = done(storedQueue())

    /**
     * Change the queue of the device. `done` gets what that asks of the player, or null if the
     * server is reached: the change belongs there.
     */
    fun edit(edit: QueueEdit, done: (Effect?) -> Unit) = done(null)
}
