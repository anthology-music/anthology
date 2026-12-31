package io.github.anthology_music.anthology

import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONException
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.security.MessageDigest
import java.util.concurrent.TimeUnit

/** Why an update ends; `code` is the interface's (client/AGENTS.md). */
class UpdateFailure(val code: String) : Exception(code) {
    companion object {
        const val FAILED = "update_failed"
        const val REFUSED = "update_refused"
        const val UNAVAILABLE = "unavailable"
        const val NOT_INSTALLABLE = "not_installable"
        const val CANCELLED = "cancelled"
    }
}

/** A newer version that the server offers; its file lies on the stored server. */
data class Offer(val version: String, val url: HttpUrl)

/**
 * Asking the stored server for a newer .apk and fetching it (spec: client-apps, Updating the app
 * from the server), as the desktop app asks (`update.rs`). Nothing here is signed by the server:
 * [UpdateCheck] and the system decide what may be installed.
 */
class UpdateDownload(private val client: OkHttpClient = client(), private val limit: Long = PACKAGE_LIMIT) {
    /** Null if there is nothing newer than `installed`. */
    fun ask(server: String, installed: String, token: String): Offer? {
        val base = server.toHttpUrlOrNull() ?: throw UpdateFailure(UpdateFailure.UNAVAILABLE)
        val url = base.newBuilder()
            .addPathSegments("api/v1/apps/update/$PACKAGE")
            .addQueryParameter("version", installed)
            // Behind a proxy the server does not know its own address.
            .addQueryParameter("origin", ServerAddress.origin(base))
            .build()
        val request = Request.Builder().url(url).header("Authorization", "Bearer $token").build()
        val answer = guard {
            client.newCall(request).execute().use { response ->
                if (response.code == 204) return null
                // A redirect counts as a failure: the client follows none.
                if (response.code != 200) throw UpdateFailure(UpdateFailure.FAILED)
                val source = response.body!!.source()
                if (source.request(LARGEST_ANSWER + 1)) throw UpdateFailure(UpdateFailure.FAILED)
                source.buffer.readUtf8()
            }
        }
        val (version, address) = try {
            val json = JSONObject(answer)
            json.getString("version") to json.getString("url")
        } catch (_: JSONException) {
            throw UpdateFailure(UpdateFailure.FAILED)
        }
        val file = address.toHttpUrlOrNull()
        val same = file != null && file.scheme == base.scheme && file.host == base.host &&
            file.port == base.port && file.username.isEmpty() && file.password.isEmpty()
        if (!same) throw UpdateFailure(UpdateFailure.REFUSED)
        return Offer(version, file!!)
    }

    /**
     * Write the offered file to `target` and return its SHA-256. An incomplete or too large file
     * is deleted. `progress` gets the bytes received and, if the server says it, their total.
     */
    fun fetch(offer: Offer, target: File, progress: (Long, Long?) -> Unit): String {
        var whole = false
        try {
            val digest = guard {
                client.newCall(Request.Builder().url(offer.url).build()).execute().use { response ->
                    if (response.code != 200) throw UpdateFailure(UpdateFailure.FAILED)
                    val body = response.body!!
                    val total = body.contentLength().takeIf { it >= 0 }
                    if (total != null && total > limit) throw UpdateFailure(UpdateFailure.REFUSED)
                    var received = 0L
                    val digest = target.outputStream().use { out ->
                        copy(body.byteStream(), out) { read ->
                            received += read
                            if (received > limit) throw UpdateFailure(UpdateFailure.REFUSED)
                            progress(received, total)
                        }
                    }
                    if (total != null && received != total) throw UpdateFailure(UpdateFailure.FAILED)
                    digest
                }
            }
            whole = true
            return digest
        } finally {
            if (!whole) target.delete()
        }
    }

    private inline fun <T> guard(block: () -> T): T = try {
        block()
    } catch (_: IOException) {
        // The server is gone, the certificate is not trusted, or the storage is full.
        throw UpdateFailure(UpdateFailure.FAILED)
    }

    companion object {
        /** The server's `PACKAGE_LIMIT` (client_apps/packages.py). */
        const val PACKAGE_LIMIT = 512L * 1024 * 1024
        const val PACKAGE = "android-apk"
        private const val LARGEST_ANSWER = 16L * 1024
        private const val BLOCK = 64 * 1024

        /** Follows no redirect: the download stays with the stored server. */
        fun client(): OkHttpClient = OkHttpClient.Builder()
            .followRedirects(false)
            .followSslRedirects(false)
            .connectTimeout(5, TimeUnit.SECONDS)
            .readTimeout(60, TimeUnit.SECONDS)
            .build()

        /** Copy everything and return the SHA-256 of what was copied. */
        fun copy(from: InputStream, to: OutputStream, each: (Int) -> Unit = {}): String {
            val digest = MessageDigest.getInstance("SHA-256")
            val block = ByteArray(BLOCK)
            while (true) {
                val read = from.read(block)
                if (read < 0) break
                digest.update(block, 0, read)
                to.write(block, 0, read)
                each(read)
            }
            return UpdateCheck.hex(digest.digest())
        }
    }
}
