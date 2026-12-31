package io.github.anthology_music.anthology

import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.IOException
import java.io.OutputStream
import java.util.concurrent.TimeUnit

/** Saving a file of the server into a document that the user chose. */
object Saving {
    private const val BLOCK = 64 * 1024

    /** Follows no redirect: the download stays with the stored server. */
    fun client(): OkHttpClient = OkHttpClient.Builder()
        .followRedirects(false)
        .followSslRedirects(false)
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(60, TimeUnit.SECONDS)
        .build()

    /** The address of `path` below the server's; null if it would leave it. */
    fun address(server: String?, path: String): HttpUrl? {
        val base = server?.toHttpUrlOrNull() ?: return null
        if (!path.startsWith("/") || path.startsWith("//") || '\\' in path) return null
        val url = base.resolve(path) ?: return null
        return url.takeIf { it.scheme == base.scheme && it.host == base.host && it.port == base.port }
    }

    /**
     * Write the file at `url` to the document; false if it did not arrive whole. `progress` gets
     * the bytes received and, if the server says it, their total.
     */
    fun download(
        client: OkHttpClient,
        url: HttpUrl,
        document: () -> OutputStream?,
        progress: (Long, Long?) -> Unit,
    ): Boolean = try {
        client.newCall(Request.Builder().url(url).build()).execute().use { response ->
            if (response.code != 200) return false
            val body = response.body ?: return false
            val total = body.contentLength().takeIf { it >= 0 }
            val out = document() ?: return false
            var received = 0L
            out.use {
                val block = ByteArray(BLOCK)
                val source = body.byteStream()
                while (true) {
                    val read = source.read(block)
                    if (read < 0) break
                    it.write(block, 0, read)
                    received += read
                    progress(received, total)
                }
            }
            total == null || received == total
        }
    } catch (_: IOException) {
        false
    } catch (_: SecurityException) {
        false
    }
}
