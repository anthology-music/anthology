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

/** The player as the interface sees it (client/src/platform/androidAudio.ts). */
@CapacitorPlugin(name = "Player")
class PlayerPlugin : Plugin() {
    private var controller: ListenableFuture<MediaController>? = null
    private val events: (String, Map<String, Any?>) -> Unit = { type, data ->
        val event = JSObject().put("type", type)
        data.forEach { (key, value) -> if (value != null) event.put(key, value) }
        notifyListeners("player", event)
    }

    override fun load() {
        activity.runOnUiThread { playback().core.listener = events }
    }

    override fun handleOnDestroy() {
        val core = playback().core
        if (core.listener === events) core.listener = null
        controller?.let(MediaController::releaseFuture)
        controller = null
    }

    private fun playback() = Playback.get(context)

    private fun run(call: PluginCall, action: Playback.() -> JSObject?) {
        activity.runOnUiThread {
            val answer = runCatching { playback().action() }
            answer.fold(
                { if (it == null) call.resolve() else call.resolve(it) },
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
    fun owner(call: PluginCall) = run(call) {
        core.owner = Owner(required(call.data, "server"), required(call.data, "account"))
        null
    }

    @PluginMethod
    fun load(call: PluginCall) = run(call) {
        connect()
        core.load(
            item(call.data.getJSONObject("item")),
            call.data.getLong("generation"),
            call.data.getLong("positionMs"),
            call.data.getBoolean("play"),
        )
        null
    }

    @PluginMethod
    fun prepareNext(call: PluginCall) = run(call) {
        core.prepareNext(
            call.data.getLong("currentGeneration"),
            call.data.optJSONObject("item")?.let(::item),
            call.data.optLong("generation"),
        )
        null
    }

    @PluginMethod
    fun goOn(call: PluginCall) = run(call) {
        core.goOn(required(call.data, "to"))
        null
    }

    @PluginMethod
    fun play(call: PluginCall) = run(call) {
        connect()
        core.play()
        null
    }

    @PluginMethod
    fun pause(call: PluginCall) = run(call) {
        core.pause()
        null
    }

    @PluginMethod
    fun seek(call: PluginCall) = run(call) {
        core.seekTo(call.data.getLong("positionMs"))
        null
    }

    @PluginMethod
    fun setVolume(call: PluginCall) = run(call) {
        engine.setVolume(call.data.getDouble("volume").toFloat())
        null
    }

    @PluginMethod
    fun stop(call: PluginCall) = run(call) {
        core.stop()
        null
    }

    @PluginMethod
    fun clear(call: PluginCall) = run(call) {
        core.clear()
        null
    }

    @PluginMethod
    fun acknowledge(call: PluginCall) = run(call) {
        core.acknowledge(
            Advance(required(call.data, "from"), required(call.data, "to"), call.data.getLong("endPositionMs")),
        )
        null
    }

    @PluginMethod
    fun commandTaken(call: PluginCall) = run(call) {
        core.commandTaken(call.data.getLong("id"))
        null
    }

    @PluginMethod
    fun snapshot(call: PluginCall) = run(call) {
        val held = core.snapshot() ?: return@run JSObject()
        val advances = JSArray()
        held.advances.forEach {
            advances.put(
                JSObject().put("from", it.from).put("to", it.to).put("endPositionMs", it.endPositionMs),
            )
        }
        val snapshot = JSObject()
            .put("server", held.owner.server)
            .put("account", held.owner.account)
            .put("item", json(held.item))
            .put("generation", held.generation)
            .put("positionMs", held.positionMs)
            .put("wanted", held.wanted)
            .put("seekable", core.seekable)
            .put("paused", !engine.player.playWhenReady)
            .put("advances", advances)
        JSObject().put("snapshot", snapshot)
    }

    private fun required(data: JSONObject, name: String): String =
        data.optString(name).ifEmpty { throw IllegalArgumentException("missing $name") }

    /** An item of the interface; its addresses must lie on the stored server. */
    private fun item(data: JSONObject): Item {
        val server = ServerStore(context).url()
        val url = required(data, "url")
        require(isOfServer(url, server)) { "not an address of the server" }
        val track = data.getJSONObject("track")
        val cover = track.optString("coverUrl").takeIf { !track.isNull("coverUrl") && isOfServer(it, server) }
        return Item(
            required(data, "entry"),
            url,
            Track(
                track.optString("title"),
                track.optString("artist"),
                track.optString("album"),
                track.optLong("durationMs"),
                cover,
            ),
        )
    }

    private fun json(item: Item): JSObject = JSObject()
        .put("entry", item.entry)
        .put("url", item.url)
        .put(
            "track",
            JSObject()
                .put("title", item.track.title)
                .put("artist", item.track.artist)
                .put("album", item.track.album)
                .put("durationMs", item.track.durationMs)
                .put("coverUrl", item.track.coverUrl ?: JSONObject.NULL),
        )
}
