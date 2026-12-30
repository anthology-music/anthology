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

    override fun onCreate() {
        super.onCreate()
        val open = PendingIntent.getActivity(
            this,
            0,
            Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE,
        )
        session = MediaSession.Builder(this, Controls(Playback.get(this)))
            .setSessionActivity(open)
            .setCallback(Admission(packageName))
            .build()
    }

    override fun onGetSession(controllerInfo: MediaSession.ControllerInfo): MediaSession? = session

    /** Swiping the app away ends playback: the queue ends with the interface. */
    override fun onTaskRemoved(rootIntent: Intent?) {
        Playback.get(this).core.clear()
        pauseAllPlayersAndStopSelf()
    }

    override fun onDestroy() {
        session?.release()
        session = null
        super.onDestroy()
    }

    /** Only the app itself and the system's controllers. */
    private class Admission(private val own: String) : MediaSession.Callback {
        override fun onConnect(
            session: MediaSession,
            controller: MediaSession.ControllerInfo,
        ): MediaSession.ConnectionResult =
            if (admits(own, controller.packageName, controller.isTrusted)) {
                super.onConnect(session, controller)
            } else {
                MediaSession.ConnectionResult.reject()
            }
    }

    /** What the system's controls do goes through the core: it owns the rules. */
    private class Controls(private val playback: Playback) : ForwardingSimpleBasePlayer(playback.engine.player) {
        override fun getState(): State {
            val state = super.getState()
            val commands = state.availableCommands.buildUpon()
                .removeAll(Player.COMMAND_SET_MEDIA_ITEM, Player.COMMAND_CHANGE_MEDIA_ITEMS)
                .addIf(Player.COMMAND_SEEK_TO_NEXT, playback.core.currentItem != null)
                .addIf(Player.COMMAND_SEEK_TO_PREVIOUS, playback.core.currentItem != null)
                .removeIf(Player.COMMAND_SEEK_IN_CURRENT_MEDIA_ITEM, !playback.core.seekable)
                .build()
            return state.buildUpon().setAvailableCommands(commands).build()
        }

        override fun handleSetPlayWhenReady(playWhenReady: Boolean): ListenableFuture<*> {
            playback.core.systemPlayWhenReady(playWhenReady)
            return Futures.immediateVoidFuture()
        }

        override fun handleStop(): ListenableFuture<*> {
            playback.core.systemPlayWhenReady(false)
            return Futures.immediateVoidFuture()
        }

        override fun handleSeek(mediaItemIndex: Int, positionMs: Long, seekCommand: Int): ListenableFuture<*> {
            when (seekCommand) {
                Player.COMMAND_SEEK_TO_NEXT, Player.COMMAND_SEEK_TO_NEXT_MEDIA_ITEM ->
                    playback.core.command(Action.NEXT)
                Player.COMMAND_SEEK_TO_PREVIOUS, Player.COMMAND_SEEK_TO_PREVIOUS_MEDIA_ITEM ->
                    playback.core.command(Action.PREVIOUS)
                else -> if (positionMs != C.TIME_UNSET) playback.core.systemSeek(positionMs)
            }
            return Futures.immediateVoidFuture()
        }
    }
}
