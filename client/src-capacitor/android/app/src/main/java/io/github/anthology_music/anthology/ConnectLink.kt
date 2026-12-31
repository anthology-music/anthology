package io.github.anthology_music.anthology

import java.net.URLDecoder

/** A link `anthology://connect`: the server's origin and the single-use code. */
class ConnectLink(val server: String, val code: String) {
    /** Not even a failed assertion or a debugging line shows a link. */
    override fun toString() = "ConnectLink { .. }"
}

/**
 * Links `anthology://connect?server=<origin>&code=<code>` (spec: client-apps, Connecting the
 * app from the browser). Any website can open such a link: it is read strictly, kept for the
 * interface and contacts nothing. A link is never logged. The desktop app's `link.rs` follows
 * the same table of cases (client/shared/connect-link-cases.json).
 */
object ConnectLinks {
    /** More than any link with an address and a code. */
    private const val LONGEST_LINK = 1024

    /** A code of 256 bits is 43 characters in Base64 and 64 in hexadecimal. */
    private const val LONGEST_CODE = 128
    private const val BEFORE_QUERY = "//connect"

    private var pending: ConnectLink? = null

    /** The plugin, to tell the interface; null until the web view has one. */
    @Volatile
    var listener: (() -> Unit)? = null

    /** Keep the link of an intent for the interface, if it is one of ours. */
    fun receive(text: String?) {
        val link = text?.let(::parse) ?: return
        synchronized(this) { pending = link }
        listener?.invoke()
    }

    /** The last link, once. It lives in memory only. */
    @Synchronized
    fun take(): ConnectLink? = pending.also { pending = null }

    /** The link, if `text` is exactly one of ours: one `server` and one `code`. */
    fun parse(text: String): ConnectLink? {
        if (text.length > LONGEST_LINK || !text.all { it in '!'..'~' }) return null
        val colon = text.indexOf(':')
        if (colon < 0 || !text.substring(0, colon).equals("anthology", ignoreCase = true)) return null
        val rest = text.substring(colon + 1)
        if ('#' in rest) return null
        val path = rest.substringBefore('?')
        // Some systems add the slash on the way.
        if (path != BEFORE_QUERY && path != "$BEFORE_QUERY/") return null
        val values = mutableMapOf<String, String>()
        for (pair in rest.substringAfter('?', "").split('&').filter { it.isNotEmpty() }) {
            val name = decode(pair.substringBefore('=')) ?: return null
            val value = decode(pair.substringAfter('=', "")) ?: return null
            if (name != "server" && name != "code") return null
            if (values.put(name, value) != null) return null
        }
        val server = values["server"] ?: return null
        val code = values["code"] ?: return null
        val plainCode = code.isNotEmpty() && code.length <= LONGEST_CODE &&
            code.all { it in 'a'..'z' || it in 'A'..'Z' || it in '0'..'9' || it == '-' || it == '_' }
        // An address without a scheme would leave open whether it is encrypted.
        if (!plainCode || "://" !in server || server.trim() != server) return null
        val origin = ServerAddress.candidates(server)?.firstOrNull() ?: return null
        return ConnectLink(ServerAddress.origin(origin), code)
    }

    private fun decode(part: String): String? = try {
        URLDecoder.decode(part, "UTF-8")
    } catch (_: IllegalArgumentException) {
        null
    }
}
