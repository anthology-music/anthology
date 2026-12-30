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
}
