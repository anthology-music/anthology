package io.github.anthology_music.anthology.player

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

private const val SERVER = "https://music.example.org"

class ProgressJsonTest {
    @Test
    fun `names every field of a request`() {
        val body = JSONObject(ProgressJson.request(Progress(null, 0, 61_000, true, setOf(Which.NEXT, Which.CURRENT))))
        assertEquals(setOf("entry_id", "by", "position_ms", "playing", "addresses"), body.keys().asSequence().toSet())
        assertEquals(true, body.isNull("entry_id"))
        assertEquals("""["current","next"]""", body.getJSONArray("addresses").toString())
        assertEquals(61_000L, body.getLong("position_ms"))
    }

    @Test
    fun `reads an answer and puts the audio's address on the server`() {
        val (answer, ticket) = ProgressJson.answer(
            """
            {"current":{"id":"12","title":"Song","artist":"Band","album":"Record","duration_ms":215000,
              "image":{"url":"/api/v1/media/images/a","expires_in":3600},
              "address":{"url":"/api/v1/media/originals/b","expires_in":60}},
             "next":{"id":"13","title":"Other","artist":null,"album":null,"duration_ms":1000,
              "image":null,"address":null},
             "position_ms":5,"zone":false,"ticket":"new"}
            """,
            SERVER,
        )
        assertEquals("new", ticket)
        assertEquals(5L, answer.positionMs)
        assertEquals(Address("$SERVER/api/v1/media/originals/b", 60_000), answer.current?.address)
        assertEquals(Address("/api/v1/media/images/a", 3_600_000), answer.current?.track?.image)
        assertEquals("", answer.next?.track?.artist)
        assertNull(answer.next?.address)
    }

    @Test
    fun `takes an address that is no path below the server for none`() {
        val (answer, _) = ProgressJson.answer(
            """
            {"current":{"id":"1","title":"","artist":"","album":"","duration_ms":1,"image":null,
              "address":{"url":"https://elsewhere.example.org/a","expires_in":60}},
             "next":null,"position_ms":0,"zone":false,"ticket":"t"}
            """,
            SERVER,
        )
        assertNull(answer.current?.address)
        assertNull(answer.next)
    }

    @Test
    fun `names the play and the stored files only if there are any`() {
        val request = Progress("1", 0, 5, true, setOf(Which.NEXT), at = "1", playId = "p", stored = mapOf("2" to "k"))
        val body = JSONObject(ProgressJson.request(request))
        assertEquals("p", body.getString("play_id"))
        assertEquals("k", body.getJSONObject("stored").getString("2"))
        assertEquals(false, body.has("at"))
    }

    @Test
    fun `reads the track, the file key and the version of the queue`() {
        val (answer, _) = ProgressJson.answer(
            """
            {"current":{"id":"12","track_id":"t","file_key":"k","title":"Song","artist":"Band","album":"Record",
              "duration_ms":1,"image":null,"address":null},
             "next":null,"position_ms":0,"zone":false,"ticket":"x","queue_version":7,"entry_gone":true}
            """,
            SERVER,
        )
        assertEquals("t" to "k", answer.current?.trackId to answer.current?.fileKey)
        assertEquals(7L, answer.queueVersion)
        assertEquals(true, answer.entryGone)
    }

    @Test
    fun `reads a page of the queue`() {
        val (page, ticket) = ProgressJson.page(
            """
            {"generation":"g","queue_version":3,"current_entry_id":"1","next_after":null,"ticket":"x",
             "entries":[{"id":"1","track_id":"t","recording_id":"r","title":"Song","artist":"Band",
               "album":"Record","duration_ms":9,"cover":null}]}
            """,
        )
        assertEquals(CopyEntry("1", "t", "r", "Song", "Band", "Record", 9, null), page.entries.single())
        assertEquals("g" to 3L, page.generation to page.version)
        assertNull(page.next)
        assertEquals("x", ticket)
    }

    @Test
    fun `writes what is handed back`() {
        val play = PlayMade("p", "t", "r", 0)
        val at = At("g", "4", "t", 9, true, "p")
        val queue = QueueBack(listOf("a", "b"), 1, 9, false, null)
        val body = JSONObject(ProgressJson.back(Return(1_000, listOf(play), at, null)))
        assertEquals("1970-01-01T00:00:01Z", body.getString("now"))
        assertEquals("1970-01-01T00:00:00Z", body.getJSONArray("plays").getJSONObject(0).getString("played_at"))
        assertEquals("4", body.getJSONObject("at").getString("entry_id"))
        assertEquals("t", body.getJSONObject("at").getString("track_id"))
        assertEquals(false, body.has("queue"))
        val handed = JSONObject(ProgressJson.back(Return(1_000, emptyList(), null, queue))).getJSONObject("queue")
        assertEquals("""["a","b"]""", handed.getJSONArray("track_ids").toString())
        assertEquals(true, handed.isNull("play_id"))
    }
}
