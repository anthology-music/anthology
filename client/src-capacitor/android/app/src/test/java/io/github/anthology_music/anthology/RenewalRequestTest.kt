package io.github.anthology_music.anthology

import okhttp3.Dns
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Test
import java.io.IOException
import java.io.InputStream
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.util.concurrent.CopyOnWriteArrayList
import kotlin.concurrent.thread

class RenewalRequestTest {
    /** The connection of each request that arrived. */
    private val requests = CopyOnWriteArrayList<Socket>()

    /** What the server answers; null: it reads the request and ends the connection. */
    private var answer: String? = response("200 OK")
    private val listener = ServerSocket(0, 10, InetAddress.getByName("127.0.0.1"))

    init {
        thread(isDaemon = true) {
            while (!listener.isClosed) {
                val socket = runCatching { listener.accept() }.getOrNull() ?: break
                thread(isDaemon = true) { serve(socket) }
            }
        }
    }

    @After
    fun stop() {
        listener.close()
        requests.forEach { it.close() }
    }

    private fun response(status: String, header: String = "") =
        "HTTP/1.1 $status\r\n${header}Content-Length: 2\r\n\r\n{}"

    private fun serve(socket: Socket) {
        val input = socket.getInputStream()
        // Kept open after an answer, as a server does.
        while (readRequest(input)) {
            requests.add(socket)
            val text = answer ?: break
            socket.getOutputStream().write(text.encodeToByteArray())
        }
        socket.close()
    }

    private fun readRequest(input: InputStream): Boolean {
        val head = StringBuilder()
        while (!head.endsWith("\r\n\r\n")) {
            val next = runCatching { input.read() }.getOrDefault(-1)
            if (next < 0) return false
            head.append(next.toChar())
        }
        val length = Regex("(?i)content-length: (\\d+)").find(head)!!.groupValues[1].toInt()
        repeat(length) { input.read() }
        return true
    }

    private val address get() = "http://music.test:${listener.localPort}"

    /** The server's name leads to these addresses, in this order. */
    private fun request(vararg addresses: String) = RenewalRequest(
        object : Dns {
            override fun lookup(hostname: String) = addresses.map(InetAddress::getByName)
        },
    )

    @Test
    fun `opens a connection of its own for each renewal`() {
        val renewal = request("127.0.0.1")

        assertEquals(Renewal(200, "{}"), renewal.send(address, "first"))
        assertEquals(Renewal(200, "{}"), renewal.send(address, "second"))

        assertEquals(2, requests.distinct().size)
    }

    @Test
    fun `tries another address while no connection could be opened`() {
        // Nothing listens on the first one, so nothing was sent to it.
        assertEquals(200, request("127.0.0.2", "127.0.0.1").send(address, "token").status)
        assertEquals(1, requests.size)
    }

    @Test
    fun `never sends a token a second time once it was written`() {
        answer = null

        assertThrows(IOException::class.java) {
            request("127.0.0.1", "127.0.0.1").send(address, "token")
        }

        assertEquals(1, requests.size)
    }

    @Test
    fun `does not send it again when the server asks for that`() {
        for (asking in listOf("408 Request Timeout", "503 Service Unavailable")) {
            requests.clear()
            answer = response(asking, "Retry-After: 0\r\n")

            assertEquals(asking.take(3).toInt(), request("127.0.0.1").send(address, "token").status)

            assertEquals(asking, 1, requests.size)
        }
    }
}
