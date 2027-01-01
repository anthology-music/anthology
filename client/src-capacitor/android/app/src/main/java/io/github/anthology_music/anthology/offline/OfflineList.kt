package io.github.anthology_music.anthology.offline

import io.github.anthology_music.anthology.player.FileKeys
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

/** The files one account needs: by track ID the keys, and the image IDs of covers. */
data class OfflineList(val tracks: Map<String, FileKeys> = emptyMap(), val covers: Set<String> = emptySet()) {
    /** Every file name the list holds. */
    fun names(): Set<String> = buildSet {
        tracks.values.forEach { keys -> listOfNotNull(keys.stored, keys.wanted).forEach(::add) }
        addAll(covers)
    }

    /** Whether only IDs and names of the server are in it. */
    fun valid(): Boolean = tracks.keys.all(Names::isUuid) && names().all(Names::isFileName)

    /** As `store.rs` writes it. */
    fun write(): String {
        val json = JSONObject()
        val rows = JSONObject()
        for ((track, keys) in tracks) {
            rows.put(track, JSONObject().putOpt(STORED, keys.stored).putOpt(WANTED, keys.wanted))
        }
        return json.put(TRACKS, rows).put(COVERS, JSONArray(covers.sorted())).toString()
    }

    companion object {
        private const val TRACKS = "tracks"
        private const val COVERS = "covers"
        private const val STORED = "stored"
        private const val WANTED = "wanted"

        /** Throws [JSONException] for what is no list; unknown fields are refused, as on the desktop. */
        fun read(text: String): OfflineList {
            val json = JSONObject(text)
            if (json.keys().asSequence().toSet() != setOf(TRACKS, COVERS)) throw JSONException("no list")
            val rows = json.getJSONObject(TRACKS)
            val tracks = rows.keys().asSequence().associateWith { track ->
                val keys = rows.getJSONObject(track)
                FileKeys(keys.string(STORED), keys.string(WANTED))
            }
            val covers = json.getJSONArray(COVERS)
            return OfflineList(tracks, (0 until covers.length()).map(covers::getString).toSet())
        }

        private fun JSONObject.string(name: String): String? = if (isNull(name)) null else getString(name)
    }
}
