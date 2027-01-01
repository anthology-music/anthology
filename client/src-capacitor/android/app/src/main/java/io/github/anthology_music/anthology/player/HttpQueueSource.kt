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
) : RemoteQueue {
    private val client = client.newBuilder().callTimeout(TIMEOUT_S, TimeUnit.SECONDS).build()
    private val background = Executors.newCachedThreadPool()

    private var ticket: String? = null

    /** Counts the tickets given from outside: a late answer's must not replace a newer one. */
    private var given = 0

    override fun ticket(ticket: String?) {
        this.ticket = ticket
        given++
    }

    override fun progress(request: Progress, done: (Reply) -> Unit) = ask(
        { url(it, PATH).post(ProgressJson.request(request).toRequestBody(JSON)) },
        { body, base -> ProgressJson.answer(body, base).let { Reply.Answered(it.first) to it.second } },
        { code, detail -> reply(code, detail, "progress") },
        done,
    )

    override fun handBack(back: Return, done: (Reply) -> Unit) = ask(
        { url(it, RETURN_PATH).post(ProgressJson.back(back).toRequestBody(JSON)) },
        { body, base -> ProgressJson.answer(body, base).let { Reply.Answered(it.first) to it.second } },
        { code, detail -> reply(code, detail, "return") },
        done,
    )

    override fun page(from: String?, after: String?, done: (PageReply) -> Unit) = ask(
        { base ->
            val query = url(base, QUEUE_PATH).build().url.newBuilder()
            if (after != null) {
                query.addQueryParameter("after", after)
            } else if (from != null) {
                query.addQueryParameter("from", from)
            }
            Request.Builder().url(query.build())
        },
        { body, _ -> ProgressJson.page(body).let { PageReply.Got(it.first) to it.second } },
        { code, _ -> if (code == 404) PageReply.Unknown else PageReply.NoAnswer },
        done,
        PageReply.NoAnswer,
    )

    private fun url(base: String, path: String) = Request.Builder().url(below(base, path)!!)

    private fun reply(code: Int, detail: String?, what: String): Reply = when {
        code == 401 -> if (detail == "revoked") Reply.Refused else Reply.InvalidTicket

        isFinal(code) -> {
            Log.w(TAG, "$what rejected with status $code")
            Reply.Rejected
        }

        else -> Reply.NoAnswer
    }

    private fun ask(
        request: (String) -> Request.Builder,
        read: (String, String) -> Pair<Reply, String>,
        refused: (Int, String?) -> Reply,
        done: (Reply) -> Unit,
    ) = ask(request, read, refused, done, Reply.NoAnswer)

    /** One request with the ticket; the next one that it brings is kept. */
    private fun <T> ask(
        request: (String) -> Request.Builder,
        read: (String, String) -> Pair<T, String>,
        refused: (Int, String?) -> T,
        done: (T) -> Unit,
        nothing: T,
    ) {
        val base = server()
        val access = ticket
        val generation = given
        background.execute {
            val (reply, renewed) = send(base, access, request, read, refused, nothing)
            deliver {
                if (renewed != null && generation == given) ticket = renewed
                done(reply)
            }
        }
    }

    /** The reply and the next ticket, if one came. */
    private fun <T> send(
        base: String?,
        access: String?,
        request: (String) -> Request.Builder,
        read: (String, String) -> Pair<T, String>,
        refused: (Int, String?) -> T,
        nothing: T,
    ): Pair<T, String?> {
        if (base == null || access == null) return nothing to null
        return runCatching {
            val call = request(base).header(HEADER, access).build()
            client.newCall(call).execute().use { response ->
                if (response.code == 200) {
                    read(response.body!!.string(), base)
                } else {
                    val detail = response.body?.string()?.let(ProgressJson::detail)
                    refused(response.code, detail) to null
                }
            }
        }.getOrDefault(nothing to null)
    }

    private companion object {
        const val TAG = "Anthology"
        const val PATH = "/api/v1/playback/progress"
        const val QUEUE_PATH = "/api/v1/playback/player/queue"
        const val RETURN_PATH = "/api/v1/playback/player/return"
        const val HEADER = "Anthology-Player-Ticket"
        const val TIMEOUT_S = 8L
        val JSON = "application/json".toMediaType()
    }
}
