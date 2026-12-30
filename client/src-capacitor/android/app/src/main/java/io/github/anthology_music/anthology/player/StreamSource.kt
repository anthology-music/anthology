package io.github.anthology_music.anthology.player

import android.net.Uri
import androidx.annotation.OptIn
import androidx.media3.common.C
import androidx.media3.common.PlaybackException
import androidx.media3.common.util.UnstableApi
import androidx.media3.datasource.DataSource
import androidx.media3.datasource.DataSpec
import androidx.media3.datasource.HttpDataSource
import java.io.IOException
import java.io.InterruptedIOException
import java.util.concurrent.ConcurrentHashMap
import okhttp3.OkHttpClient
import okhttp3.Request

/**
 * What the loader needs to know beyond bytes: a transcode that is still being written is streamed
 * without a length and without ranges (spec: transcoding, Streaming while transcoding).
 */
class Streams(private val client: OkHttpClient) {
    /** Addresses that may only be opened once their file is finished. */
    private val needFinished: MutableSet<String> = ConcurrentHashMap.newKeySet()

    fun requireFinished(url: String) {
        needFinished.add(url)
    }

    fun mustWait(url: String): Boolean = url in needFinished

    fun finished(url: String) {
        needFinished.remove(url)
    }

    /**
     * Whether the file is complete: it answers a range. Any refusal counts as complete, so that
     * opening it reports the refusal.
     */
    @Throws(IOException::class)
    fun isFinished(url: String): Boolean {
        val request = Request.Builder().url(url).header("Range", "bytes=0-1").build()
        return client.newCall(request).execute().use { it.code != 200 }
    }
}

/** Waits for an unfinished file if it must, and reports what the answer says about the file. */
@OptIn(UnstableApi::class)
class StreamSource(
    private val upstream: HttpDataSource,
    private val streams: Streams,
    private val opened: (url: String, unfinished: Boolean) -> Unit,
) : DataSource by upstream {
    override fun open(dataSpec: DataSpec): Long {
        val url = dataSpec.uri.toString()
        if (streams.mustWait(url)) await(url, dataSpec)
        val length = upstream.open(dataSpec)
        opened(url, dataSpec.position == 0L && length == C.LENGTH_UNSET.toLong())
        return length
    }

    private fun await(url: String, dataSpec: DataSpec) {
        try {
            while (!streams.isFinished(url)) {
                opened(url, true)
                Thread.sleep(POLL_MS)
            }
        } catch (interrupted: InterruptedException) {
            throw InterruptedIOException(interrupted.message)
        } catch (error: IOException) {
            throw HttpDataSource.HttpDataSourceException(
                error,
                dataSpec,
                PlaybackException.ERROR_CODE_IO_NETWORK_CONNECTION_FAILED,
                HttpDataSource.HttpDataSourceException.TYPE_OPEN,
            )
        }
        streams.finished(url)
    }

    override fun getUri(): Uri? = upstream.uri

    override fun getResponseHeaders(): Map<String, List<String>> = upstream.responseHeaders

    private companion object {
        const val POLL_MS = 2_000L
    }
}
