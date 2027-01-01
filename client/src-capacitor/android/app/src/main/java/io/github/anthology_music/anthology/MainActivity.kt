package io.github.anthology_music.anthology

import android.os.Bundle
import android.webkit.RenderProcessGoneDetail
import android.webkit.WebView
import androidx.lifecycle.Lifecycle
import com.getcapacitor.BridgeActivity
import com.getcapacitor.WebViewListener
import io.github.anthology_music.anthology.offline.OfflinePlugin
import io.github.anthology_music.anthology.offline.OfflineWebClient
import io.github.anthology_music.anthology.player.PlayerPlugin

class MainActivity : BridgeActivity() {
    /** The interface's renderer ended while nobody looked: it is loaded anew when shown. */
    private var gone = false

    override fun onCreate(savedInstanceState: Bundle?) {
        registerPlugin(ServerPlugin::class.java)
        registerPlugin(SignInPlugin::class.java)
        registerPlugin(PlayerPlugin::class.java)
        registerPlugin(LinkPlugin::class.java)
        registerPlugin(SavePlugin::class.java)
        registerPlugin(BackPlugin::class.java)
        registerPlugin(NavigationPlugin::class.java)
        registerPlugin(UpdatePlugin::class.java)
        registerPlugin(OfflinePlugin::class.java)
        // Not after a recreation, which carries the same intent again.
        if (savedInstanceState == null) LinkPlugin.receive(intent)
        // The system may end the web view's process to free memory. The player keeps playing;
        // without this the whole app would be killed.
        bridgeBuilder.addWebViewListener(
            object : WebViewListener() {
                override fun onRenderProcessGone(webView: WebView, detail: RenderProcessGoneDetail): Boolean {
                    if (lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED)) recreate() else gone = true
                    return true
                }
            },
        )
        super.onCreate(savedInstanceState)
        bridge.webViewClient = OfflineWebClient(bridge)
        if (BuildConfig.PROOF) WebView.setWebContentsDebuggingEnabled(true)
    }

    override fun onStart() {
        super.onStart()
        if (gone) {
            gone = false
            recreate()
        }
    }
}
