package io.github.anthology_music.anthology

import android.content.Intent
import com.getcapacitor.JSObject
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.CapacitorPlugin

/** Hands the interface the link that opened the app (platform/androidLink.ts). */
@CapacitorPlugin(name = "Link")
class LinkPlugin : Plugin() {
    override fun load() {
        ConnectLinks.listener = { notifyListeners("link", JSObject()) }
    }

    override fun handleOnNewIntent(intent: Intent) {
        super.handleOnNewIntent(intent)
        receive(intent)
    }

    @PluginMethod
    fun take(call: PluginCall) {
        val answer = JSObject()
        ConnectLinks.take()?.let {
            answer.put("link", JSObject().put("server", it.server).put("code", it.code))
        }
        call.resolve(answer)
    }

    companion object {
        /** A link that the system delivers again from the recent apps is dropped. */
        fun receive(intent: Intent?) {
            if (intent == null || intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY != 0) return
            if (intent.action == Intent.ACTION_VIEW) ConnectLinks.receive(intent.dataString)
        }
    }
}
