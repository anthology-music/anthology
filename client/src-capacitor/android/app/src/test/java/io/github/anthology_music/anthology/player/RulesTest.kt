package io.github.anthology_music.anthology.player

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class RulesTest {
    @Test
    fun `tells why a load failed`() {
        assertEquals(Failure.EXPIRED, failureOf(401, true))
        assertEquals(Failure.EXPIRED, failureOf(403, true))
        assertEquals(Failure.NETWORK, failureOf(502, true))
        assertEquals(Failure.NETWORK, failureOf(503, true))
        assertEquals(Failure.NETWORK, failureOf(504, true))
        assertEquals(Failure.SOURCE, failureOf(404, true))
        assertEquals(Failure.SOURCE, failureOf(500, true))
        // A redirect is not followed and is an answer like any other.
        assertEquals(Failure.SOURCE, failureOf(302, true))
        assertEquals(Failure.NETWORK, failureOf(null, true))
        // A file that cannot be decoded.
        assertEquals(Failure.SOURCE, failureOf(null, false))
    }

    @Test
    fun `gives a load up only for another reason than the network while it has the audio focus`() {
        assertTrue(retries(Failure.NETWORK, false))
        assertFalse(retries(Failure.EXPIRED, false))
        assertFalse(retries(Failure.SOURCE, false))
        assertTrue(retries(Failure.EXPIRED, true))
        assertTrue(retries(Failure.SOURCE, true))
    }

    @Test
    fun `admits the app itself and the system's controllers only`() {
        val own = "io.github.anthology_music.anthology"
        assertTrue(admits(own, own, false))
        assertTrue(admits(own, "com.android.systemui", true))
        assertFalse(admits(own, "com.example.other", false))
    }

    @Test
    fun `goes to the stored server only`() {
        val server = "https://music.example.org"
        assertTrue(isOfServer("https://music.example.org/api/v1/media/x?sig=1", server))
        assertTrue(isOfServer("https://MUSIC.example.org:443/x", server))
        assertTrue(isOfServer("http://192.168.1.10:8400/x", "http://192.168.1.10:8400"))
        assertFalse(isOfServer("http://music.example.org/x", server))
        assertFalse(isOfServer("https://music.example.org:8443/x", server))
        assertFalse(isOfServer("https://music.example.org.evil.example/x", server))
        assertFalse(isOfServer("https://music.example.org@evil.example/x", server))
        assertFalse(isOfServer("https://user@music.example.org/x", server))
        assertFalse(isOfServer("file:///data/x", server))
        assertFalse(isOfServer("/api/v1/media/x", server))
        assertFalse(isOfServer("https://music.example.org/x", null))
    }

    @Test
    fun `names the formats the device has decoders for`() {
        assertEquals(
            listOf("aac", "flac", "mp3", "wav"),
            playableFormats(setOf("audio/mp4a-latm", "audio/FLAC", "audio/mpeg", "video/avc")),
        )
        // AIFF has no reader in the media library, whatever the device decodes.
        assertEquals(listOf("wav"), playableFormats(setOf("audio/aiff", "audio/raw")))
    }

    @Test
    fun `puts only paths below the server`() {
        assertEquals("https://music.example.org/api/a", below("https://music.example.org/", "/api/a"))
        assertNull(below("https://music.example.org", "https://elsewhere.example.org/a"))
        assertNull(below("https://music.example.org", "@elsewhere.example.org/a"))
        assertNull(below(null, "/api/a"))
    }

    @Test
    fun `repeats a progress request only if it can succeed later`() {
        listOf(408, 429, 500, 502, 503, 504).forEach { assertFalse(isFinal(it)) }
        listOf(400, 403, 404, 409, 422).forEach { assertTrue(isFinal(it)) }
        assertFalse(isFinal(401))
    }

    @Test
    fun `shows the system loading while sound is awaited, and paused where nothing plays on`() {
        assertEquals(Shown.LOADING, shownAs(wanted = true, holds = true, idle = true, ended = false))
        assertEquals(Shown.LOADING, shownAs(wanted = true, holds = true, idle = false, ended = true))
        // The ten minutes ran out at the end of a track: paused there, not stopped.
        assertEquals(Shown.PAUSED, shownAs(wanted = false, holds = true, idle = false, ended = true))
        assertEquals(Shown.AS_IS, shownAs(wanted = false, holds = true, idle = true, ended = false))
        assertEquals(Shown.AS_IS, shownAs(wanted = true, holds = true, idle = false, ended = false))
        assertEquals(Shown.AS_IS, shownAs(wanted = true, holds = false, idle = true, ended = false))
    }
}
