package io.github.anthology_music.anthology.player

import android.net.Uri
import androidx.annotation.OptIn
import androidx.media3.common.util.UnstableApi
import androidx.media3.datasource.DataSource
import androidx.media3.datasource.DataSpec
import androidx.media3.datasource.FileDataSource
import androidx.media3.datasource.TransferListener
import java.io.File
import java.io.FileNotFoundException

/**
 * `file:` addresses go to [files], everything else to [streams]. Of the files only those are
 * opened that `stored` knows, the ones of the offline store: never a path from an answer.
 */
@OptIn(UnstableApi::class)
class StoredFileSource(
    private val streams: DataSource,
    private val stored: (String) -> File?,
    private val files: DataSource = FileDataSource(),
) : DataSource {
    private var open: DataSource? = null

    override fun addTransferListener(transferListener: TransferListener) {
        streams.addTransferListener(transferListener)
        files.addTransferListener(transferListener)
    }

    override fun open(dataSpec: DataSpec): Long {
        val source = if (dataSpec.uri.scheme == "file") {
            stored(dataSpec.uri.toString()) ?: throw FileNotFoundException("not a file of the store")
            files
        } else {
            streams
        }
        open = source
        return source.open(dataSpec)
    }

    override fun read(buffer: ByteArray, offset: Int, length: Int): Int = open!!.read(buffer, offset, length)

    override fun getUri(): Uri? = open?.uri

    override fun getResponseHeaders(): Map<String, List<String>> = open?.responseHeaders.orEmpty()

    override fun close() {
        val source = open ?: return
        open = null
        source.close()
    }
}
