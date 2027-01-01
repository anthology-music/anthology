package io.github.anthology_music.anthology.offline

import android.Manifest
import android.app.NotificationManager
import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.os.Build
import android.os.Handler
import android.os.Looper
import androidx.core.content.edit
import com.getcapacitor.JSArray
import com.getcapacitor.JSObject
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.CapacitorPlugin
import com.getcapacitor.annotation.Permission
import com.getcapacitor.annotation.PermissionCallback
import org.json.JSONException
import org.json.JSONObject

/** The offline store and the downloads as the interface sees them (platform/androidOffline.ts). */
@CapacitorPlugin(
    name = "Offline",
    permissions = [Permission(alias = "notifications", strings = [Manifest.permission.POST_NOTIFICATIONS])],
)
class OfflinePlugin : Plugin() {
    private val main = Handler(Looper.getMainLooper())
    private var visible = false
    private var pending = false
    private val changed: () -> Unit = { main.post(::tellSoon) }
    private val tell = Runnable {
        pending = false
        // Nobody looks, and the web view may sleep or be gone.
        if (visible) notifyListeners("order", stateJson())
    }
    private val network = object : ConnectivityManager.NetworkCallback() {
        override fun onCapabilitiesChanged(network: Network, networkCapabilities: NetworkCapabilities) = changed()

        override fun onLost(network: Network) = changed()
    }

    private val downloads get() = AndroidDownloads.get(context)
    private val connectivity get() = context.getSystemService(ConnectivityManager::class.java)

    override fun load() {
        downloads.addListener(changed)
        connectivity.registerDefaultNetworkCallback(network)
    }

    override fun handleOnStart() {
        visible = true
        // Also what was ordered while nobody looked, or left unfinished when the app ended.
        downloads.visible(true)
        tellSoon()
    }

    override fun handleOnStop() {
        visible = false
        downloads.visible(false)
    }

    override fun handleOnDestroy() {
        downloads.removeListener(changed)
        connectivity.unregisterNetworkCallback(network)
    }

    private fun tellSoon() {
        if (pending) return
        pending = true
        main.postDelayed(tell, TELL_MS)
    }

    private fun stateJson(): JSObject {
        val state = downloads.state() ?: return JSObject()
        val failed = JSArray()
        state.failed.forEach { (key, reason) -> failed.put(JSObject().put("key", key).put("reason", reason)) }
        val waiting = state.unfinished && state.unmeteredOnly && connectivity.isActiveNetworkMetered
        return JSObject().put(
            "state",
            JSObject()
                .put("id", state.id)
                .put("account", state.account)
                .put("total", state.total)
                .put("done", state.done)
                .put("received", state.received)
                .put("expected", state.expected)
                .put("active", state.active)
                .put("waiting", waiting)
                .put("failed", failed)
                .put("stopped", state.stopped)
                .put("ended", state.ended?.code ?: JSONObject.NULL),
        )
    }

    private fun folder(): OfflineFolder = downloads.folder() ?: throw StoreFailure(StoreFailure.UNAVAILABLE)

    private fun account(call: PluginCall) = folder().account(call.getString("account").orEmpty())

    /** Carry out and resolve; a failure rejects with its code, as the desktop app's do. */
    private fun run(call: PluginCall, action: () -> JSObject?) {
        val answer = try {
            action()
        } catch (failure: StoreFailure) {
            return call.reject(failure.code, failure.code)
        } catch (_: JSONException) {
            return call.reject(StoreFailure.REFUSED_PATH, StoreFailure.REFUSED_PATH)
        }
        if (answer == null) call.resolve() else call.resolve(answer)
    }

    @PluginMethod
    fun address(call: PluginCall) = run(call) { JSObject().put("address", bridge.localUrl + OFFLINE_PATH) }

    @PluginMethod
    fun list(call: PluginCall) = run(call) {
        val (complete, partial) = folder().files()
        fun rows(files: Map<String, Long>) = JSArray().also { rows ->
            files.forEach { (name, size) -> rows.put(JSObject().put("name", name).put("size", size)) }
        }
        JSObject().put("complete", rows(complete)).put("partial", rows(partial))
    }

    @PluginMethod
    fun remove(call: PluginCall) = run(call) {
        val playing = call.getArray("playing")
        folder().removeUnused((0 until playing.length()).map(playing::getString).toSet())
        null
    }

    @PluginMethod
    fun freeSpace(call: PluginCall) = run(call) { JSObject().put("bytes", folder().freeSpace()) }

    @PluginMethod
    fun clear(call: PluginCall) = run(call) {
        downloads.cancel()
        OfflineFolders.of(context).clear()
        null
    }

    @PluginMethod
    fun accountList(call: PluginCall) = run(call) {
        JSObject().apply { account(call).list()?.let { put("list", it.write()) } }
    }

    @PluginMethod
    fun setAccountList(call: PluginCall) = run(call) {
        account(call).setList(OfflineList.read(call.getString("list").orEmpty()))
        null
    }

    @PluginMethod
    fun removeOtherLists(call: PluginCall) = run(call) {
        folder().removeOtherLists(call.getString("account").orEmpty())
        null
    }

    @PluginMethod
    fun outbox(call: PluginCall) = run(call) {
        JSObject().apply { account(call).outbox()?.let { put("outbox", it) } }
    }

    @PluginMethod
    fun setOutbox(call: PluginCall) = run(call) {
        account(call).setOutbox(call.getString("outbox"))
        null
    }

    @PluginMethod
    fun setPreferStored(call: PluginCall) = run(call) {
        account(call).setPreferStored(call.data.getBoolean("prefer"))
        null
    }

    /** Ask for the permission of the download's notification, once in the life of the app. */
    @PluginMethod
    fun askNotifications(call: PluginCall) {
        val asked = context.getSharedPreferences(ASKED, Context.MODE_PRIVATE)
        // Older systems ask nothing.
        val nothing = Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU
        if (nothing || notificationsAllowed() || asked.getBoolean(ASKED, false)) return answer(call)
        asked.edit { putBoolean(ASKED, true) }
        requestPermissionForAlias("notifications", call, "answered")
    }

    @PermissionCallback
    private fun answered(call: PluginCall) = answer(call)

    private fun answer(call: PluginCall) = call.resolve(JSObject().put("granted", notificationsAllowed()))

    private fun notificationsAllowed() =
        context.getSystemService(NotificationManager::class.java).areNotificationsEnabled()

    @PluginMethod
    fun order(call: PluginCall) = run(call) {
        val json = call.getObject("order") ?: throw JSONException("no order")
        downloads.order(Order.read(json), call.getBoolean("resume", false) == true)
        null
    }

    @PluginMethod
    fun orderState(call: PluginCall) = run(call, ::stateJson)

    private companion object {
        const val TELL_MS = 500L
        const val ASKED = "notifications-asked"
    }
}
