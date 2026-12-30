package io.github.anthology_music.anthology

import com.getcapacitor.JSObject
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.CapacitorPlugin

/**
 * The refresh token, in the memory of the app's process: it survives a new interface, not the
 * end of the app. The encrypted store follows with pull request 2.
 */
@CapacitorPlugin(name = "SignIn")
class SignInPlugin : Plugin() {
    @PluginMethod
    fun get(call: PluginCall) {
        val answer = JSObject()
        token?.let { answer.put("value", it) }
        call.resolve(answer)
    }

    @PluginMethod
    fun set(call: PluginCall) {
        token = call.getString("value")
        call.resolve()
    }

    @PluginMethod
    fun delete(call: PluginCall) {
        token = null
        call.resolve()
    }

    private companion object {
        @Volatile
        var token: String? = null
    }
}
