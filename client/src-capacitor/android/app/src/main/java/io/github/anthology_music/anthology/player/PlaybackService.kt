package io.github.anthology_music.anthology.player

import android.app.PendingIntent
import android.content.Intent
import androidx.annotation.OptIn
import androidx.media3.common.C
import androidx.media3.common.ForwardingSimpleBasePlayer
import androidx.media3.common.Player
import androidx.media3.common.util.UnstableApi
import androidx.media3.session.MediaSession
import androidx.media3.session.MediaSessionService
import com.google.common.util.concurrent.Futures
import com.google.common.util.concurrent.ListenableFuture
import io.github.anthology_music.anthology.MainActivity

/** The foreground service of playback, with its notification and media session. */
@OptIn(UnstableApi::class)
class PlaybackService : MediaSessionService() {
    private var session: MediaSession? = null
    private var controls: Controls? = null

    override fun onCreate() {
        super.onCreate()
        val open = PendingIntent.getActivity(
            this,
            0,
            Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE,
        )
        val playback = Playback.get(this)
        val controls = Controls(playback).also { this.controls = it }
        playback.addListener(controls.changed)
        session = MediaSession.Builder(this, controls)
            .setSessionActivity(open)
            .setCallback(Admission(packageName))
            .build()
    }

    override fun onGetSession(controllerInfo: MediaSession.ControllerInfo): MediaSession? = session

    /** Swiping the app away ends playback: the queue ends with the interface. */
    override fun onTaskRemoved(rootIntent: Intent?) {
        // The last report goes first; the core waits for its answer for two seconds at most.
        Playback.get(this).core.clear { pauseAllPlayersAndStopSelf() }
    }

    override fun onDestroy() {
        controls?.let { Playback.get(this).removeListener(it.changed) }
        session?.release()
        session = null
        super.onDestroy()
    }

    /** Only the app itself and the system's controllers. */
    private class Admission(private val own: String) : MediaSession.Callback {
        override fun onConnect(
            session: MediaSession,
            controller: MediaSession.ControllerInfo,
        ): MediaSession.ConnectionResult = if (admits(own, controller.packageName, controller.isTrusted)) {
            super.onConnect(session, controller)
        } else {
            MediaSession.ConnectionResult.reject()
        }
    }

    /** What the system's controls do goes through the core: it owns the rules. */
    private class Controls(private val playback: Playback) : ForwardingSimpleBasePlayer(playback.engine.player) {
        /** The core changed something that the media player itself does not know of. */
        val changed: () -> Unit = {
            val core = playback.core
            val state = Triple(core.currentId, core.wanted, core.seekable)
            if (state != shown) {
                shown = state
                invalidateState()
            }
        }
        private var shown: Triple<String?, Boolean, Boolean>? = null

        override fun getState(): State {
            val state = super.getState()
            val core = playback.core
            val commands = state.availableCommands.buildUpon()
                .removeAll(Player.COMMAND_SET_MEDIA_ITEM, Player.COMMAND_CHANGE_MEDIA_ITEMS)
                .addIf(Player.COMMAND_SEEK_TO_NEXT, core.currentId != null)
                .addIf(Player.COMMAND_SEEK_TO_PREVIOUS, core.currentId != null)
                .removeIf(Player.COMMAND_SEEK_IN_CURRENT_MEDIA_ITEM, !core.seekable)
                .build()
            val builder = state.buildUpon().setAvailableCommands(commands)
            val shown = shownAs(
                core.wanted,
                core.currentId != null && !state.timeline.isEmpty,
                state.playbackState == Player.STATE_IDLE,
                state.playbackState == Player.STATE_ENDED,
            )
            if (shown != Shown.AS_IS) {
                val loading = shown == Shown.LOADING
                builder.setPlayerError(null)
                    .setPlaybackState(if (loading) Player.STATE_BUFFERING else Player.STATE_READY)
                    .setPlayWhenReady(loading, Player.PLAY_WHEN_READY_CHANGE_REASON_USER_REQUEST)
            }
            return builder.build()
        }

        override fun handleSetPlayWhenReady(playWhenReady: Boolean): ListenableFuture<*> {
            if (playWhenReady) playback.core.play() else playback.core.pause()
            return Futures.immediateVoidFuture()
        }

        override fun handleStop(): ListenableFuture<*> {
            playback.core.pause()
            return Futures.immediateVoidFuture()
        }

        override fun handleSeek(mediaItemIndex: Int, positionMs: Long, seekCommand: Int): ListenableFuture<*> {
            when (seekCommand) {
                Player.COMMAND_SEEK_TO_NEXT, Player.COMMAND_SEEK_TO_NEXT_MEDIA_ITEM -> playback.core.next()

                Player.COMMAND_SEEK_TO_PREVIOUS, Player.COMMAND_SEEK_TO_PREVIOUS_MEDIA_ITEM ->
                    playback.core.previous()

                else -> if (positionMs != C.TIME_UNSET) playback.core.seek(positionMs)
            }
            return Futures.immediateVoidFuture()
        }
    }
}
