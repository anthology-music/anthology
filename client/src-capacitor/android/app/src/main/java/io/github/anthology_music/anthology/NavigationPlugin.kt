package io.github.anthology_music.anthology

import android.net.Uri
import com.getcapacitor.Plugin
import com.getcapacitor.annotation.CapacitorPlugin

/** Drops every navigation that is not a web address; Capacitor sends those to the browser. */
@CapacitorPlugin(name = "Navigation")
class NavigationPlugin : Plugin() {
    // True: handled, so nothing happens. Null: Capacitor decides.
    override fun shouldOverrideLoad(url: Uri): Boolean? = if (mayLeave(url.scheme)) null else true
}
