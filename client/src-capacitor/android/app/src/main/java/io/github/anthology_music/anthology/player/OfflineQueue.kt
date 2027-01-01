package io.github.anthology_music.anthology.player

/** A track as the interface hands it over for the queue without a connection. */
data class StoredTrack(
    val trackId: String,
    val recordingId: String,
    val title: String,
    val artist: String,
    val album: String,
    val durationMs: Long,
    val imageId: String?,
) {
    fun entry(id: String) = CopyEntry(id, trackId, recordingId, title, artist, album, durationMs, imageId)
}

/** The queue as its rules see it; `current` is an index, null if nothing is current. */
data class Rows(val entries: List<CopyEntry>, val current: Int?, val positionMs: Long)

data class Neighbour(val index: Int?, val skipped: List<String>)

/**
 * The rules of the queue without a connection. They are those of the desktop app
 * (`features/playback/localQueue.ts`); both are tested with `shared/offline-queue-cases.json`.
 */
object OfflineQueue {
    /** As many entries as the server's queue holds. */
    const val MAX_ENTRIES = 10_000

    /** The next stored entry from the current one in the direction `by`, and what is passed over. */
    fun neighbour(queue: Rows, by: Int, stored: (CopyEntry) -> Boolean): Neighbour {
        val skipped = mutableListOf<String>()
        var index = (queue.current ?: if (by > 0) -1 else queue.entries.size) + by
        while (index in queue.entries.indices) {
            val found = queue.entries[index]
            if (stored(found)) return Neighbour(index, skipped)
            skipped.add(found.id)
            index += by
        }
        return Neighbour(null, skipped)
    }

    /** A new queue of these tracks, starting at the track `start`. */
    fun replaced(tracks: List<StoredTrack>, start: String?, newId: () -> String): Rows {
        var first = tracks.indexOfFirst { it.trackId == start }.coerceAtLeast(0)
        var list = tracks
        if (list.size > MAX_ENTRIES) {
            list = list.subList(first, minOf(first + MAX_ENTRIES, list.size))
            first = 0
        }
        return Rows(list.map { it.entry(newId()) }, first.takeIf { list.isNotEmpty() }, 0)
    }

    /** The tracks added after the current entry (`next`) or at the end. */
    fun inserted(queue: Rows, next: Boolean, tracks: List<StoredTrack>, newId: () -> String): Rows {
        val current = queue.current
        val at = if (next && current != null) current + 1 else queue.entries.size
        val entries = queue.entries.toMutableList()
        entries.addAll(at, tracks.take(MAX_ENTRIES).map { it.entry(newId()) })
        return Rows(
            entries.take(MAX_ENTRIES),
            current ?: 0.takeIf { entries.isNotEmpty() },
            queue.positionMs,
        )
    }

    /** Without the entry; removing the current one makes its successor current. */
    fun removed(queue: Rows, id: String): Rows {
        val index = queue.entries.indexOfFirst { it.id == id }
        if (index < 0) return queue
        val entries = queue.entries.filter { it.id != id }
        var current = queue.current
        var position = queue.positionMs
        if (current != null) {
            if (index < current) {
                current -= 1
            } else if (index == current) {
                position = 0
                if (current >= entries.size) current = null
            }
        }
        return Rows(entries, current, position)
    }
}
