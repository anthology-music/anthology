package io.github.anthology_music.anthology

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Before
import org.junit.Test
import java.io.File

class ConnectLinkTest {
    /** Shared with the desktop app's reader of links (link.rs). */
    private val table = JSONObject(File("../../../shared/connect-link-cases.json").readText())

    private fun link(code: String) = "anthology://connect?server=https://a.test&code=$code"

    @Before
    fun forgets() {
        ConnectLinks.listener = null
        ConnectLinks.take()
    }

    @Test
    fun `reads an address and a code`() {
        val cases = table.getJSONArray("reads")
        for (i in 0 until cases.length()) {
            val case = cases.getJSONObject(i)
            val read = ConnectLinks.parse(case.getString("link"))
            assertEquals(case.getString("link"), case.getString("server"), read?.server)
            assertEquals(case.getString("link"), case.getString("code"), read?.code)
        }
    }

    @Test
    fun `refuses everything else`() {
        val cases = table.getJSONArray("refuses")
        for (i in 0 until cases.length()) {
            assertNull(cases.getString(i), ConnectLinks.parse(cases.getString(i)))
        }
    }

    @Test
    fun `a link is taken once, and the last one counts`() {
        var told = 0
        ConnectLinks.listener = { told += 1 }
        ConnectLinks.receive(link("first"))
        ConnectLinks.receive(link("second"))
        ConnectLinks.receive("anthology://connect?code=none")

        assertEquals("second", ConnectLinks.take()?.code)
        assertNull(ConnectLinks.take())
        assertEquals(2, told)
    }

    @Test
    fun `shows nothing of a link`() {
        assertEquals("ConnectLink { .. }", ConnectLinks.parse(link("secret")).toString())
    }
}
