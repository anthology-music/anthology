package io.github.anthology_music.anthology.player

/** One entry of the app's copy of its queue. */
data class CopyEntry(
    val id: String,
    val trackId: String,
    val recordingId: String,
    val title: String,
    val artist: String,
    val album: String,
    val durationMs: Long,
    /** The image ID of the cover. */
    val cover: String?,
)

data class Page(
    val generation: String,
    val version: Long,
    val entries: List<CopyEntry>,
    /** `after` of the next page; null at the end of the queue. */
    val next: String?,
)

sealed interface PageReply {
    data class Got(val page: Page) : PageReply

    /** No connection or no access: read again after a later answer. */
    data object NoAnswer : PageReply

    /** The entry that the page was to start at is not in the queue. */
    data object Unknown : PageReply
}

/** Where the app is in a queue that it did not change. */
data class At(
    val generation: String,
    val entryId: String,
    /** Tells an entry the user removed from one whose track was deleted. */
    val trackId: String,
    val positionMs: Long,
    val playing: Boolean,
    val playId: String?,
)

/** The queue that the app started or changed without a connection. */
data class QueueBack(
    val trackIds: List<String>,
    val current: Int?,
    val positionMs: Long,
    val playing: Boolean,
    val playId: String?,
)

/** What the player hands back: plays, and where it is or its whole queue, or neither. */
data class Return(val nowMs: Long, val plays: List<PlayMade>, val at: At?, val queue: QueueBack?)

/** The server's endpoints of the player, with its ticket. */
interface RemoteQueue : QueueSource {
    /** The page from the entry `from` on, after the key `after`, or from the start. */
    fun page(from: String?, after: String?, done: (PageReply) -> Unit)

    fun handBack(back: Return, done: (Reply) -> Unit)
}
