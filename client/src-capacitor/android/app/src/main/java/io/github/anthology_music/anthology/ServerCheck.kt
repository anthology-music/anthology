package io.github.anthology_music.anthology

import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import org.json.JSONException
import org.json.JSONObject
import java.io.IOException
import java.net.ProtocolException
import java.security.cert.CertPathValidatorException
import java.security.cert.CertificateException
import java.util.concurrent.TimeUnit
import javax.net.ssl.SSLException
import javax.net.ssl.SSLPeerUnverifiedException

/** The addresses of servers: what a user may enter and the origin it stands for. */
object ServerAddress {
    /**
     * The addresses to try for what was entered, the encrypted one first; null if it is not an
     * address of a server. A path, a query and credentials are refused: a server below a path is
     * not supported.
     */
    fun candidates(input: String): List<HttpUrl>? {
        val text = input.trim()
        if (text.isEmpty() || text.any { it.isWhitespace() || it.isISOControl() }) return null
        val named = if ("://" in text) listOf(text) else listOf("https://$text", "http://$text")
        return named.map { serverUrl(it) ?: return null }
    }

    private fun serverUrl(text: String): HttpUrl? {
        if ('\\' in text) return null
        // HttpUrl knows http and https only.
        val url = text.toHttpUrlOrNull() ?: return null
        val plain = url.username.isEmpty() && url.password.isEmpty() &&
            url.encodedQuery == null && url.encodedFragment == null && url.encodedPath == "/"
        return url.takeIf { plain }
    }

    /** `scheme://host[:port]`, without a trailing slash and without the scheme's default port. */
    fun origin(url: HttpUrl): String {
        val host = if (':' in url.host) "[${url.host}]" else url.host
        val port = if (url.port == HttpUrl.defaultPort(url.scheme)) "" else ":${url.port}"
        return "${url.scheme}://$host$port"
    }
}

/** What the check found, by the names of the interface (platform/platform.ts). */
data class Checked(
    val outcome: String,
    /** The origin the outcome is about, after a redirect the final one. */
    val url: String?,
    val encrypted: Boolean,
    val version: String?,
)

/**
 * Asks `/api/v1/health` with the app's origin and says what is there (spec: client-apps,
 * Choosing and changing the server). HTTPS is preferred; a certificate error ends the attempt
 * and never leads to HTTP. The desktop app's `server_check` follows the same table of cases
 * (client/shared/server-check-cases.json).
 */
class ServerCheck(
    client: OkHttpClient,
    private val appOrigin: String = APP_ORIGIN,
    /** Whether the system would not let the app reach an address (the local network). */
    private val forbidden: (HttpUrl) -> Boolean = { false },
) {
    private val client = client.newBuilder()
        .followRedirects(false)
        .followSslRedirects(false)
        .retryOnConnectionFailure(false)
        .build()

    /** What one request to one origin found. */
    private sealed interface Probe {
        /** Anthology answered; `allowed`: the app may read its answers. */
        data class Anthology(val version: String, val allowed: Boolean) : Probe

        data class Redirect(val location: String) : Probe

        /** Something else answered. */
        data object Other : Probe

        /** The certificate was rejected, or there is none. */
        data object Certificate : Probe

        /** The port speaks TLS, but no connection came about, or an answer broke off. */
        data object Refused : Probe

        /** Refused, no answer, or the port speaks no TLS. */
        data object Silent : Probe

        /** A gateway error: a reverse proxy whose server is restarting. */
        data object Down : Probe
    }

    fun check(address: String): Checked {
        val candidates = ServerAddress.candidates(address)
            ?: return Checked("invalid_address", null, false, null)
        var result = checked("unreachable", candidates.first())
        for (url in candidates) {
            if (forbidden(url)) return checked("local_network", url)
            val probe = probe(url)
            result = settle(url, probe)
            // Only silence leads on to the next way.
            if (probe != Probe.Silent) break
        }
        return result
    }

    /** Turn a probe into the answer, following one redirect. */
    private fun settle(url: HttpUrl, first: Probe): Checked {
        if (first !is Probe.Redirect) return verdict(url, first)
        // Checked like an entered address: only the origin may differ.
        val target = url.resolve(HEALTH)!!.resolve(first.location)?.takeIf {
            it.username.isEmpty() && it.password.isEmpty() && it.encodedQuery == null &&
                it.encodedPath == HEALTH
        } ?: return checked("not_anthology", url)
        if (url.isHttps && !target.isHttps) return checked("insecure_redirect", url)
        if (forbidden(target)) return checked("local_network", target)
        return verdict(target, probe(target))
    }

    private fun verdict(url: HttpUrl, probe: Probe): Checked = when (probe) {
        is Probe.Anthology -> checked(if (probe.allowed) "ok" else "too_old", url, probe.version)
        Probe.Other, is Probe.Redirect -> checked("not_anthology", url)
        Probe.Certificate -> checked("certificate", url)
        Probe.Refused, Probe.Silent, Probe.Down -> checked("unreachable", url)
    }

    private fun checked(outcome: String, url: HttpUrl, version: String? = null) =
        Checked(outcome, ServerAddress.origin(url), url.isHttps, version)

    private fun probe(url: HttpUrl): Probe {
        val request = Request.Builder().url(url.resolve(HEALTH)!!).header("Origin", appOrigin).build()
        return try {
            client.newCall(request).execute().use(::read)
        } catch (error: IOException) {
            failed(error)
        }
    }

    private fun read(response: Response): Probe {
        val code = response.code
        if (code in 502..504) return Probe.Down
        if (code in REDIRECTS) return response.header("Location")?.let(Probe::Redirect) ?: Probe.Other
        if (code != 200) return Probe.Other
        val allow = response.header("Access-Control-Allow-Origin")
        val body = try {
            val source = response.body!!.source()
            if (source.request(LARGEST_ANSWER + 1)) return Probe.Other
            source.buffer.readUtf8()
        } catch (_: IOException) {
            return Probe.Refused
        }
        val health = try {
            JSONObject(body)
        } catch (_: JSONException) {
            return Probe.Other
        }
        val version = health.opt("version") as? String
        if (health.opt("status") != "ok" || version == null) return Probe.Other
        return Probe.Anthology(version, allow == appOrigin || allow == "*")
    }

    /**
     * Why no answer came, from the exceptions of the platform: Android's TLS (BoringSSL) and the
     * JDK's, which the unit tests run on, name the same things differently.
     */
    private fun failed(error: IOException): Probe {
        val causes = generateSequence<Throwable>(error) { it.cause }.take(8).toList()
        if (causes.any {
                it is CertificateException || it is CertPathValidatorException ||
                    it is SSLPeerUnverifiedException
            }
        ) {
            return Probe.Certificate
        }
        // Bytes came that are not HTTP.
        if (causes.any { it is ProtocolException }) return Probe.Other
        if (causes.none { it is SSLException }) return Probe.Silent
        val said = causes.joinToString(" ") { it.message.orEmpty() }.lowercase()
        return when {
            // Not TLS at all: a server without encryption answers like this.
            NOT_TLS.any { it in said } -> Probe.Silent

            // What servers send that have no certificate to present.
            NO_CERTIFICATE.any { it in said } -> Probe.Certificate

            // The other side just went away.
            GONE.any { it in said } -> Probe.Silent

            else -> Probe.Refused
        }
    }

    companion object {
        /** The origin of the interface in the app (capacitor.config.json). */
        const val APP_ORIGIN = "http://anthology.localhost"

        fun client(): OkHttpClient = OkHttpClient.Builder()
            .connectTimeout(5, TimeUnit.SECONDS)
            .callTimeout(10, TimeUnit.SECONDS)
            .build()

        private const val HEALTH = "/api/v1/health"

        /** More than any answer of `/health`. */
        private const val LARGEST_ANSWER = 16L * 1024

        private val REDIRECTS = setOf(301, 302, 303, 307, 308)
        private val NOT_TLS = listOf(
            "unrecognized ssl message",
            "unable to parse tls packet header",
            "wrong_version_number",
            "wrong version number",
            "packet_length_too_long",
            "unknown_protocol",
            "http_request",
        )
        private val NO_CERTIFICATE = listOf(
            "handshake_failure",
            "handshake failure",
            "access_denied",
            "internal_error",
            "unrecognized_name",
        )
        private val GONE = listOf(
            "terminated the handshake",
            "connection closed",
            "connection reset",
            "broken pipe",
            "unexpected end of stream",
            "read timed out",
        )
    }
}
