package io.github.anthology_music.anthology.player

/** The keys of one track in the account's list: what is on the device and what the server names. */
data class FileKeys(val stored: String?, val wanted: String?)

/** A play that the app counted itself; `id` is the same the server would count it with. */
data class PlayMade(val id: String, val trackId: String, val recordingId: String, val playedAtMs: Long)

/**
 * What [StoredQueueSource] asks of the file store, for one account on one server. The store
 * keeps the account's list, the files, the outbox of plays and small documents of the source.
 * All calls come from the thread of the core and have to be quick; writes are complete when
 * they return.
 */
interface OfflineStore {
    /** The account's list: by track ID the keys of its files. */
    fun keys(): Map<String, FileKeys>

    /** The address of the complete file of this name (file key or image ID), or null. */
    fun file(name: String): String?

    /** Whether the complete file of this name is there. */
    fun has(name: String): Boolean = file(name) != null

    /** Counts the changes of the files and of the list. */
    val changes: Long

    /** The setting "Prefer stored music" (`prefer_offline`), which the interface passes on. */
    val preferStored: Boolean

    /** Take a file that cannot be read from the list of stored ones. */
    fun discard(name: String)

    /** A document of the source (`queue`, `state`); null if there is none. */
    fun read(document: String): String?

    fun write(document: String, text: String)

    /** The outbox of plays, oldest first. */
    fun plays(): List<PlayMade>

    fun add(play: PlayMade)

    fun remove(ids: Set<String>)
}
