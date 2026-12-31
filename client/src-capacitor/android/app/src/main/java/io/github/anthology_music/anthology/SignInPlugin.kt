package io.github.anthology_music.anthology

import android.content.Context
import android.os.PowerManager
import androidx.core.content.edit
import com.getcapacitor.JSObject
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.CapacitorPlugin
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import okio.BufferedSink
import org.json.JSONObject
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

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
        const val TIMEOUT_S = 20L
        val JSON = "application/json".toMediaType()

        private var shared: SignInCore? = null

        /**
         * A token works once: sent again, the server would take it for stolen. OkHttp may still
         * try another address, but sends this body no second time.
         */
        private fun once(json: String): RequestBody {
            val body = json.toRequestBody(JSON)
            return object : RequestBody() {
                override fun contentType() = body.contentType()

                override fun contentLength() = body.contentLength()

                override fun writeTo(sink: BufferedSink) = body.writeTo(sink)

                override fun isOneShot() = true
            }
        }

        /** One for the app's process: a new interface meets the renewal of the one before. */
        @Synchronized
        fun core(context: Context): SignInCore = shared ?: run {
            val preferences = context.getSharedPreferences("sign-in", Context.MODE_PRIVATE)
            val client = OkHttpClient.Builder()
                .followRedirects(false)
                .followSslRedirects(false)
                .callTimeout(TIMEOUT_S, TimeUnit.SECONDS)
                .build()
            val store = object : SealedStore {
                override fun read(): String? = preferences.getString("token", null)

                // Written before the call returns: the answer says that it is stored.
                override fun write(sealed: String?) = preferences.edit(commit = true) { putString("token", sealed) }
            }
            SignInCore(KeystoreSealer(), store, Executors.newCachedThreadPool()) { token ->
                val server = ServerStore(context).url() ?: return@SignInCore null
                val request = Request.Builder()
                    .url("$server/api/v1/auth/refresh")
                    .post(once(JSONObject().put("refresh_token", token).toString()))
                    .build()
                client.newCall(request).execute().use { Renewal(it.code, it.body!!.string()) }
            }.also { shared = it }
        }
    }
}
