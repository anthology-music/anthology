package io.github.anthology_music.anthology.offline

import io.github.anthology_music.anthology.player.FileKeys
import io.github.anthology_music.anthology.player.OfflineStore
import io.github.anthology_music.anthology.player.PlayMade
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject
import java.io.File
import java.util.concurrent.atomic.AtomicLong

/**
 * What the store keeps for one account: its list (`<account>.list.json`), the outbox of the
 * interface (`.outbox.json`), the plays the app counted (`.plays.json`), the setting "Prefer
 * stored music" (`.settings.json`) and the documents of the queue source (`.queue.json`,
 * `.state.json`). The list, the plays and the setting are read once and held in memory.
 *
 * The functions of [OfflineStore] run on the player's thread and never throw: what cannot be
 * written stays in memory, and the next write takes it along.
 */
class AccountStore internal constructor(private val folder: OfflineFolder, private val account: String) : OfflineStore {
    internal val listName = account + OfflineFolder.LIST

    /** Held for the plays and the documents, so that the player does not wait for a removal. */
    private val own = Any()

    @Volatile
    private var tracks: Map<String, FileKeys> = stored { list()?.tracks } ?: emptyMap()

    @Volatile
    override var preferStored: Boolean =
        stored { folder.readFile(path(SETTINGS)) { JSONObject(it).getBoolean(PREFER) } } ?: true
        private set

    private var made: List<PlayMade> = stored { folder.readFile(path(PLAYS), ::readPlays) } ?: emptyList()

    override fun keys(): Map<String, FileKeys> = tracks

    override fun file(name: String): String? = folder.address(name)

    override fun has(name: String): Boolean = folder.file(name) != null

    private val listChanges = AtomicLong()

    override val changes: Long get() = folder.changes + listChanges.get()

    override fun discard(name: String) {
        folder.drop(name)
        stored {
            updateList { list ->
                list.copy(
                    tracks = list.tracks.mapValues { (_, keys) ->
                        if (keys.stored == name) keys.copy(stored = null) else keys
                    },
                )
            }
        }
    }

    /** The account's list as it is written; null if there is none. */
    fun list(): OfflineList? = folder.readFile(path(LIST), OfflineList::read)

    /** What the interface writes: a key that the current order names is not taken out. */
    fun setList(list: OfflineList) = folder.exclusively {
        if (!list.valid()) throw StoreFailure(StoreFailure.REFUSED_PATH)
        write(folder.keepOrdered(stored { list() } ?: OfflineList(), list))
    }

    /** A change of the native part to the list, as one step: the download job adds keys. */
    fun updateList(change: (OfflineList) -> OfflineList) = folder.exclusively {
        val before = list() ?: return@exclusively
        val after = change(before)
        if (!after.valid()) throw StoreFailure(StoreFailure.REFUSED_PATH)
        if (after != before) write(after)
    }

    /** The setting, as the interface passes it on with the list. */
    fun setPreferStored(prefer: Boolean) = synchronized(own) {
        folder.replace(path(SETTINGS), JSONObject().put(PREFER, prefer).toString())
        preferStored = prefer
    }

    /** The interface's outbox (favorites); null removes it. */
    fun outbox(): String? = synchronized(own) { folder.readFile(path(OUTBOX)) { it } }

    fun setOutbox(outbox: String?) = synchronized(own) {
        if (outbox == null) folder.delete(path(OUTBOX)) else folder.replace(path(OUTBOX), outbox)
    }

    override fun read(document: String): String? = synchronized(own) {
        stored { folder.readFile(document(document)) { it } }
    }

    override fun write(document: String, text: String) {
        synchronized(own) { stored { folder.replace(document(document), text) } }
    }

    override fun plays(): List<PlayMade> = synchronized(own) { made }

    override fun add(play: PlayMade) {
        synchronized(own) {
            made = made + play
            writePlays()
        }
    }

    override fun remove(ids: Set<String>) {
        synchronized(own) {
            made = made.filterNot { it.id in ids }
            writePlays()
        }
    }

    internal fun forgetList() {
        tracks = emptyMap()
        listChanges.incrementAndGet()
    }

    internal fun close() {
        tracks = emptyMap()
        listChanges.incrementAndGet()
        synchronized(own) { made = emptyList() }
    }

    private fun write(list: OfflineList) {
        folder.replace(path(LIST), list.write())
        tracks = list.tracks
        listChanges.incrementAndGet()
    }

    private fun writePlays() {
        val plays = JSONArray()
        for (play in made) {
            plays.put(
                JSONObject().put(ID, play.id).put(TRACK, play.trackId).put(RECORDING, play.recordingId)
                    .put(PLAYED_AT, play.playedAtMs),
            )
        }
        stored { folder.replace(path(PLAYS), plays.toString()) }
    }

    private fun readPlays(text: String): List<PlayMade> {
        val plays = JSONArray(text)
        return (0 until plays.length()).map {
            val play = plays.getJSONObject(it)
            PlayMade(play.getString(ID), play.getString(TRACK), play.getString(RECORDING), play.getLong(PLAYED_AT))
        }
    }

    private fun path(suffix: String) = File(folder.folder, account + suffix)

    private fun document(name: String): File {
        require(name == QUEUE || name == STATE) { "no document of the source" }
        return path(".$name.json")
    }

    private fun <T> stored(block: () -> T): T? = try {
        block()
    } catch (_: StoreFailure) {
        null
    } catch (_: JSONException) {
        null
    }

    private companion object {
        const val LIST = OfflineFolder.LIST
        const val OUTBOX = ".outbox.json"
        const val PLAYS = ".plays.json"
        const val SETTINGS = ".settings.json"
        const val QUEUE = "queue"
        const val STATE = "state"
        const val PREFER = "preferStored"
        const val ID = "id"
        const val TRACK = "trackId"
        const val RECORDING = "recordingId"
        const val PLAYED_AT = "playedAtMs"
    }
}
