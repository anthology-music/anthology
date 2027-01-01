package io.github.anthology_music.anthology.player

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Test
import java.io.File

private val table = JSONObject(File("../../../shared/offline-queue-cases.json").readText())

private fun cases(name: String) = table.getJSONArray(name).let { rows -> List(rows.length(), rows::getJSONObject) }

private fun JSONArray.strings() = List(length(), ::getString)

private fun JSONObject.index(name: String) = if (isNull(name)) null else getInt(name)

private fun track(id: String) = StoredTrack(id, "r-$id", id, "", "", 1_000, null)

private fun JSONObject.tracks(): List<StoredTrack> {
    val counted = optJSONObject("tracks")
    val ids = counted?.let { count -> List(count.getInt("count")) { "t$it" } } ?: getJSONArray("tracks").strings()
    return ids.map(::track)
}

private fun JSONObject.queue(): Rows {
    val rows = getJSONArray("entries")
    val entries = List(rows.length()) {
        val (id, track) = rows.getJSONArray(it).strings()
        track(track).entry(id)
    }
    return Rows(entries, index("current"), optLong("positionMs"))
}

/** The shared cases of `localQueue.ts`. */
class OfflineQueueTest {
    private var made = 0
    private val newId = { "new-${made++}" }

    @Test
    fun `finds the neighbour`() = cases("neighbour").forEach { case ->
        val stored = case.getJSONArray("stored").strings().toSet()
        val found = OfflineQueue.neighbour(case.queue(), case.getInt("by")) { it.trackId in stored }
        val expected = Neighbour(case.index("index"), case.getJSONArray("skipped").strings())
        assertEquals(case.getString("name"), expected, found)
    }

    @Test
    fun `replaces the queue`() = cases("replaced").forEach { case ->
        val start = if (case.isNull("start")) null else case.getString("start")
        val found = OfflineQueue.replaced(case.tracks(), start, newId)
        val expected = case.getJSONObject("expect")
        val name = case.getString("name")
        assertEquals(name, expected.index("current"), found.current)
        val tracks = found.entries.map { it.trackId }
        val all = expected.optJSONArray("tracks")
        if (all != null) {
            assertEquals(name, all.strings(), tracks)
        } else {
            assertEquals(name, expected.getInt("length"), tracks.size)
            assertEquals(
                name,
                expected.getString("first") to expected.getString("last"),
                tracks.first() to tracks.last(),
            )
        }
    }

    @Test
    fun `inserts tracks`() = cases("inserted").forEach { case ->
        val found = OfflineQueue.inserted(case.queue(), case.getString("mode") == "next", case.tracks(), newId)
        check(case, found)
    }

    @Test
    fun `removes an entry`() = cases("removed").forEach { case ->
        check(case, OfflineQueue.removed(case.queue(), case.getString("id")))
    }

    @Test
    fun `counts a play at the same share`() = cases("countsAfter").forEach { case ->
        assertEquals(case.getLong("afterMs"), threshold(case.getLong("durationMs")))
    }

    private fun check(case: JSONObject, found: Rows) {
        val expected = case.getJSONObject("expect")
        val name = case.getString("name")
        assertEquals(name, expected.getJSONArray("tracks").strings(), found.entries.map { it.trackId })
        assertEquals(name, expected.index("current"), found.current)
        assertEquals(name, expected.getLong("positionMs"), found.positionMs)
    }
}
