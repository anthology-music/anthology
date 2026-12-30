package io.github.anthology_music.anthology

import android.content.Context
import androidx.core.content.edit
import org.json.JSONObject

/** The server the app belongs to, as the interface stores it (no secret). */
class ServerStore(context: Context) {
    private val preferences = context.getSharedPreferences("server", Context.MODE_PRIVATE)

    fun get(): JSONObject? = preferences.getString(KEY, null)?.let(::JSONObject)

    fun set(server: JSONObject?) {
        preferences.edit { putString(KEY, server?.toString()) }
    }

    /** The server's address; null while none is chosen. */
    fun url(): String? = get()?.optString("url")?.ifEmpty { null }

    private companion object {
        const val KEY = "record"
    }
}
