package io.github.anthology_music.anthology.player

import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant

/** The bodies of the player's endpoints. */
object ProgressJson {
    fun request(request: Progress): String = JSONObject()
        .put("entry_id", request.entryId ?: JSONObject.NULL)
        .put("by", request.by)
        .put("position_ms", request.positionMs)
        .put("playing", request.playing)
        .put("addresses", JSONArray(request.addresses.sorted().map { it.name.lowercase() }))
        .apply {
            // Left out without stored files, so that the request is what it always was.
            if (request.playId != null) put("play_id", request.playId)
            if (request.stored.isNotEmpty()) put("stored", JSONObject(request.stored))
        }
        .toString()

    /** The body of `POST /api/v1/playback/player/return`. */
    fun back(back: Return): String = JSONObject()
        .put("now", time(back.nowMs))
        .put(
            "plays",
            JSONArray(
                back.plays.map {
                    JSONObject()
                        .put("id", it.id)
                        .put("track_id", it.trackId)
                        .put("recording_id", it.recordingId)
                        .put("played_at", time(it.playedAtMs))
                },
            ),
        )
        .apply {
            back.at?.let {
                put(
                    "at",
                    JSONObject()
                        .put("generation", it.generation)
                        .put("entry_id", it.entryId)
                        .put("track_id", it.trackId)
                        .put("position_ms", it.positionMs)
                        .put("playing", it.playing)
                        .put("play_id", it.playId ?: JSONObject.NULL),
                )
            }
            back.queue?.let {
                put(
                    "queue",
                    JSONObject()
                        .put("track_ids", JSONArray(it.trackIds))
                        .put("current", it.current ?: JSONObject.NULL)
                        .put("position_ms", it.positionMs)
                        .put("playing", it.playing)
                        .put("play_id", it.playId ?: JSONObject.NULL),
                )
            }
        }
        .toString()

    private fun time(ms: Long): String = Instant.ofEpochMilli(ms).toString()

    /** A page of the queue and the ticket it brings. */
    fun page(body: String): Pair<Page, String> {
        val data = JSONObject(body)
        val rows = data.getJSONArray("entries")
        val entries = List(rows.length()) { number -> copyEntry(rows.getJSONObject(number)) }
        val page = Page(
            data.getString("generation"),
            data.getLong("queue_version"),
            entries,
            if (data.isNull("next_after")) null else data.getString("next_after"),
        )
        return page to data.getString("ticket")
    }

    fun copyEntry(data: JSONObject) = CopyEntry(
        data.getString("id"),
        data.getString("track_id"),
        data.getString("recording_id"),
        data.text("title"),
        data.text("artist"),
        data.text("album"),
        if (data.isNull("duration_ms")) 0 else data.getLong("duration_ms"),
        data.textOrNull("cover"),
    )

    fun copyEntry(entry: CopyEntry): JSONObject = JSONObject()
        .put("id", entry.id)
        .put("track_id", entry.trackId)
        .put("recording_id", entry.recordingId)
        .put("title", entry.title)
        .put("artist", entry.artist)
        .put("album", entry.album)
        .put("duration_ms", entry.durationMs)
        .put("cover", entry.cover ?: JSONObject.NULL)

    /** The `detail` of a refusal, or null. */
    fun detail(body: String): String? = runCatching { JSONObject(body).textOrNull("detail") }.getOrNull()

    /**
     * The answer and the ticket it brings. The address of an entry's audio is made a full one on
     * `server`; one that is no path below it counts as none. Throws if the body is not an answer.
     */
    fun answer(body: String, server: String): Pair<Answer, String> {
        val data = JSONObject(body)
        val answer = Answer(
            data.objectOrNull("current")?.let { entry(it, server) },
            data.objectOrNull("next")?.let { entry(it, server) },
            data.getLong("position_ms"),
            data.getBoolean("zone"),
            if (data.isNull("queue_version")) null else data.getLong("queue_version"),
            entryGone = data.optBoolean("entry_gone", false),
        )
        return answer to data.getString("ticket")
    }

    private fun entry(data: JSONObject, server: String): Entry {
        val address = data.objectOrNull("address")?.let(::address)
        return Entry(
            data.getString("id"),
            Track(
                data.text("title"),
                data.text("artist"),
                data.text("album"),
                if (data.isNull("duration_ms")) 0 else data.getLong("duration_ms"),
                data.objectOrNull("image")?.let(::address),
            ),
            address?.let { signed -> below(server, signed.url)?.let { signed.copy(url = it) } },
            data.textOrNull("track_id"),
            data.textOrNull("file_key"),
        )
    }

    private fun address(data: JSONObject) = Address(data.getString("url"), data.getLong("expires_in") * 1000)

    private fun JSONObject.objectOrNull(name: String): JSONObject? = if (isNull(name)) null else getJSONObject(name)

    private fun JSONObject.text(name: String): String = if (isNull(name)) "" else getString(name)

    private fun JSONObject.textOrNull(name: String): String? = if (isNull(name)) null else getString(name)
}
