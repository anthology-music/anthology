package io.github.anthology_music.anthology.offline

import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.util.concurrent.CopyOnWriteArrayList
import kotlin.concurrent.thread

/** How an answer ends: whole, closed before its length, or chunked without an end. */
internal class Answer(
    val status: Int = 200,
    val body: ByteArray = ByteArray(0),
    val headers: Map<String, String> = emptyMap(),
    val framing: String = "whole",
    /** Runs between the head and the body. */
    val between: () -> Unit = {},
    /** Runs after the body, before the connection is closed. */
    val after: () -> Unit = {},
) {
    constructor(status: Int, body: String, headers: Map<String, String> = emptyMap(), framing: String = "whole") :
        this(status, body.encodeToByteArray(), headers, framing)
}

internal class Request(val path: String, val headers: Map<String, String>, val body: String = "") {
    val range get() = headers["range"]
    val ifRange get() = headers["if-range"]
}

/** A server for one test, which frames its answers as it is told. */
internal class Server(private val answer: (Request) -> Answer) : AutoCloseable {
    private val socket = ServerSocket(0, 50, InetAddress.getByName("127.0.0.1"))
    val requests = CopyOnWriteArrayList<Request>()
    val origin = "http://127.0.0.1:${socket.localPort}"
    val url = "$origin/api/v1/media/x?sig=1"

    init {
        thread(isDaemon = true) {
            while (!socket.isClosed) {
                val client = runCatching { socket.accept() }.getOrNull() ?: break
                thread(isDaemon = true) { runCatching { client.use(::serve) } }
            }
        }
    }

    private fun serve(client: Socket) {
        val input = client.getInputStream().bufferedReader(Charsets.ISO_8859_1)
        val path = input.readLine().split(" ")[1]
        val headers = generateSequence { input.readLine()?.takeIf { it.isNotEmpty() } }
            .associate { it.substringBefore(':').lowercase() to it.substringAfter(':').trim() }
        val length = headers["content-length"]?.toInt() ?: 0
        val body = CharArray(length)
        var read = 0
        while (read < length) read += input.read(body, read, length - read).also { check(it > 0) }
        val request = Request(path, headers, String(body))
        requests.add(request)
        val found = answer(request)
        val framing = when (found.framing) {
            "unfinished" -> "Transfer-Encoding: chunked"
            "cut" -> "Content-Length: ${found.body.size + 10}"
            else -> "Content-Length: ${found.body.size}"
        }
        val head = listOf("HTTP/1.1 ${found.status} X", "Connection: close", framing) +
            found.headers.map { (name, value) -> "$name: $value" }
        val out = client.getOutputStream()
        out.write((head.joinToString("\r\n") + "\r\n\r\n").toByteArray(Charsets.ISO_8859_1))
        out.flush()
        found.between()
        if (found.framing == "unfinished") {
            out.write("${found.body.size.toString(16)}\r\n".toByteArray())
            out.write(found.body)
            out.write("\r\n".toByteArray())
        } else {
            out.write(found.body)
        }
        out.flush()
        found.after()
    }

    override fun close() = socket.close()
}
