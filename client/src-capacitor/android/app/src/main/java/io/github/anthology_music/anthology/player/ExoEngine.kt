package io.github.anthology_music.anthology.player

import android.content.Context
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import androidx.annotation.OptIn
import androidx.core.net.toUri
import androidx.media3.common.AudioAttributes
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.MediaMetadata
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.common.util.UnstableApi
import androidx.media3.datasource.DataSource
import androidx.media3.datasource.HttpDataSource
import androidx.media3.datasource.ResolvingDataSource
import androidx.media3.datasource.okhttp.OkHttpDataSource
import androidx.media3.exoplayer.DefaultLoadControl
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.analytics.AnalyticsListener
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory
import androidx.media3.exoplayer.source.LoadEventInfo
import androidx.media3.exoplayer.source.MediaLoadData
import androidx.media3.exoplayer.upstream.DefaultLoadErrorHandlingPolicy
import androidx.media3.exoplayer.upstream.LoadErrorHandlingPolicy
import androidx.media3.extractor.DefaultExtractorsFactory
import androidx.media3.extractor.mp4.FragmentedMp4Extractor
import io.github.anthology_music.anthology.offline.LoadedByPlayer
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.File
import java.io.IOException
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

/** ExoPlayer behind the core. Everything but loading happens on the main thread. */
@OptIn(UnstableApi::class)
class ExoEngine(
    private val context: Context,
    private val server: () -> String?,
    /** The file of the offline store with this address, or null. */
    private val stored: (String) -> File?,
) : Engine {
    lateinit var core: PlayerCore

    private val handler = Handler(Looper.getMainLooper())
    private val background = Executors.newSingleThreadScheduledExecutor()

    // No redirects: a signed address goes to the stored server and nowhere else.
    val client = OkHttpClient.Builder()
        .followRedirects(false)
        .followSslRedirects(false)
        .connectTimeout(TIMEOUT_S, TimeUnit.SECONDS)
        .readTimeout(TIMEOUT_S, TimeUnit.SECONDS)
        .build()
    private val streams = Streams(client)

    private var current: Item? = null
        set(value) {
            field = value
            loaded()
        }
    private var next: Item? = null
        set(value) {
            field = value
            loaded()
        }

    /** The address of the load that failed last, which not every error names. */
    private var failedLoad: String? = null

    /** The current file was not finished when it was opened; its loader cannot seek. */
    private var unfinished = false
    private var reloadToSeek = false

    private val silenceLock = (context.getSystemService(Context.POWER_SERVICE) as PowerManager)
        .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "anthology:waiting-for-sound")
        .apply { setReferenceCounted(false) }

    /** The audio focus is lent to a call or another app's sound and comes back by itself. */
    @Volatile
    private var interrupted = false

    /** Newer addresses of items, by the one each was added with. */
    private val renewed = ConcurrentHashMap<String, String>()

    val player: ExoPlayer = build()

    private val ticker = object : Runnable {
        override fun run() {
            val state = player.playbackState
            if (current != null && (state == Player.STATE_READY || state == Player.STATE_BUFFERING)) {
                if (player.playWhenReady) core.refresh()
                handler.postDelayed(this, TICK_MS)
            }
        }
    }

    private fun build(): ExoPlayer {
        val http = OkHttpDataSource.Factory(client)
        val waiting = DataSource.Factory {
            StreamSource(http.createDataSource(), streams) { url, open -> handler.post { opened(url, open) } }
        }
        // A renewed address is used from the next request on, without loading the item anew.
        val resolving = ResolvingDataSource.Factory(waiting) { spec ->
            renewed[spec.uri.toString()]?.let { spec.withUri(it.toUri()) } ?: spec
        }
        // A stored file is complete: it goes past all that waits for the server.
        val source = DataSource.Factory { StoredFileSource(resolving.createDataSource(), stored) }
        // The server's transcodes are fragmented MP4 whose index is the `mfra` box at their end.
        val extractors = DefaultExtractorsFactory()
            .setConstantBitrateSeekingEnabled(true)
            .setFragmentedMp4ExtractorFlags(FragmentedMp4Extractor.FLAG_READ_MFRA_FOR_SEEK_MAP)
        val retry = object : DefaultLoadErrorHandlingPolicy() {
            override fun getRetryDelayMsFor(loadErrorInfo: LoadErrorHandlingPolicy.LoadErrorInfo): Long =
                if (retries(classify(loadErrorInfo.exception), interrupted)) {
                    minOf(loadErrorInfo.errorCount * RETRY_STEP_MS, RETRY_MAX_MS)
                } else {
                    C.TIME_UNSET
                }

            override fun getMinimumLoadableRetryCount(dataType: Int): Int = Int.MAX_VALUE
        }
        val player = ExoPlayer.Builder(context)
            .setMediaSourceFactory(
                DefaultMediaSourceFactory(source, extractors).setLoadErrorHandlingPolicy(retry),
            )
            .setLoadControl(
                DefaultLoadControl.Builder()
                    .setBufferDurationsMs(BUFFER_MS, BUFFER_MS, START_MS, RESTART_MS)
                    .setTargetBufferBytes(BUFFER_BYTES)
                    .setPrioritizeTimeOverSizeThresholds(false)
                    .build(),
            )
            .setAudioAttributes(
                AudioAttributes.Builder()
                    .setUsage(C.USAGE_MEDIA)
                    .setContentType(C.AUDIO_CONTENT_TYPE_MUSIC)
                    .build(),
                true,
            )
            .setHandleAudioBecomingNoisy(true)
            .setWakeMode(C.WAKE_MODE_NETWORK)
            // Longer than the ten minutes of the core, and than a long call.
            .setStuckBufferingDetectionTimeoutMs(STUCK_BUFFERING_MS)
            .setStuckSuppressedDetectionTimeoutMs(STUCK_SUPPRESSED_MS)
            .build()
        player.addListener(listener())
        player.addAnalyticsListener(object : AnalyticsListener {
            override fun onLoadError(
                eventTime: AnalyticsListener.EventTime,
                loadEventInfo: LoadEventInfo,
                mediaLoadData: MediaLoadData,
                error: IOException,
                wasCanceled: Boolean,
            ) {
                if (!wasCanceled) failedLoad = loadEventInfo.dataSpec.uri.toString()
                if (classify(error) == Failure.NETWORK) core.onNetworkTrouble()
            }
        })
        return player
    }

    private fun listener() = object : Player.Listener {
        override fun onIsPlayingChanged(isPlaying: Boolean) {
            core.onSounding(isPlaying)
        }

        override fun onPlaybackStateChanged(playbackState: Int) {
            when (playbackState) {
                Player.STATE_READY -> core.refresh()
                Player.STATE_ENDED -> core.onEnded()
                else -> Unit
            }
            handler.removeCallbacks(ticker)
            handler.post(ticker)
        }

        override fun onPlayWhenReadyChanged(playWhenReady: Boolean, reason: Int) {
            when (reason) {
                Player.PLAY_WHEN_READY_CHANGE_REASON_AUDIO_BECOMING_NOISY,
                Player.PLAY_WHEN_READY_CHANGE_REASON_AUDIO_FOCUS_LOSS,
                -> core.onPausedBySystem()

                else -> Unit
            }
        }

        override fun onPlaybackSuppressionReasonChanged(playbackSuppressionReason: Int) {
            interrupted = playbackSuppressionReason == Player.PLAYBACK_SUPPRESSION_REASON_TRANSIENT_AUDIO_FOCUS_LOSS
            core.onInterrupted(interrupted)
        }

        override fun onPositionDiscontinuity(
            oldPosition: Player.PositionInfo,
            newPosition: Player.PositionInfo,
            reason: Int,
        ) {
            val prepared = next ?: return
            if (newPosition.mediaItemIndex == 0 || newPosition.mediaItem?.mediaId != prepared.entry) return
            current = prepared
            next = null
            unfinished = false
            reloadToSeek = false
            core.onAdvanced(oldPosition.positionMs)
            handler.post {
                if (player.currentMediaItemIndex >
                    0
                ) {
                    player.removeMediaItems(0, player.currentMediaItemIndex)
                }
            }
        }

        override fun onPlayerError(error: PlaybackException) {
            val cause = error.cause
            val failed = (cause as? HttpDataSource.HttpDataSourceException)?.dataSpec?.uri?.toString() ?: failedLoad
            failedLoad = null
            val prepared = next
            if (prepared != null && failed == prepared.url && failed != current?.url) {
                prepareNext(null)
                core.onNextFailed()
                player.prepare()
                return
            }
            core.onFailure(classify(cause))
        }
    }

    private fun loaded() = LoadedByPlayer.set(listOfNotNull(current?.url, next?.url))

    private fun classify(error: Throwable?): Failure = failureOf(
        (error as? HttpDataSource.InvalidResponseCodeException)?.responseCode,
        error is HttpDataSource.HttpDataSourceException,
    )

    /** An address was opened, or is waited for. */
    private fun opened(url: String, open: Boolean) {
        core.onNetworkBack()
        val item = current?.takeIf { it.url == url } ?: return
        if (open && !unfinished) {
            unfinished = true
            core.onSeekable(false)
            askAgain(item.entry)
        }
    }

    /** Ask until the server has finished the file; then seeking loads it anew. */
    private fun askAgain(entry: String) {
        background.schedule({
            handler.post {
                val url = current?.takeIf { it.entry == entry }?.url ?: return@post
                if (!unfinished) return@post
                background.execute {
                    val finished = runCatching { streams.isFinished(url) }.getOrDefault(false)
                    handler.post {
                        if (current?.entry != entry || !unfinished) return@post
                        if (finished) {
                            unfinished = false
                            reloadToSeek = true
                            core.onSeekable(true)
                        } else {
                            askAgain(entry)
                        }
                    }
                }
            }
        }, ASK_AGAIN_MS, TimeUnit.MILLISECONDS)
    }

    // --- Engine ----------------------------------------------------------------------------

    override val positionMs: Long get() = player.currentPosition.coerceAtLeast(0)

    override val durationMs: Long? get() = player.duration.takeIf { it != C.TIME_UNSET && it > 0 }

    override fun load(item: Item, positionMs: Long, play: Boolean) {
        current = item
        next = null
        renewed.clear()
        unfinished = false
        reloadToSeek = false
        failedLoad = null
        // An unfinished file starts at its beginning only.
        if (positionMs > 0) requireFinished(item)
        player.setMediaItem(mediaItem(item), positionMs)
        // Saying again what it already does would ask for the audio focus, also during a call.
        if (player.playWhenReady != play) player.playWhenReady = play
        player.prepare()
        showCover(item)
    }

    override fun prepareNext(item: Item?) {
        next = item
        val after = player.currentMediaItemIndex + 1
        if (player.mediaItemCount > after) player.removeMediaItems(after, player.mediaItemCount)
        if (item != null) {
            player.addMediaItem(mediaItem(item))
            showCover(item)
        }
    }

    override fun renew(item: Item) {
        val old = current?.takeIf { it.entry == item.entry } ?: return
        val added = player.currentMediaItem?.localConfiguration?.uri?.toString() ?: old.url
        renewed[added] = item.url
        current = item
    }

    override fun rename(old: String, new: String) {
        current = current?.let { if (it.entry == old) it.copy(entry = new) else it }
        next = next?.let { if (it.entry == old) it.copy(entry = new) else it }
        val index = (0 until player.mediaItemCount).firstOrNull { player.getMediaItemAt(it).mediaId == old } ?: return
        // Only the ID changes: the item keeps its address, so the audio goes on untouched.
        player.replaceMediaItem(index, player.getMediaItemAt(index).buildUpon().setMediaId(new).build())
    }

    override fun play() {
        if (player.playbackState == Player.STATE_IDLE) player.prepare()
        player.play()
    }

    override fun resume() {
        // Stopped by the address that had ended; a player that means to play takes it up from there.
        if (player.playbackState == Player.STATE_IDLE) player.prepare()
        if (!player.playWhenReady) player.play()
    }

    override fun pause() {
        player.pause()
    }

    override fun seekTo(positionMs: Long) {
        if (unfinished) return
        if (reloadToSeek) reload(positionMs) else player.seekTo(positionMs)
    }

    override fun skipToNext() {
        player.seekToNextMediaItem()
    }

    override fun reload(positionMs: Long) {
        val item = current ?: return
        if (positionMs > 0) requireFinished(item)
        reloadToSeek = false
        val items = listOfNotNull(mediaItem(item), next?.let(::mediaItem))
        player.setMediaItems(items, 0, positionMs)
        player.prepare()
        showCover(item)
    }

    override fun show(entry: String, track: Track) {
        stop()
        // Without an address and not prepared: only there for the system to show.
        val item = Item(entry, "", track)
        player.setMediaItem(mediaItem(item))
        showCover(item)
    }

    override fun stop() {
        current = null
        next = null
        renewed.clear()
        unfinished = false
        handler.removeCallbacks(ticker)
        player.stop()
        player.clearMediaItems()
        player.playWhenReady = false
    }

    override fun stayAwake(awake: Boolean) {
        if (!awake) {
            silenceLock.takeIf { it.isHeld }?.release()
        } else if (!silenceLock.isHeld) {
            // The core ends the wish for sound before this runs out.
            silenceLock.acquire(PlayerCore.SILENCE_LIMIT_MS + SILENCE_MARGIN_MS)
        }
    }

    private fun requireFinished(item: Item) {
        if (!item.url.startsWith("file:")) streams.requireFinished(item.url)
    }

    private fun mediaItem(item: Item, cover: ByteArray? = null): MediaItem = MediaItem.Builder()
        .setMediaId(item.entry)
        .apply { if (item.url.isNotEmpty()) setUri(item.url) }
        .setMediaMetadata(
            MediaMetadata.Builder()
                .setTitle(item.track.title)
                .setArtist(item.track.artist)
                .setAlbumTitle(item.track.album)
                .apply { if (cover != null) setArtworkData(cover, MediaMetadata.PICTURE_TYPE_FRONT_COVER) }
                .build(),
        )
        .build()

    /** The cover as data: an address would hand other apps a signed one. */
    private fun showCover(item: Item) {
        val image = item.track.image ?: return
        background.execute {
            val bytes = runCatching { cover(image.url) }.getOrNull() ?: return@execute
            handler.post {
                val index = (0 until player.mediaItemCount).firstOrNull {
                    player.getMediaItemAt(it).mediaId == item.entry
                } ?: return@post
                // Only the metadata changes: the item keeps the address it was added with.
                val added = player.getMediaItemAt(index)
                player.replaceMediaItem(
                    index,
                    added.buildUpon().setMediaMetadata(mediaItem(item, bytes).mediaMetadata).build(),
                )
            }
        }
    }

    /** The cover from the server, or from the store for a stored track. */
    private fun cover(address: String): ByteArray? {
        if (address.startsWith("file:")) return stored(address)?.takeIf { it.length() <= COVER_BYTES }?.readBytes()
        val url = below(server(), address) ?: return null
        return client.newCall(Request.Builder().url(url).build()).execute().use { answer ->
            answer.body?.takeIf { answer.isSuccessful && it.contentLength() <= COVER_BYTES }?.bytes()
        }
    }

    private companion object {
        const val TICK_MS = 500L
        const val TIMEOUT_S = 8L
        const val RETRY_STEP_MS = 1_000L
        const val RETRY_MAX_MS = 5_000L
        const val BUFFER_MS = 5 * 60_000
        const val BUFFER_BYTES = 32 * 1024 * 1024
        const val START_MS = 1_000
        const val RESTART_MS = 2_000
        const val STUCK_BUFFERING_MS = 15 * 60_000
        const val STUCK_SUPPRESSED_MS = 24 * 60 * 60_000
        const val SILENCE_MARGIN_MS = 60_000L
        const val ASK_AGAIN_MS = 3_000L
        const val COVER_BYTES = 4L * 1024 * 1024
    }
}
