package io.github.anthology_music.anthology.player

import org.json.JSONArray
import org.json.JSONObject

/** What [StoredQueueSource] keeps on the device per account, as the documents it writes. */
internal class QueueCopy(
    val generation: String,
    val version: Long,
    val entries: List<CopyEntry>,
    /** Every entry of the queue was read. */
    val complete: Boolean,
    /** The last entry here is the last of the queue. */
    val toEnd: Boolean,
) {
    fun write(): String = JSONObject()
        .put("generation", generation)
        .put("version", version)
        .put("complete", complete)
        .put("to_end", toEnd)
        .put("entries", JSONArray(entries.map(ProgressJson::copyEntry)))
        .toString()

    companion object {
        /** Null if there is none or it cannot be read: it is read from the server again. */
        fun read(text: String?): QueueCopy? = text?.let {
            runCatching {
                val data = JSONObject(it)
                val rows = data.getJSONArray("entries")
                QueueCopy(
                    data.getString("generation"),
                    data.getLong("version"),
                    List(rows.length()) { number -> ProgressJson.copyEntry(rows.getJSONObject(number)) },
                    data.getBoolean("complete"),
                    data.getBoolean("to_end"),
                )
            }.getOrNull()
        }
    }
}

/** The place in the queue; written often, apart from the entries. */
internal class Kept {
    var current: String? = null

    /** The track of `current`. */
    var trackId: String? = null
    var playId: String? = null
    var positionMs = 0L

    /** The plays counted last, so that none is written twice. */
    val counted = mutableListOf<String>()

    /** Something happened that the server does not know of. */
    var moved = false

    /** The user changed the queue without a connection. */
    var changed = false

    /** The server's queue was replaced: the copy is not to be played from. */
    var stale = false

    /** The entry that has ended. */
    var over: String? = null

    fun write(): String = JSONObject()
        .put("current", current ?: JSONObject.NULL)
        .put("track_id", trackId ?: JSONObject.NULL)
        .put("play_id", playId ?: JSONObject.NULL)
        .put("position_ms", positionMs)
        .put("counted", JSONArray(counted))
        .put("moved", moved)
        .put("changed", changed)
        .put("stale", stale)
        .toString()

    companion object {
        fun read(text: String?): Kept {
            val kept = Kept()
            if (text == null) return kept
            runCatching {
                val data = JSONObject(text)
                kept.current = if (data.isNull("current")) null else data.getString("current")
                kept.trackId = if (data.isNull("track_id")) null else data.getString("track_id")
                kept.playId = if (data.isNull("play_id")) null else data.getString("play_id")
                kept.positionMs = data.getLong("position_ms")
                val counted = data.getJSONArray("counted")
                for (number in 0 until counted.length()) kept.counted.add(counted.getString(number))
                kept.moved = data.getBoolean("moved")
                kept.changed = data.getBoolean("changed")
                kept.stale = data.getBoolean("stale")
            }
            return kept
        }
    }
}

/** When a play counts: at half the track or four minutes, the server's rule. */
fun threshold(durationMs: Long): Long = if (durationMs > 0) minOf(durationMs / 2, PLAY_AFTER_MS) else PLAY_AFTER_MS

private const val PLAY_AFTER_MS = 4 * 60 * 1000L
