package io.github.anthology_music.anthology

import com.sun.net.httpserver.HttpServer
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.ByteArrayOutputStream
import java.net.InetSocketAddress

class SavingTest {
    private val content = ByteArray(200_000) { (it % 251).toByte() }
    private val asked = mutableListOf<String>()
    private val server = HttpServer.create(InetSocketAddress("127.0.0.1", 0), 0).apply {
        createContext("/") { exchange ->
            asked.add(exchange.requestURI.toString())
            when (exchange.requestURI.path) {
                "/file" -> {
                    exchange.sendResponseHeaders(200, content.size.toLong())
                    exchange.responseBody.write(content)
                }

                "/short" -> {
                    exchange.sendResponseHeaders(200, content.size.toLong())
                    exchange.responseBody.write(content, 0, 1_000)
                }

                "/moved" -> {
                    exchange.responseHeaders.add("Location", "/file")
                    exchange.sendResponseHeaders(302, -1)
                }

                else -> exchange.sendResponseHeaders(404, -1)
            }
            exchange.close()
        }
        start()
    }
    private val origin = "http://127.0.0.1:${server.address.port}"
    private val document = ByteArrayOutputStream()

    @After
    fun stops() = server.stop(0)

    private fun download(path: String, progress: (Long, Long?) -> Unit = { _, _ -> }) =
        Saving.download(Saving.client(), Saving.address(origin, path)!!, { document }, progress)

    @Test
    fun `writes the whole file and says how far it is`() {
        var last: Pair<Long, Long?>? = null
        assertTrue(download("/file?sig=x") { received, total -> last = received to total })

        assertArrayEquals(content, document.toByteArray())
        assertEquals(content.size.toLong() to content.size.toLong(), last)
        assertEquals(listOf("/file?sig=x"), asked)
    }

    @Test
    fun `fails for a file that breaks off or is not there`() {
        assertFalse(download("/short"))
        assertFalse(download("/gone"))
    }

    @Test
    fun `follows no redirect`() {
        assertFalse(download("/moved"))
        assertEquals(listOf("/moved"), asked)
        assertEquals(0, document.size())
    }

    @Test
    fun `asks only below the stored server`() {
        for (path in listOf("https://elsewhere.test/x", "//elsewhere.test/x", "file", "/\\elsewhere.test/x")) {
            assertNull(path, Saving.address(origin, path))
        }
        assertNull(Saving.address(null, "/file"))
        assertEquals("$origin/file", Saving.address(origin, "/file").toString())
    }
}
