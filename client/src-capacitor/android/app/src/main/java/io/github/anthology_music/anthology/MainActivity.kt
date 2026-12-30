package io.github.anthology_music.anthology

import android.os.Bundle
import android.webkit.RenderProcessGoneDetail
import android.webkit.WebView
import com.getcapacitor.BridgeActivity
import com.getcapacitor.WebViewListener
import io.github.anthology_music.anthology.player.Playback
import io.github.anthology_music.anthology.player.PlayerPlugin

class MainActivity : BridgeActivity() {
    private var watched: Playback? = null
    private val priority: (Boolean) -> Unit = { wanted -> keepRenderer(wanted) }

    override fun onCreate(savedInstanceState: Bundle?) {
        registerPlugin(ServerPlugin::class.java)
        registerPlugin(SignInPlugin::class.java)
        registerPlugin(PlayerPlugin::class.java)
        // The system may end the web view's process to free memory. The player keeps playing
        // and the interface is loaded anew; without this the whole app would be killed.
        bridgeBuilder.addWebViewListener(
            object : WebViewListener() {
                override fun onRenderProcessGone(webView: WebView, detail: RenderProcessGoneDetail): Boolean {
                    recreate()
                    return true
                }
            },
        )
        super.onCreate(savedInstanceState)
        if (BuildConfig.PROOF) WebView.setWebContentsDebuggingEnabled(true)
        watched = Playback.get(this).also {
            it.addWantedListener(priority)
        }
    }

    override fun onDestroy() {
        watched?.removeWantedListener(priority)
        super.onDestroy()
    }

    /** While the user wants sound, the renderer keeps the priority of the app. */
    private fun keepRenderer(wanted: Boolean) {
        bridge?.webView?.setRendererPriorityPolicy(WebView.RENDERER_PRIORITY_IMPORTANT, !wanted)
    }
}
