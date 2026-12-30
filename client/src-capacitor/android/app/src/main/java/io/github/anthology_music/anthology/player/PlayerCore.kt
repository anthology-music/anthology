package io.github.anthology_music.anthology.player

/** What the system shows about a track. */
data class Track(
    val title: String,
    val artist: String,
    val album: String,
    val durationMs: Long,
    val coverUrl: String?,
)

/** An entry of the queue with the address of its audio. */
data class Item(val entry: String, val url: String, val track: Track)

/** The player has gone from one entry to the prepared one by itself. */
data class Advance(val from: String, val to: String, val endPositionMs: Long)

/** The server and account it plays for. */
data class Owner(val server: String, val account: String)

enum class Failure(val code: String) {
    NETWORK("network"),
    EXPIRED("expired"),
    SOURCE("source"),
}

enum class PauseReason(val code: String) {
    INTERRUPTED("interrupted"),
    UNPLUGGED("unplugged"),
    FOCUS_LOST("focus_lost"),
}

enum class Action(val code: String) {
    NEXT("next"),
    PREVIOUS("previous"),
}

/** What a player that outlives the interface holds. */
data class Snapshot(
    val owner: Owner,
    val item: Item,
    val generation: Long,
    val positionMs: Long,
    val wanted: Boolean,
    val advances: List<Advance>,
)

/** What the core asks the media player to do. */
interface Engine {
    /** Where the current item is. */
    val positionMs: Long

    fun load(item: Item, positionMs: Long, play: Boolean)

    /** Replace what is prepared after the current item; null: nothing. */
    fun prepareNext(item: Item?)

    fun play()

    fun pause()

    fun seekTo(positionMs: Long)

    /** Go on to the prepared item, which the engine reports as an advance. */
    fun skipToNext()

    /** The current item anew, at a position. */
    fun reload(positionMs: Long)

    /** Forget the current and the prepared item. */
    fun stop()
}

/** Runs a task later, on the thread of the core. */
fun interface Scheduler {
    /** Returns a function that cancels the task. */
    fun after(delayMs: Long, task: () -> Unit): () -> Unit
}

/**
 * The rules of the native player (design of change android-app, decision 5): the prepared entry,
 * commands of the system's controls, reasons of a pause, the ten minutes without a network and
 * the changes of track the interface has not acknowledged. It knows nothing of Android; the
 * engine reports what the media player does. All calls come from one thread.
 */
class PlayerCore(
    private val engine: Engine,
    private val scheduler: Scheduler,
    private val onWanted: (Boolean) -> Unit = {},
) {
    private data class Loaded(val item: Item, val generation: Long)

    private data class Pending(val id: Long, val action: Action)

    /** Where the events go; null while no interface listens: it asks for a snapshot later. */
    var listener: ((String, Map<String, Any?>) -> Unit)? = null

    var owner: Owner? = null

    private var current: Loaded? = null
    private var next: Loaded? = null
    private val advances = mutableListOf<Advance>()

    private var command: Pending? = null
    private var cancelCommand: (() -> Unit)? = null
    private var commands = 0L

    private var sounding = false
    private var outage = false
    private var reloaded = false
    private var retriedFailure = false
    private var cancelSilence: (() -> Unit)? = null

    var seekable = true
        private set

    /** The user wants sound, also while a call or a lost network silences it. */
    var wanted = false
        private set(value) {
            if (field == value) return
            field = value
            onWanted(value)
        }

    val currentItem: Item? get() = current?.item
    val preparedItem: Item? get() = next?.item

    // --- the interface ---------------------------------------------------------------------

    fun load(item: Item, generation: Long, positionMs: Long, play: Boolean) {
        current = Loaded(item, generation)
        next = null
        forgetOutage()
        seekable = true
        wanted = play
        engine.load(item, positionMs, play)
    }

    /** Prepare the entry after the current one, if `currentGeneration` still is the current one. */
    fun prepareNext(currentGeneration: Long, item: Item?, generation: Long) {
        if (current?.generation != currentGeneration) return
        next = item?.let { Loaded(it, generation) }
        engine.prepareNext(item)
    }

    /** To the prepared entry at once, if it is `entry`; playing or paused as before. */
    fun goOn(entry: String) {
        if (next?.item?.entry == entry) engine.skipToNext()
    }

    fun play() {
        if (current == null) return
        wanted = true
        engine.play()
        if (outage && !sounding) awaitSound()
    }

    fun pause() {
        wanted = false
        stopWaiting()
        engine.pause()
    }

    fun seekTo(positionMs: Long) {
        if (current == null) return
        engine.seekTo(positionMs)
    }

    /** End playback and drop both items. */
    fun stop() {
        engine.stop()
        current = null
        next = null
        wanted = false
        forgetOutage()
        withdrawCommand()
    }

    fun clear() {
        stop()
        advances.clear()
        owner = null
    }

    fun acknowledge(advance: Advance) {
        advances.remove(advance)
    }

    fun commandTaken(id: Long) {
        if (command?.id != id) return
        cancelCommand?.invoke()
        command = null
    }

    fun snapshot(): Snapshot? {
        val owner = owner ?: return null
        val loaded = current ?: return null
        return Snapshot(
            owner,
            loaded.item,
            loaded.generation,
            engine.positionMs,
            wanted,
            advances.toList(),
        )
    }

    // --- the system's media controls -------------------------------------------------------

    fun systemPlayWhenReady(play: Boolean) {
        if (current == null) return
        if (play) {
            play()
            emit("play")
        } else {
            pause()
            emit("pause")
        }
    }

    fun systemSeek(positionMs: Long) {
        if (!seekable) return
        seekTo(positionMs)
    }

    /** Next and previous go to the interface, which owns the queue. */
    fun command(action: Action) {
        if (current == null) return
        cancelCommand?.invoke()
        val pending = Pending(++commands, action)
        command = pending
        emit("command", "id" to pending.id, "action" to action.code)
        cancelCommand = scheduler.after(COMMAND_TIMEOUT_MS) {
            if (command != pending) return@after
            command = null
            emit("commandWithdrawn", "id" to pending.id)
            // Both start from the same entry, so a skip that was sent already does no harm.
            if (pending.action == Action.NEXT && next != null) engine.skipToNext()
        }
    }

    private fun withdrawCommand() {
        cancelCommand?.invoke()
        command?.let { emit("commandWithdrawn", "id" to it.id) }
        command = null
    }

    // --- what the media player does --------------------------------------------------------

    fun onTick(durationMs: Long?) {
        emit("state", "positionMs" to engine.positionMs, "durationMs" to durationMs)
    }

    fun onSounding(value: Boolean) {
        sounding = value
        if (value) {
            stopWaiting()
            emit("playing")
        } else if (outage && wanted) {
            awaitSound()
        }
    }

    fun onBuffering() {
        sounding = false
        emit("waiting")
        if (!outage) return
        if (wanted) awaitSound()
        // An unfinished stream cannot be resumed with a range: ask for it anew, once.
        if (!seekable && !reloaded) {
            reloaded = true
            engine.reload(engine.positionMs)
        }
    }

    /** A load got no answer and is tried again. */
    fun onNetworkTrouble() {
        retriedFailure = false
        if (outage || current == null) return
        outage = true
        reloaded = false
        emit("error", "failure" to Failure.NETWORK.code)
        if (wanted && !sounding) awaitSound()
    }

    fun onNetworkBack() {
        outage = false
        stopWaiting()
    }

    fun onSeekable(value: Boolean) {
        if (seekable == value) return
        seekable = value
        emit("seekable", "seekable" to value)
    }

    fun onInterrupted(interrupted: Boolean) {
        if (current == null) return
        if (interrupted) {
            emit("pause", "reason" to PauseReason.INTERRUPTED.code)
        } else if (wanted) {
            emit("play")
        }
    }

    /** The media player paused for good: unplugged headphones or another app's sound. */
    fun onPausedBySystem(reason: PauseReason) {
        if (current == null) return
        wanted = false
        stopWaiting()
        emit("pause", "reason" to reason.code)
    }

    fun onEnded() {
        sounding = false
        emit("ended", "positionMs" to engine.positionMs)
    }

    /** The media player went on to the prepared item. */
    fun onAdvanced(endPositionMs: Long) {
        val from = current ?: return
        val to = next ?: return
        val advance = Advance(from.item.entry, to.item.entry, endPositionMs)
        advances.add(advance)
        current = to
        next = null
        forgetOutage()
        seekable = true
        emit(
            "advanced",
            "from" to advance.from,
            "to" to advance.to,
            "url" to to.item.url,
            "endPositionMs" to advance.endPositionMs,
        )
    }

    /** The prepared item cannot be loaded: the current one ends as if nothing was prepared. */
    fun onNextFailed() {
        next = null
    }

    fun onFailure(failure: Failure) {
        sounding = false
        // A load that got no answer where the player jumped (an index at the end of the file) is
        // tried again from a wrong place, and what comes then says nothing about the file.
        if (failure == Failure.SOURCE && current != null && !retriedFailure) {
            retriedFailure = true
            engine.reload(engine.positionMs)
            return
        }
        stopWaiting()
        emit("error", "failure" to failure.code)
    }

    // --- ten minutes without a network -----------------------------------------------------

    private fun awaitSound() {
        if (cancelSilence != null) return
        cancelSilence = scheduler.after(SILENCE_LIMIT_MS) {
            cancelSilence = null
            // Paused where it stopped; what the user wanted ends here.
            wanted = false
            engine.pause()
            emit("pause")
        }
    }

    private fun stopWaiting() {
        cancelSilence?.invoke()
        cancelSilence = null
    }

    private fun forgetOutage() {
        retriedFailure = false
        outage = false
        sounding = false
        stopWaiting()
    }

    private fun emit(type: String, vararg data: Pair<String, Any?>) {
        val generation = current?.generation
        listener?.invoke(type, mapOf("generation" to generation, *data))
    }

    companion object {
        const val COMMAND_TIMEOUT_MS = 2_000L
        const val SILENCE_LIMIT_MS = 10 * 60_000L
    }
}
