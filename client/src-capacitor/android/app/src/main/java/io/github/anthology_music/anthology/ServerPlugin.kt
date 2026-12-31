package io.github.anthology_music.anthology

import android.os.Build
import android.webkit.WebStorage
import com.getcapacitor.JSObject
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.CapacitorPlugin

@CapacitorPlugin(name = "Server")
class ServerPlugin : Plugin() {
    @PluginMethod
    fun get(call: PluginCall) {
        val answer = JSObject()
        ServerStore(context).get()?.let { answer.put("server", it) }
        call.resolve(answer)
    }

    @PluginMethod
    fun set(call: PluginCall) {
        ServerStore(context).set(call.getObject("server"))
        call.resolve()
    }

    @PluginMethod
    fun deviceInfo(call: PluginCall) {
        call.resolve(
            JSObject()
                .put("name", Build.MODEL)
                .put("platform", "Android ${Build.VERSION.RELEASE}"),
        )
    }

    @PluginMethod
    fun clearWebData(call: PluginCall) {
        activity.runOnUiThread {
            WebStorage.getInstance().deleteAllData()
            bridge.webView.clearCache(true)
            call.resolve()
        }
    }
}
