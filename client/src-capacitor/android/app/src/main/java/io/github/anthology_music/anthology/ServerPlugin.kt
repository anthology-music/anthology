package io.github.anthology_music.anthology

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.ConnectivityManager
import android.net.Uri
import android.os.Build
import android.provider.Settings
import android.webkit.WebStorage
import androidx.annotation.RequiresApi
import androidx.core.content.ContextCompat
import com.getcapacitor.JSObject
import com.getcapacitor.PermissionState
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.CapacitorPlugin
import com.getcapacitor.annotation.Permission
import com.getcapacitor.annotation.PermissionCallback
import io.github.anthology_music.anthology.offline.AndroidDownloads
import io.github.anthology_music.anthology.offline.OfflineFolders
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import org.json.JSONObject
import java.net.InetAddress
import java.util.concurrent.Executors

/** The server the app belongs to: which one, whether it answers, and the way to it. */
@CapacitorPlugin(
    name = "Server",
    permissions = [Permission(alias = "localNetwork", strings = [Manifest.permission.ACCESS_LOCAL_NETWORK])],
)
class ServerPlugin : Plugin() {
    private val background = Executors.newCachedThreadPool()

    @PluginMethod
    fun get(call: PluginCall) {
        val answer = JSObject()
        ServerStore(context).get()?.let { answer.put("server", it) }
        call.resolve(answer)
    }

    @PluginMethod
    fun set(call: PluginCall) {
        val server = call.getObject("server")
        val store = ServerStore(context)
        if (store.url() != server?.optString("url")?.ifEmpty { null }) {
            // Offline content belongs to the server: its job ends and its files go.
            AndroidDownloads.get(context).cancel()
            OfflineFolders.of(context).clear()
        }
        store.set(server)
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

    @PluginMethod
    fun check(call: PluginCall) {
        val address = call.getString("address").orEmpty()
        background.execute {
            val checked = ServerCheck(ServerCheck.client(), forbidden = ::forbidden).check(address)
            call.resolve(
                JSObject()
                    .put("outcome", checked.outcome)
                    .put("url", checked.url ?: JSONObject.NULL)
                    .put("encrypted", checked.encrypted)
                    .put("version", checked.version ?: JSONObject.NULL),
            )
        }
    }

    @PluginMethod
    fun localNetworkMissing(call: PluginCall) {
        val url = ServerStore(context).url()?.toHttpUrlOrNull()
        background.execute {
            call.resolve(JSObject().put("missing", url != null && forbidden(url)))
        }
    }

    @PluginMethod
    fun localNetworkAllowed(call: PluginCall) {
        call.resolve(JSObject().put("allowed", allowed()))
    }

    @PluginMethod
    fun allowLocalNetwork(call: PluginCall) {
        if (allowed()) return call.resolve(JSObject().put("allowed", true))
        requestPermissionForAlias("localNetwork", call, "answered")
    }

    @PermissionCallback
    private fun answered(call: PluginCall) {
        call.resolve(JSObject().put("allowed", getPermissionState("localNetwork") == PermissionState.GRANTED))
    }

    @PluginMethod
    fun openSettings(call: PluginCall) {
        val app = Uri.fromParts("package", context.packageName, null)
        activity.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, app))
        call.resolve()
    }

    /** Older systems have no such permission. */
    private fun allowed(): Boolean = Build.VERSION.SDK_INT < NEEDED_FROM ||
        ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_LOCAL_NETWORK) ==
        PackageManager.PERMISSION_GRANTED

    /** The system would not let the app reach this address. */
    private fun forbidden(url: HttpUrl): Boolean {
        if (Build.VERSION.SDK_INT < NEEDED_FROM || allowed()) return false
        // A name of the local network cannot even be resolved without the permission.
        val addresses = runCatching { InetAddress.getAllByName(url.host).toList() }.getOrDefault(emptyList())
        return LocalNetwork.isLocal(url.host, addresses, direct())
    }

    @RequiresApi(NEEDED_FROM)
    private fun direct(): List<Prefix> {
        val connectivity = context.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
        val properties = connectivity.getLinkProperties(connectivity.activeNetwork) ?: return emptyList()
        return properties.routes
            .filter { !it.hasGateway() && !it.isDefaultRoute }
            .map { Prefix(it.destination.address, it.destination.prefixLength) }
    }

    private companion object {
        /** Android 17 introduced the permission. */
        const val NEEDED_FROM = 37
    }
}
