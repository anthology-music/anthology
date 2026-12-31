package io.github.anthology_music.anthology.player

import org.json.JSONArray
import org.json.JSONObject

/** The bodies of `POST /api/v1/playback/progress`. */
object ProgressJson {
    fun request(request: Progress): String = JSONObject()
        .put("entry_id", request.entryId ?: JSONObject.NULL)
        .put("by", request.by)
        .put("position_ms", request.positionMs)
        .put("playing", request.playing)
        .put("addresses", JSONArray(request.addresses.sorted().map { it.name.lowercase() }))
        .toString()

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
        )
    }

    private fun address(data: JSONObject) = Address(data.getString("url"), data.getLong("expires_in") * 1000)

    private fun JSONObject.objectOrNull(name: String): JSONObject? = if (isNull(name)) null else getJSONObject(name)

    private fun JSONObject.text(name: String): String = if (isNull(name)) "" else getString(name)
}
