package io.github.anthology_music.anthology

import androidx.activity.OnBackPressedCallback
import com.getcapacitor.JSObject
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.CapacitorPlugin

/**
 * Back is the interface's to answer while it listens (platform/androidBack.ts): it closes what
 * is open or goes back, and at the first page the app goes to the background.
 */
@CapacitorPlugin(name = "Back")
class BackPlugin : Plugin() {
    override fun load() {
        activity.onBackPressedDispatcher.addCallback(
            activity,
            object : OnBackPressedCallback(true) {
                override fun handleOnBackPressed() {
                    // A page that cannot answer, as the one for an old web view, is left.
                    if (hasListeners("back")) notifyListeners("back", JSObject()) else leaveApp()
                }
            },
        )
    }

    @PluginMethod
    fun leave(call: PluginCall) {
        activity.runOnUiThread {
            leaveApp()
            call.resolve()
        }
    }

    private fun leaveApp() {
        activity.moveTaskToBack(true)
    }
}
