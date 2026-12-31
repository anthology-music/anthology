package io.github.anthology_music.anthology

import okhttp3.ConnectionPool
import okhttp3.Dns
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import okio.BufferedSink
import org.json.JSONObject
import java.util.concurrent.TimeUnit

/**
 * The request that renews the sign-in. Every use of a refresh token replaces it, and a request
 * repeated by itself could replace the pair that the first one brought. So it is sent at most
 * once: another address of the server is tried only while no connection could be opened. And
 * each renewal opens a connection of its own: one that was kept may have been closed by the
 * server, or destroyed by the system while the app was in the background, and the request that
 * finds that out cannot be repeated.
 */
class RenewalRequest(dns: Dns = Dns.SYSTEM) {
    private val client = OkHttpClient.Builder()
        .dns(dns)
        .connectionPool(ConnectionPool(0, 1, TimeUnit.SECONDS))
        .followRedirects(false)
        .followSslRedirects(false)
        .callTimeout(TIMEOUT_S, TimeUnit.SECONDS)
        .build()

    /** Fails when no answer comes. */
    fun send(server: String, token: String): Renewal {
        val request = Request.Builder()
            .url("$server/api/v1/auth/refresh")
            .post(once(JSONObject().put("refresh_token", token).toString()))
            .build()
        return client.newCall(request).execute().use { Renewal(it.code, it.body!!.string()) }
    }

    /** OkHttp sends such a body no second time, whatever went wrong after it began. */
    private fun once(json: String): RequestBody {
        val body = json.toRequestBody(JSON)
        return object : RequestBody() {
            override fun contentType() = body.contentType()

            override fun contentLength() = body.contentLength()

            override fun writeTo(sink: BufferedSink) = body.writeTo(sink)

            override fun isOneShot() = true
        }
    }

    private companion object {
        const val TIMEOUT_S = 20L
        val JSON = "application/json".toMediaType()
    }
}
