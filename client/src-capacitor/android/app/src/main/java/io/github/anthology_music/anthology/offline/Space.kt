package io.github.anthology_music.anthology.offline

import java.io.File

/** The free space of the storage a folder is on, and how much of it has to stay. */
class Space(val minimum: Long = MINIMUM_FREE, private val free: (File) -> Long = File::getUsableSpace) {
    /** Bytes a download may still take. */
    fun available(folder: File): Long = (free(folder) - minimum).coerceAtLeast(0)

    /** Throws unless `more` bytes can be written and the minimum stays free. */
    fun check(folder: File, more: Long) {
        val found = free(folder)
        if (found < minimum || found - minimum < more) throw StoreFailure(StoreFailure.DISK_FULL)
    }

    companion object {
        /** What stays free on a phone (spec: offline, Storage space). */
        const val MINIMUM_FREE = 1L shl 30
    }
}

/** What a function of the store rejects with: the codes of `failure.rs`. */
class StoreFailure(val code: String) : Exception(code) {
    companion object {
        const val UNAVAILABLE = "unavailable"
        const val WRITE_FAILED = "write_failed"
        const val REFUSED_PATH = "refused_path"
        const val REDIRECTED = "redirected"
        const val HTTP_STATUS = "http_status"
        const val CONNECTION_LOST = "connection_lost"
        const val DISK_FULL = "disk_full"
        const val NOT_READY = "not_ready"
        const val CHANGED = "changed"
        const val BUSY = "busy"
        const val CANCELLED = "cancelled"
    }
}
