package io.github.anthology_music.anthology.player

import android.util.Log
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

/**
 * The queue on the stored server, reached with the player's ticket. `server` is read and the
 * ticket taken when a request is made, so that a last report still leaves after both are gone.
 */
class HttpQueueSource(
    client: OkHttpClient,
    private val server: () -> String?,
    private val deliver: (() -> Unit) -> Unit,
) : QueueSource {
    private val client = client.newBuilder().callTimeout(TIMEOUT_S, TimeUnit.SECONDS).build()
    private val background = Executors.newCachedThreadPool()

    private var ticket: String? = null

    /** Counts the tickets given from outside: a late answer's must not replace a newer one. */
    private var given = 0

    override fun ticket(ticket: String?) {
        this.ticket = ticket
        given++
    }

    override fun progress(request: Progress, done: (Reply) -> Unit) {
        val base = server()
        val access = ticket
        val generation = given
        background.execute {
            val (reply, renewed) = post(base, access, request)
            deliver {
                if (renewed != null && generation == given) ticket = renewed
                done(reply)
            }
        }
    }

    /** The reply and the next ticket, if one came. */
    private fun post(base: String?, access: String?, request: Progress): Pair<Reply, String?> {
        if (base == null || access == null) return Reply.NoAnswer to null
        return runCatching {
            val call = Request.Builder()
                .url(below(base, PATH)!!)
                .header(HEADER, access)
                .post(ProgressJson.request(request).toRequestBody(JSON))
                .build()
            client.newCall(call).execute().use { response ->
                when (response.code) {
                    200 -> {
                        val (answer, ticket) = ProgressJson.answer(response.body!!.string(), base)
                        Reply.Answered(answer) to ticket
                    }

                    401 -> Reply.Refused to null

                    else -> if (isFinal(response.code)) {
                        Log.w(TAG, "progress rejected with status ${response.code}")
                        Reply.Rejected to null
                    } else {
                        Reply.NoAnswer to null
                    }
                }
            }
        }.getOrDefault(Reply.NoAnswer to null)
    }

    private companion object {
        const val TAG = "Anthology"
        const val PATH = "/api/v1/playback/progress"
        const val HEADER = "Anthology-Player-Ticket"
        const val TIMEOUT_S = 8L
        val JSON = "application/json".toMediaType()
    }
}
