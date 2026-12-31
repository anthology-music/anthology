package io.github.anthology_music.anthology

import android.content.Context
import androidx.core.content.edit
import org.json.JSONObject

/**
 * The server the app belongs to, as the interface stores it. The device ID in it is stored
 * encrypted like the sign-in (design of change android-app, decision 6); where the Keystore
 * refuses, it lasts as long as the app's process.
 */
class ServerStore(context: Context) {
    private val preferences = context.getSharedPreferences("server", Context.MODE_PRIVATE)
    private val sealer: Sealer = KeystoreSealer()

    fun get(): JSONObject? {
        val record = preferences.getString(KEY, null)?.let(::JSONObject) ?: return null
        val sealed = record.remove(SEALED) as? String
        val device = sealed?.let { runCatching { sealer.open(it) }.getOrNull() }
        return record.put(DEVICE, device ?: unsealed ?: JSONObject.NULL)
    }

    fun set(server: JSONObject?) {
        val record = server?.let { JSONObject(it.toString()) }
        unsealed = null
        val device = record?.remove(DEVICE) as? String
        if (device != null) {
            runCatching { record.put(SEALED, sealer.seal(device)) }.onFailure { unsealed = device }
        }
        preferences.edit { putString(KEY, record?.toString()) }
    }

    /** The server's address; null while none is chosen. */
    fun url(): String? = preferences.getString(KEY, null)?.let(::JSONObject)?.optString("url")?.ifEmpty { null }

    private companion object {
        const val KEY = "record"
        const val DEVICE = "deviceId"
        const val SEALED = "sealedDeviceId"

        @Volatile
        var unsealed: String? = null
    }
}
