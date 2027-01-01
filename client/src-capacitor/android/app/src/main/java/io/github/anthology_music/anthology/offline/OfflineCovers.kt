package io.github.anthology_music.anthology.offline

import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import com.getcapacitor.Bridge
import com.getcapacitor.BridgeWebViewClient
import java.io.ByteArrayInputStream
import java.io.FileInputStream
import java.io.IOException

/** The address of the stored files for the interface, below the app's own origin. */
const val OFFLINE_PATH = "/_offline/"

/**
 * The file name a request of the interface asks for below [OFFLINE_PATH]: only a `GET` of a file
 * key or an image ID, with nothing after it.
 */
fun offlineName(method: String, url: String, app: String): String? {
    val prefix = app + OFFLINE_PATH
    if (method != "GET" || !url.startsWith(prefix)) return null
    return url.substring(prefix.length).takeIf(Names::isFileName)
}

/**
 * Answers `/_offline/<name>` with a file of the offline store (design of change android-offline,
 * decision 2). Capacitor's own way to files takes any path and is not used.
 */
class OfflineWebClient(private val bridge: Bridge) : BridgeWebViewClient(bridge) {
    override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? {
        val url = request.url.toString()
        if (!url.startsWith(bridge.localUrl + OFFLINE_PATH)) return super.shouldInterceptRequest(view, request)
        val name = offlineName(request.method, url, bridge.localUrl)
        val file = name?.let { AndroidDownloads.get(view.context).folder()?.file(it) }
        val content = try {
            file?.let(::FileInputStream)
        } catch (_: IOException) {
            null
        }
        // The store holds audio too, which the web view never plays here.
        return if (content == null) {
            val nothing = ByteArrayInputStream(ByteArray(0))
            WebResourceResponse("text/plain", "utf-8", NOT_FOUND, "Not Found", emptyMap(), nothing)
        } else {
            WebResourceResponse("image/webp", null, content)
        }
    }

    private companion object {
        const val NOT_FOUND = 404
    }
}
