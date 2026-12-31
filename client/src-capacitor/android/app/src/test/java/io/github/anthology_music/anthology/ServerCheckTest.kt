package io.github.anthology_music.anthology

import okhttp3.OkHttpClient
import org.json.JSONArray
import org.json.JSONObject
import org.junit.AfterClass
import org.junit.Assert.assertEquals
import org.junit.BeforeClass
import org.junit.Test
import java.io.ByteArrayInputStream
import java.io.File
import java.io.FilterOutputStream
import java.io.InputStream
import java.io.OutputStream
import java.io.SequenceInputStream
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.nio.file.Files
import java.security.KeyStore
import java.security.cert.CertificateFactory
import java.util.Collections
import java.util.concurrent.TimeUnit
import javax.net.ssl.KeyManagerFactory
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSocket
import javax.net.ssl.TrustManagerFactory
import javax.net.ssl.X509TrustManager
import kotlin.concurrent.thread

/** The table that the desktop app's check runs too. */
private val table = JSONObject(File("../../../shared/server-check-cases.json").readText())

private fun JSONArray.objects(): List<JSONObject> = (0 until length()).map(::getJSONObject)

private fun JSONObject.strings(): Map<String, Int> = keys().asSequence().associateWith(::getInt)

private const val PASSWORD = "of-this-test-run"

/** An authority of this test run and the server certificate it signed for 127.0.0.1. */
private class Certificates(folder: File) {
    private val authority = File(folder, "ca.crt")
    private val server = File(folder, "server.p12")

    init {
        folder.mkdirs()
        val ca = File(folder, "ca.p12")
        val request = File(folder, "server.csr")
        val certificate = File(folder, "server.crt")
        keytool(
            ca, "-genkeypair", "-alias", "ca", "-keyalg", "EC", "-dname", "CN=Test authority",
            "-ext", "bc:c=ca:true", "-ext", "ku:c=keyCertSign", "-validity", "30",
        )
        keytool(server, "-genkeypair", "-alias", "server", "-keyalg", "EC", "-dname", "CN=127.0.0.1")
        keytool(server, "-certreq", "-alias", "server", "-file", request.path)
        keytool(
            ca, "-gencert", "-alias", "ca", "-infile", request.path, "-outfile",
            certificate.path, "-ext", "san=ip:127.0.0.1", "-ext", "eku=serverAuth", "-validity", "30",
        )
        keytool(ca, "-exportcert", "-alias", "ca", "-file", authority.path)
        keytool(server, "-importcert", "-noprompt", "-alias", "ca", "-file", authority.path)
        keytool(server, "-importcert", "-alias", "server", "-file", certificate.path)
    }

    private fun keytool(store: File, vararg arguments: String) {
        val tool = File(System.getProperty("java.home"), "bin/keytool").path
        val process = ProcessBuilder(
            tool,
            *arguments,
            "-keystore",
            store.path,
            "-storepass",
            PASSWORD,
            "-keypass",
            PASSWORD,
        ).redirectErrorStream(true).start()
        val said = process.inputStream.readBytes().decodeToString()
        check(process.waitFor(60, TimeUnit.SECONDS) && process.exitValue() == 0) { said }
    }

    fun context(): SSLContext {
        val keys = KeyStore.getInstance("PKCS12")
        server.inputStream().use { keys.load(it, PASSWORD.toCharArray()) }
        val managers = KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm())
        managers.init(keys, PASSWORD.toCharArray())
        return SSLContext.getInstance("TLS").apply { init(managers.keyManagers, null, null) }
    }

    /** A client that trusts this authority and no other. */
    fun client(): OkHttpClient {
        val trusted = KeyStore.getInstance("PKCS12").apply { load(null, null) }
        authority.inputStream().use {
            trusted.setCertificateEntry("ca", CertificateFactory.getInstance("X.509").generateCertificate(it))
        }
        val factory = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm())
        factory.init(trusted)
        val manager = factory.trustManagers.single() as X509TrustManager
        val context = SSLContext.getInstance("TLS").apply { init(null, arrayOf(manager), null) }
        return OkHttpClient.Builder()
            .sslSocketFactory(context.socketFactory, manager)
            // Long enough for a handshake on a busy runner; the silent server waits it out.
            .connectTimeout(4, TimeUnit.SECONDS)
            .readTimeout(4, TimeUnit.SECONDS)
            .callTimeout(5, TimeUnit.SECONDS)
            .build()
    }
}

/** Every piece is handed on at once. */
private class FlushingStream(stream: OutputStream) : FilterOutputStream(stream) {
    override fun write(bytes: ByteArray, offset: Int, length: Int) {
        out.write(bytes, offset, length)
        out.flush()
    }
}

/**
 * A server on 127.0.0.1. With TLS it still answers plain HTTP on the same port, so that a test
 * can see a fallback that must not happen.
 */
private class TestServer(
    private val tls: SSLContext?,
    private val answer: JSONObject,
    private val plain: JSONObject,
    private val places: Map<String, String>,
) : AutoCloseable {
    private val listener = ServerSocket(0, 50, InetAddress.getByName("127.0.0.1"))
    private val open = Collections.synchronizedList(mutableListOf<Socket>())

    /** Where TLS is spoken, behind the port that both ways come to. */
    private val secured = tls?.serverSocketFactory?.createServerSocket(0, 50, listener.inetAddress)

    /** Whether each handled request came over TLS. */
    val requests: MutableList<Boolean> = Collections.synchronizedList(mutableListOf())
    val address = "127.0.0.1:${listener.localPort}"

    init {
        accept(listener, ::serve)
        secured?.let { server ->
            accept(server) { socket ->
                (socket as SSLSocket).startHandshake()
                respond(socket, socket.getInputStream(), true)
            }
        }
    }

    private fun accept(server: ServerSocket, handle: (Socket) -> Unit) {
        thread(isDaemon = true) {
            while (!server.isClosed) {
                val socket = runCatching { server.accept() }.getOrNull() ?: break
                open.add(socket)
                thread(isDaemon = true) { runCatching { handle(socket) }.onFailure { socket.close() } }
            }
        }
    }

    private fun serve(socket: Socket) {
        val first = socket.getInputStream().read()
        if (first < 0) return socket.close()
        // 22 opens a TLS handshake.
        if (first == 22 && secured != null) {
            val inner = Socket(secured.inetAddress, secured.localPort).also { open.add(it) }
            inner.getOutputStream().write(first)
            thread(isDaemon = true) { relay(inner, socket) }
            relay(socket, inner)
        } else {
            val consumed = ByteArrayInputStream(byteArrayOf(first.toByte()))
            respond(socket, SequenceInputStream(consumed, socket.getInputStream()), false)
        }
    }

    private fun relay(from: Socket, to: Socket) {
        runCatching { from.getInputStream().copyTo(FlushingStream(to.getOutputStream()), 4096) }
        runCatching { to.shutdownOutput() }
    }

    private fun respond(socket: Socket, input: InputStream, secured: Boolean) {
        val head = StringBuilder()
        while (!head.endsWith("\r\n\r\n")) {
            val byte = input.read()
            if (byte < 0) return socket.close()
            head.append(byte.toChar())
            // Not HTTP, such as a TLS handshake at a server without TLS: as web servers do.
            if (head[0].code == 22) {
                return send(socket, "HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\n\r\n")
            }
        }
        requests.add(secured)
        val said = if (secured) answer else plain
        if (said.optBoolean("silence")) return
        if (said.optBoolean("hangup")) return socket.close()
        if (said.has("raw")) return send(socket, said.getString("raw"))
        val body = said.optString("body").repeat(said.optInt("repeat", 1))
        val text = StringBuilder("HTTP/1.1 ${said.optInt("status", 200)} X\r\nConnection: close\r\n")
        said.optJSONObject("headers")?.let { headers ->
            headers.keys().forEach { text.append("$it: ${filled(headers.getString(it), places)}\r\n") }
        }
        val length = body.encodeToByteArray().size
        when {
            said.optBoolean("cut_off") -> text.append("Content-Length: ${length + 9}\r\n\r\n$body")

            said.optBoolean("cut_off_chunked") ->
                text.append("Transfer-Encoding: chunked\r\n\r\n${length.toString(16)}\r\n$body\r\n")

            else -> text.append("Content-Length: $length\r\n\r\n$body")
        }
        send(socket, text.toString())
    }

    private fun send(socket: Socket, text: String) {
        runCatching {
            socket.getOutputStream().apply {
                write(text.encodeToByteArray())
                flush()
            }
        }
        socket.close()
    }

    override fun close() {
        listener.close()
        secured?.close()
        open.toList().forEach { runCatching { it.close() } }
    }
}

private fun filled(text: String, places: Map<String, String>): String =
    places.entries.fold(text.replace("{app}", ServerCheck.APP_ORIGIN)) { filled, (id, at) ->
        filled.replace("{$id}", at)
    }

class ServerCheckTest {
    @Test
    fun `reads what a user enters as the table says`() {
        for (row in table.getJSONArray("addresses").objects()) {
            val input = row.getString("input")
            val expected = row.optJSONArray("origins")?.let { list ->
                (0 until list.length()).map(list::getString)
            }
            assertEquals(input, expected, ServerAddress.candidates(input)?.map(ServerAddress::origin))
        }
    }

    @Test
    fun `answers every case of the table`() {
        val client = trusted.client()
        for (row in table.getJSONArray("cases").objects()) {
            val name = row.getString("name")
            val closed = ServerSocket(0).use { it.localPort }
            val places = mutableMapOf("closed" to "127.0.0.1:$closed")
            val servers = mutableMapOf<String, TestServer>()
            // In their order: a server may name those before it.
            for (server in row.getJSONArray("servers").objects()) {
                val tls = when (val kind = server.getString("tls")) {
                    "trusted" -> trusted.context()

                    "untrusted" -> untrusted.context()

                    // Speaks TLS but has no certificate to present.
                    "no_certificate" -> SSLContext.getInstance("TLS").apply { init(arrayOf(), null, null) }

                    "none" -> null

                    else -> error(kind)
                }
                val answer = server.getJSONObject("answer")
                val started = TestServer(tls, answer, server.optJSONObject("plain") ?: answer, places.toMap())
                places[server.getString("id")] = started.address
                servers[server.getString("id")] = started
            }
            try {
                val checked = ServerCheck(client).check(filled(row.getString("enter"), places))
                val expected = row.getJSONObject("expect")
                val url = if (expected.isNull("url")) null else filled(expected.getString("url"), places)
                val version = if (expected.isNull("version")) null else expected.getString("version")
                assertEquals(
                    name,
                    Checked(expected.getString("outcome"), url, url?.startsWith("https") == true, version),
                    checked,
                )
                row.optJSONObject("requests")?.strings()?.forEach { (id, count) ->
                    assertEquals("$name: $id", count, servers.getValue(id).requests.size)
                }
                row.optJSONObject("plain")?.strings()?.forEach { (id, count) ->
                    assertEquals("$name: plain $id", count, servers.getValue(id).requests.count { !it })
                }
            } finally {
                servers.values.forEach(TestServer::close)
            }
        }
    }

    @Test
    fun `asks no address that the system would not let it reach`() {
        val asked = mutableListOf<String>()
        val check = ServerCheck(OkHttpClient()) { url ->
            asked.add(ServerAddress.origin(url))
            true
        }
        assertEquals(
            Checked("local_network", "https://192.168.1.10:8400", true, null),
            check.check("192.168.1.10:8400"),
        )
        assertEquals(listOf("https://192.168.1.10:8400"), asked)
    }

    private companion object {
        lateinit var folder: File
        lateinit var trusted: Certificates
        lateinit var untrusted: Certificates

        @BeforeClass
        @JvmStatic
        fun certificates() {
            folder = Files.createTempDirectory("anthology-check").toFile()
            trusted = Certificates(File(folder, "trusted"))
            untrusted = Certificates(File(folder, "untrusted"))
        }

        @AfterClass
        @JvmStatic
        fun remove() {
            folder.deleteRecursively()
        }
    }
}
