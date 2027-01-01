package io.github.anthology_music.anthology.player

/** What the user does to the queue while there is no connection. */
sealed interface QueueEdit {
    /** A new queue of these tracks, played from the track `start` or the first. */
    data class Start(val tracks: List<StoredTrack>, val start: String?) : QueueEdit

    /** Tracks added after the current entry (`next`) or at the end. */
    data class Insert(val next: Boolean, val tracks: List<StoredTrack>) : QueueEdit

    /** Play this entry from its start. */
    data class Play(val id: String) : QueueEdit

    data class Remove(val id: String) : QueueEdit
}

/** What a change of the queue asks of the player. */
enum class Effect {
    NOTHING,

    /** The current entry is the same: what follows it may be another one. */
    FOLLOW,

    /** Another entry is current: playing or paused stays. */
    RELOAD,

    /** Another entry is current and the user wants to hear it. */
    PLAY,

    /** Nothing is current any more. */
    EMPTY,
}

/** An entry of the queue as the interface shows it without a connection. */
data class QueueRow(val entry: CopyEntry, val stored: Boolean)

/** The queue of the device; `currentId` is null if nothing is current. */
data class StoredQueue(val revision: Long, val currentId: String?, val entries: List<QueueRow>)
