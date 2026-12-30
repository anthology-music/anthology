package io.github.anthology_music.anthology.player

import android.content.ComponentName
import androidx.media3.session.MediaController
import androidx.media3.session.SessionToken
import com.getcapacitor.JSArray
import com.getcapacitor.JSObject
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.CapacitorPlugin
import com.google.common.util.concurrent.ListenableFuture
import io.github.anthology_music.anthology.ServerStore
import org.json.JSONObject

/** The player as the interface sees it (client/src/platform). */
@CapacitorPlugin(name = "Player")
class PlayerPlugin : Plugin() {
    private var controller: ListenableFuture<MediaController>? = null
    private var visible = false
    private val changed: () -> Unit = {
        // Nobody looks, and the web view may sleep or be gone.
        if (visible) notifyListeners("change", snapshotJson())
    }

    override fun load() {
        activity.runOnUiThread { playback().addListener(changed) }
    }

    override fun handleOnStart() {
        visible = true
        activity.runOnUiThread { changed() }
    }

    override fun handleOnStop() {
        visible = false
    }

    override fun handleOnDestroy() {
        playback().removeListener(changed)
        controller?.let(MediaController::releaseFuture)
        controller = null
    }

    private fun playback() = Playback.get(context)

    /** Carry out on the main thread and resolve. */
    private fun run(call: PluginCall, action: Playback.() -> Unit) {
        activity.runOnUiThread {
            runCatching { playback().action() }.fold(
                { call.resolve() },
                { call.reject(it.message ?: "failed") },
            )
        }
    }

    /** Starts the service, which shows the player to the system. */
    private fun connect() {
        if (controller != null) return
        val token = SessionToken(context, ComponentName(context, PlaybackService::class.java))
        controller = MediaController.Builder(context, token).buildAsync()
    }

    @PluginMethod
    fun formats(call: PluginCall) {
        val formats = JSArray()
        playableFormats(deviceDecoders()).forEach(formats::put)
        call.resolve(JSObject().put("formats", formats))
    }

    @PluginMethod
    fun start(call: PluginCall) = run(call) {
        val server = required(call, "server")
        require(isOfServer(server, ServerStore(context).url())) { "not the stored server" }
        core.start(Owner(server, required(call, "account")), required(call, "ticket"))
    }

    @PluginMethod
    fun hold(call: PluginCall) {
        activity.runOnUiThread {
            playback().core.hold { held ->
                if (held) call.resolve() else call.reject("no answer")
            }
        }
    }

    @PluginMethod
    fun release(call: PluginCall) = run(call) { core.release() }

    @PluginMethod
    fun sync(call: PluginCall) = run(call) {
        connect()
        core.sync(call.data.getBoolean("play"))
    }

    @PluginMethod
    fun play(call: PluginCall) = run(call) {
        connect()
        core.play()
    }

    @PluginMethod
    fun pause(call: PluginCall) = run(call) { core.pause() }

    @PluginMethod
    fun seek(call: PluginCall) = run(call) {
        connect()
        core.seek(call.data.getLong("positionMs"))
    }

    @PluginMethod
    fun next(call: PluginCall) = run(call) {
        connect()
        core.next()
    }

    @PluginMethod
    fun previous(call: PluginCall) = run(call) {
        connect()
        core.previous()
    }

    @PluginMethod
    fun clear(call: PluginCall) {
        activity.runOnUiThread { playback().core.clear { call.resolve() } }
    }

    @PluginMethod
    fun snapshot(call: PluginCall) {
        activity.runOnUiThread { call.resolve(snapshotJson()) }
    }

    private fun required(call: PluginCall, name: String): String =
        call.data.optString(name).ifEmpty { throw IllegalArgumentException("missing $name") }

    private fun snapshotJson(): JSObject {
        val snapshot = playback().core.snapshot()
        val missing = JSArray()
        snapshot.missing.forEach(missing::put)
        return JSObject()
            .put("server", snapshot.owner?.server ?: JSONObject.NULL)
            .put("account", snapshot.owner?.account ?: JSONObject.NULL)
            .put("entry", entryJson(snapshot) ?: JSONObject.NULL)
            .put("nextId", snapshot.nextId ?: JSONObject.NULL)
            .put("positionMs", snapshot.positionMs)
            .put("wanted", snapshot.wanted)
            .put("waiting", snapshot.waiting)
            .put("seekable", snapshot.seekable)
            .put("missing", missing)
            .put("ticket", snapshot.ticket)
    }

    private fun entryJson(snapshot: Snapshot): JSObject? {
        val id = snapshot.entryId ?: return null
        val track = snapshot.track ?: return null
        val image = track.image?.let {
            JSObject().put("url", it.url).put("expires_in", it.expiresInMs / 1000)
        }
        return JSObject()
            .put("id", id)
            .put("title", track.title)
            .put("artist", track.artist)
            .put("album", track.album)
            .put("durationMs", track.durationMs)
            .put("image", image ?: JSONObject.NULL)
    }
}
