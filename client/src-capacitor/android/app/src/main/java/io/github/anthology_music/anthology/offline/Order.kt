package io.github.anthology_music.anthology.offline

import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

/** One file to fetch: the key the interface planned, its estimated size and the tracks it is for. */
data class OrderFile(val key: String, val size: Long, val tracks: List<String>)

/** What the interface hands over to be downloaded (design of change android-offline, decision 3). */
data class Order(
    val account: String,
    val files: List<OrderFile>,
    val covers: List<String>,
    val unmeteredOnly: Boolean,
    /** The access of the downloads; it is sealed on the disk. */
    val ticket: String,
) {
    /** Every file name the order needs. */
    fun names(): Set<String> = buildSet {
        files.forEach { add(it.key) }
        addAll(covers)
    }

    fun valid(): Boolean = Names.isUuid(account) && names().all(Names::isFileName) &&
        files.all { file -> file.tracks.isNotEmpty() && file.tracks.all(Names::isUuid) }

    companion object {
        private const val ACCOUNT = "account"
        private const val FILES = "files"
        private const val COVERS = "covers"
        private const val UNMETERED = "unmeteredOnly"
        private const val TICKET = "ticket"
        private const val KEY = "key"
        private const val SIZE = "size"
        private const val TRACKS = "trackIds"

        private fun JSONArray.strings() = (0 until length()).map(::getString)

        /** Throws [JSONException] for what is no order. */
        fun read(json: JSONObject, ticket: String = json.getString(TICKET)): Order {
            val files = json.getJSONArray(FILES)
            return Order(
                json.getString(ACCOUNT),
                (0 until files.length()).map {
                    val file = files.getJSONObject(it)
                    OrderFile(file.getString(KEY), file.getLong(SIZE), file.getJSONArray(TRACKS).strings())
                },
                json.getJSONArray(COVERS).strings(),
                json.getBoolean(UNMETERED),
                ticket,
            )
        }
    }

    /** Without the ticket, which the keeper seals. */
    fun write(): JSONObject {
        val rows = JSONArray()
        files.forEach {
            rows.put(JSONObject().put(KEY, it.key).put(SIZE, it.size).put(TRACKS, JSONArray(it.tracks)))
        }
        return JSONObject().put(ACCOUNT, account).put(FILES, rows).put(COVERS, JSONArray(covers))
            .put(UNMETERED, unmeteredOnly)
    }
}

/** Why an order has ended. */
enum class Ended(val code: String) {
    DONE("done"),
    DISK_FULL("disk_full"),
    WRITE_FAILED("write_failed"),

    /** The server does not take the ticket any more: the next sync brings a new one. */
    REFUSED("refused"),
}

/** What the job has done, as the interface reads it. */
data class OrderState(
    /** Counts the orders. */
    val id: Long,
    val account: String,
    /** Files and covers of the order, and those that are there or have failed for good. */
    val total: Int,
    val done: Int,
    val received: Long,
    val expected: Long,
    /** A job is at work. */
    val active: Boolean,
    val unmeteredOnly: Boolean,
    /** By file key or image ID: why it will not come. */
    val failed: Map<String, String>,
    val ended: Ended?,
    /** The user pressed "Stop". */
    val stopped: Boolean,
) {
    val unfinished get() = ended == null && !stopped
}
