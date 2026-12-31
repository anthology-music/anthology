package io.github.anthology_music.anthology

import com.sun.net.httpserver.HttpExchange
import com.sun.net.httpserver.HttpServer
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.net.InetSocketAddress

class UpdateDownloadTest {
    @get:Rule
    val folder = TemporaryFolder()

    private val content = ByteArray(200_000) { (it % 251).toByte() }
    private val asked = mutableListOf<String>()
    private val tokens = mutableListOf<String?>()
    private var answer: (HttpExchange) -> Unit = {}
    private val server = HttpServer.create(InetSocketAddress("127.0.0.1", 0), 0).apply {
        createContext("/") { exchange ->
            asked.add(exchange.requestURI.toString())
            tokens.add(exchange.requestHeaders.getFirst("Authorization"))
            answer(exchange)
            exchange.close()
        }
        start()
    }
    private val origin = "http://127.0.0.1:${server.address.port}"

    @After
    fun stops() = server.stop(0)

    private fun send(
        exchange: HttpExchange,
        status: Int,
        body: ByteArray = ByteArray(0),
        length: Long = body.size.toLong(),
    ) {
        exchange.sendResponseHeaders(status, if (length == 0L) -1 else length)
        if (body.isNotEmpty()) exchange.responseBody.write(body)
    }

    private fun offering(url: String, version: String = "0.2.0") {
        answer = { send(it, 200, """{"version":"$version","url":"$url","signature":"s"}""".toByteArray()) }
    }

    private fun ask() = UpdateDownload().ask(origin, "0.1.1", "token")

    private fun refused(block: () -> Unit): String = assertThrows(UpdateFailure::class.java, block).code

    @Test
    fun `asks the stored server as the desktop app does`() {
        offering("$origin/api/v1/media/apps/android-apk?sig=x")

        val offer = ask()!!

        assertEquals("0.2.0", offer.version)
        val encoded = "http%3A%2F%2F127.0.0.1%3A${server.address.port}"
        assertEquals(listOf("/api/v1/apps/update/android-apk?version=0.1.1&origin=$encoded"), asked)
        assertEquals(listOf("Bearer token"), tokens)
    }

    @Test
    fun `finds nothing newer in an empty answer`() {
        answer = { send(it, 204) }

        assertNull(ask())
    }

    @Test
    fun `fails for a refusal, a redirect and an answer it cannot read`() {
        for (status in listOf(401, 409, 500)) {
            answer = { send(it, status) }
            assertEquals("update_failed", refused { ask() })
        }
        answer = {
            it.responseHeaders.add("Location", "$origin/elsewhere")
            send(it, 302)
        }
        assertEquals("update_failed", refused { ask() })
        answer = { send(it, 200, "<html>".toByteArray()) }
        assertEquals("update_failed", refused { ask() })
        assertEquals("unavailable", refused { UpdateDownload().ask("", "0.1.1", "token") })
    }

    @Test
    fun `refuses a file that does not lie on the stored server`() {
        for (url in listOf(
            "http://elsewhere.test/a",
            "https://127.0.0.1:${server.address.port}/a",
            "http://127.0.0.1:1/a",
            "http://u:p@127.0.0.1:${server.address.port}/a",
            "/a",
        )) {
            offering(url)
            assertEquals(url, "update_refused", refused { ask() })
        }
    }

    private fun offer(path: String = "/file") = Offer(
        "0.2.0",
        okhttp3.HttpUrl.Builder().scheme(
            "http",
        ).host("127.0.0.1").port(server.address.port).encodedPath(path).build(),
    )

    private fun target() = File(folder.root, "anthology.apk")

    @Test
    fun `writes the whole file and returns its checksum`() {
        answer = { send(it, 200, content) }
        var last: Pair<Long, Long?>? = null

        val digest = UpdateDownload().fetch(offer(), target()) { received, total -> last = received to total }

        assertArrayEquals(content, target().readBytes())
        assertEquals(content.inputStream().use { UpdateDownload.copy(it, java.io.ByteArrayOutputStream()) }, digest)
        assertEquals(content.size.toLong() to content.size.toLong(), last)
        // The address is signed: no token goes with it.
        assertEquals(listOf<String?>(null), tokens)
    }

    @Test
    fun `leaves nothing of a download that breaks off, is redirected or too large`() {
        answer = { send(it, 200, content.copyOf(1_000), content.size.toLong()) }
        assertEquals("update_failed", refused { UpdateDownload().fetch(offer(), target()) { _, _ -> } })
        assertFalse(target().exists())

        answer = {
            it.responseHeaders.add("Location", "$origin/other")
            send(it, 302)
        }
        assertEquals("update_failed", refused { UpdateDownload().fetch(offer(), target()) { _, _ -> } })
        assertEquals("/file", asked.last())

        answer = { send(it, 200, content) }
        assertEquals("update_refused", refused { UpdateDownload(limit = 1_000).fetch(offer(), target()) { _, _ -> } })
        assertFalse(target().exists())

        // Without a length in the answer the limit holds all the same.
        answer = {
            it.sendResponseHeaders(200, 0)
            it.responseBody.write(content)
        }
        assertEquals("update_refused", refused { UpdateDownload(limit = 1_000).fetch(offer(), target()) { _, _ -> } })
        assertFalse(target().exists())
    }

    @Test
    fun `takes no more than the server offers`() {
        assertEquals(512L * 1024 * 1024, UpdateDownload.PACKAGE_LIMIT)
    }
}
