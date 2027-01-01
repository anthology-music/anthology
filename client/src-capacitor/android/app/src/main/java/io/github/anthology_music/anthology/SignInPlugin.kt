package io.github.anthology_music.anthology

import android.content.Context
import android.os.PowerManager
import android.util.Log
import androidx.core.content.edit
import com.getcapacitor.JSObject
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.CapacitorPlugin
import io.github.anthology_music.anthology.offline.AndroidDownloads
import java.util.concurrent.Executors

/** The bridge to [SignInCore]. */
@CapacitorPlugin(name = "SignIn")
class SignInPlugin : Plugin() {
    private val core get() = core(context.applicationContext)

    @PluginMethod
    fun get(call: PluginCall) {
        core.get().thenAccept { stored ->
            val answer = JSObject().put("available", stored.available)
            stored.value?.let { answer.put("value", it) }
            call.resolve(answer)
        }
    }

    @PluginMethod
    fun set(call: PluginCall) {
        val value = call.getString("value") ?: return call.reject("value is missing")
        call.resolve(JSObject().put("kept", core.set(value)))
    }

    @PluginMethod
    fun delete(call: PluginCall) {
        core.delete()
        // Signed out: nothing more is downloaded for this account.
        AndroidDownloads.get(context).cancel()
        call.resolve()
    }

    @PluginMethod
    fun renew(call: PluginCall) {
        // The screen may be off: the answer must not be left waiting.
        val awake = (context.getSystemService(Context.POWER_SERVICE) as PowerManager)
            .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "anthology:sign-in")
        awake.acquire(WAKE_MS)
        core.renew().whenComplete { renewal, _ ->
            call.resolve(JSObject().put("status", renewal?.status ?: 0).put("body", renewal?.body.orEmpty()))
            if (awake.isHeld) awake.release()
        }
    }

    private companion object {
        const val WAKE_MS = 30_000L

        private var shared: SignInCore? = null

        /** One for the app's process: a new interface meets the renewal of the one before. */
        @Synchronized
        fun core(context: Context): SignInCore = shared ?: run {
            val preferences = context.getSharedPreferences("sign-in", Context.MODE_PRIVATE)
            val request = RenewalRequest()
            val store = object : SealedStore {
                override fun read(): String? = preferences.getString("token", null)

                // Written before the call returns: the answer says that it is stored.
                override fun write(sealed: String?) = preferences.edit(commit = true) { putString("token", sealed) }
            }
            // Neither the token nor anything of the request's body is part of these messages.
            val failed = { error: Throwable ->
                val causes = generateSequence(error) { it.cause }
                Log.w("Anthology", "renewal got no answer: " + causes.joinToString(" <- ") { it.toString() })
                Unit
            }
            SignInCore(KeystoreSealer(), store, Executors.newCachedThreadPool(), failed) { token ->
                val server = ServerStore(context).url() ?: return@SignInCore null
                request.send(server, token)
            }.also { shared = it }
        }
    }
}
