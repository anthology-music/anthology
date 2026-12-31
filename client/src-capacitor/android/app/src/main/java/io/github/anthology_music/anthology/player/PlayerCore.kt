package io.github.anthology_music.anthology.player

/** An entry with the address of its audio, as the media player takes it. */
data class Item(val entry: String, val url: String, val track: Track)

/** The server and account it plays for. */
data class Owner(val server: String, val account: String)

enum class Failure { NETWORK, EXPIRED, SOURCE }

/** What the interface shows. */
data class Snapshot(
    val owner: Owner?,
    /** The entry the player is at; null if it holds nothing. */
    val entryId: String?,
    /** Its duration is the media player's once that knows it, its image valid for the time left. */
    val track: Track?,
    /** The entry after it as the last answer named it, also if it cannot be delivered. */
    val nextId: String?,
    val positionMs: Long,
    val wanted: Boolean,
    /** Sound is wanted and there is none. */
    val waiting: Boolean,
    val seekable: Boolean,
    val missing: Set<String>,
    /** There is a ticket and the server has not refused it. */
    val ticket: Boolean,
)

/** What the core asks the media player to do. */
interface Engine {
    /** Where the current item is. */
    val positionMs: Long

    /** The duration of the current item, once known. */
    val durationMs: Long?

    fun load(item: Item, positionMs: Long, play: Boolean)

    /** Replace what is prepared after the current item; null: nothing. */
    fun prepareNext(item: Item?)

    /** A new address for the current item, used from its next request on, without a break. */
    fun renew(item: Item)

    fun play()

    /**
     * Play on with an address that replaces one that had ended. Unlike [play], which the user asked
     * for, it never asks for the audio focus while that is only lent away.
     */
    fun resume()

    fun pause()

    fun seekTo(positionMs: Long)

    /** Go on to the prepared item, which the engine reports as an advance. */
    fun skipToNext()

    /** The current item anew, at a position. */
    fun reload(positionMs: Long)

    /** An entry without audio takes the place of the current item: only shown, never played. */
    fun show(entry: String, track: Track)

    /** Forget the current and the prepared item. */
    fun stop()

    /** Keep the processor and the service running while sound is wanted and there is none. */
    fun stayAwake(awake: Boolean)
}

/** Time of the phone's running clock, which the user cannot set. */
interface Scheduler {
    fun now(): Long

    /** Runs the task on the thread of the core; returns a function that cancels it. */
    fun after(delayMs: Long, task: () -> Unit): () -> Unit
}

/**
 * The rules of the native player (design of change android-app, decision 5): it follows the queue
 * of its device by itself. It tells [source] one thing at a time, goes on to the prepared entry,
 * skips what cannot be played, and reports what happened. It knows nothing of Android; all calls
 * come from one thread.
 */
class PlayerCore(
    private val engine: Engine,
    private val source: QueueSource,
    private val scheduler: Scheduler,
    private val silenceLimitMs: Long = SILENCE_LIMIT_MS,
) {
    /** One thing to tell or ask the server; they go out in the order they arose. */
    private sealed interface Job {
        /** A change of track that happened; repeated until it is answered. */
        class Change(val from: String, val endMs: Long, val to: String?) : Job

        class Report(val entry: String, val positionMs: Long, val playing: Boolean) : Job

        /** "Next" or "previous" that the player cannot do by itself; sent once. */
        class Press(val entry: String, val by: Int, val positionMs: Long) : Job

        /** Going on from an entry that cannot be played. */
        class Unplayable(val entry: String, val positionMs: Long) : Job

        /** New addresses for what is held. */
        data class Renew(val entry: String) : Job

        /** What is current? */
        class Ask : Job
    }

    /** An entry the player is at or has prepared, with its address if it has one. */
    private class Held(val id: String, var track: Track, var url: String?, var expiresAt: Long) {
        var imageUntil = 0L
        val item: Item? get() = url?.let { Item(id, it, track) }
    }

    /** Told after every change of the snapshot. */
    var listener: (() -> Unit)? = null

    var owner: Owner? = null
        private set

    private var current: Held? = null

    /** What the engine has behind the current item. */
    private var prepared: Held? = null
    private var nextId: String? = null
    private val missing = mutableSetOf<String>()

    private val jobs = mutableListOf<Job>()
    private var sent: Job? = null

    /** What was on its way at a `sync`: its answer is not used to load anything. */
    private var outdated: Job? = null

    /** The job whose answer is being taken over. */
    private var answering: Job? = null

    /** Raised by everything that makes an answer still on its way out of date. */
    private var round = 0
    private var cancelRetry: (() -> Unit)? = null
    private var retryMs = 0L

    private var ticket = false

    private var holding = false
    private var holdWaiter: ((Boolean) -> Unit)? = null
    private var cancelHold: (() -> Unit)? = null

    /** What `sync` sent and has no answer to yet, and the actions that wait for it. */
    private var syncJob: Job? = null
    private val afterSync = mutableListOf<() -> Unit>()

    /** Ends what waits for a first entry: the music never starts by itself much later. */
    private var cancelWaiting: (() -> Unit)? = null

    /** The server rejected a request and no answer came since. */
    private var rejected = false

    private var sounding = false
    private var interrupted = false
    private var cancelSilence: (() -> Unit)? = null
    private var cancelReport: (() -> Unit)? = null
    private var cancelRenewal: (() -> Unit)? = null
    private var cancelPress: (() -> Unit)? = null

    /** A load of audio got no answer: what fails next may only be cut off. */
    private var cutOff = false
    private var renewedForRefusal = false

    /** Whether the current entry has sounded, and how long skipping waits after failures. */
    private var sounded = false
    private var skipDelayMs = 0L
    private var cancelSkip: (() -> Unit)? = null

    var seekable = true
        private set

    /** The user wants sound, also while a call or a lost network silences it. */
    var wanted = false
        private set

    val currentId: String? get() = current?.id

    // --- the interface ---------------------------------------------------------------------

    /** Who to play for. Another server or account ends what plays. Sends nothing. */
    fun start(owner: Owner, ticket: String) {
        if (this.owner != null && this.owner != owner) wipe()
        this.owner = owner
        source.ticket(ticket)
        this.ticket = true
        changed()
    }

    /**
     * Send what is open and then nothing until [sync] or [release], for [HOLD_MS] at most.
     * `done` gets false if the server did not answer in time.
     */
    fun hold(done: (Boolean) -> Unit) {
        endHold()
        if (current == null) endWaiting()
        if (current == null || !ticket) {
            drop()
            held(done)
            return
        }
        holdWaiter = done
        cancelRetry?.invoke()
        cancelRetry = null
        cancelHold = scheduler.after(HOLD_MS) {
            holdWaiter = null
            done(false)
        }
        report()
        send()
    }

    private fun held(done: (Boolean) -> Unit) {
        cancelHold?.invoke()
        holdWaiter = null
        holding = true
        cancelHold = scheduler.after(HOLD_MS) { endHold() }
        done(true)
    }

    fun release() {
        if (current == null) {
            endWaiting()
            settle()
        }
        endHold()
        changed()
    }

    private fun endHold() {
        cancelHold?.invoke()
        cancelHold = null
        holdWaiter?.let { it(false) }
        holdWaiter = null
        holding = false
        send()
    }

    /** The interface changed the queue. With `play`, it started or chose something. */
    fun sync(play: Boolean) {
        cancelHold?.invoke()
        holdWaiter = null
        holding = false
        outdated = sent
        if (play) {
            // Changes since `hold` are about a queue that no longer is.
            drop()
            wanted = true
        }
        if (current == null) {
            endWaitingActions()
            cancelWaiting = scheduler.after(silenceLimitMs) {
                if (current == null) pause()
            }
        }
        syncJob = if (play || current == null) {
            // One that is on its way was asked before the change.
            jobs.lastOrNull { it is Job.Ask && it !== sent } ?: Job.Ask().also(jobs::add)
        } else {
            report()
        }
        settle()
        send()
        changed()
    }

    fun play() {
        val held = current
        if (held == null) {
            if (syncJob == null) return sync(true)
            wanted = true
        } else {
            if (wanted && sounding) return
            // Only the interface can help, and its new ticket does not start the music.
            if (!ticket && spent(held)) return
            wanted = true
            when {
                held.id in missing -> {
                    missing.remove(held.id)
                    // Loaded anew with the address that the answer brings.
                    held.url = null
                    renew(first = true)
                }

                // After a long pause: the new address first.
                expired(held) -> renew(first = true)

                else -> engine.play()
            }
            report()
        }
        settle()
        send()
        changed()
    }

    fun pause() {
        if (current == null) endWaitingActions()
        if (current == null && !wanted) return
        wanted = false
        cancelSkip?.invoke()
        jobs.removeAll { it is Job.Unplayable && it !== sent }
        engine.pause()
        report()
        settle()
        send()
        changed()
    }

    fun seek(positionMs: Long) = onHeld { _ ->
        if (seekable) {
            report()
            engine.seekTo(positionMs)
            report(positionMs)
            send()
            changed()
        }
    }

    fun next() = onHeld { held ->
        if (prepared != null) {
            engine.skipToNext()
        } else {
            press(Job.Press(held.id, 1, engine.positionMs))
        }
    }

    fun previous() = onHeld { held ->
        if (engine.positionMs > RESTART_WITHIN_MS) {
            restart()
        } else {
            press(Job.Press(held.id, -1, engine.positionMs))
        }
    }

    /** An action on the current entry: after an unanswered sync, on what that loaded. */
    private fun onHeld(action: (Held) -> Unit) {
        val held = current
        if (held != null && syncJob == null) return action(held)
        if (syncJob == null) sync(false)
        afterSync.add { current?.let(action) }
    }

    private fun endWaitingActions() {
        cancelWaiting?.invoke()
        cancelWaiting = null
        afterSync.clear()
    }

    /** Nothing that was asked for while nothing was held happens any more. */
    private fun endWaiting() {
        endWaitingActions()
        wanted = false
    }

    /**
     * End playback and drop entries, ticket and owner. The last report is sent first; `done` is
     * called when it is answered, after [LAST_REPORT_MS] at the latest.
     */
    fun clear(done: () -> Unit = {}) {
        val last = current?.takeIf { ticket }?.let {
            Progress(it.id, 0, engine.positionMs, false, emptySet())
        }
        var finished = false
        val finish = {
            if (!finished) {
                finished = true
                done()
            }
        }
        if (last != null) {
            val cancel = scheduler.after(LAST_REPORT_MS) { finish() }
            source.progress(last) {
                cancel()
                finish()
            }
        }
        wipe()
        if (last == null) finish()
        changed()
    }

    fun snapshot(): Snapshot {
        val held = current
        val track = held?.track?.let { track ->
            track.copy(
                durationMs = engine.durationMs ?: track.durationMs,
                image = track.image?.copy(expiresInMs = (held.imageUntil - scheduler.now()).coerceAtLeast(0)),
            )
        }
        return Snapshot(
            owner,
            held?.id,
            track,
            nextId,
            if (held == null) 0 else engine.positionMs,
            wanted,
            wanted && !sounding && !interrupted,
            seekable,
            missing.toSet(),
            ticket,
        )
    }

    // --- what the media player does --------------------------------------------------------

    /** The media player learned something that the snapshot shows. */
    fun refresh() = changed()

    fun onSounding(value: Boolean) {
        sounding = value
        if (value) {
            sounded = true
            skipDelayMs = 0
            renewedForRefusal = false
        }
        settle()
        changed()
    }

    /** A call or another app's sound, which ends by itself: the wish stays. */
    fun onInterrupted(value: Boolean) {
        interrupted = value
        settle()
        changed()
    }

    /** Unplugged headphones or a lasting loss of the audio focus: as if the user paused. */
    fun onPausedBySystem() {
        if (current == null) return
        wanted = false
        report()
        settle()
        send()
        changed()
    }

    /** A load of audio got no answer; the media player tries again by itself. */
    fun onNetworkTrouble() {
        if (current == null) return
        cutOff = true
        // An unfinished stream cannot be resumed with a range: it is asked for anew.
        if (!seekable && !sounding) engine.reload(engine.positionMs)
    }

    fun onNetworkBack() {
        if (cancelRetry != null) {
            cancelRetry?.invoke()
            cancelRetry = null
            retryMs = 0
            send()
        }
    }

    fun onSeekable(value: Boolean) {
        if (seekable == value) return
        seekable = value
        changed()
    }

    /** The current item cannot be played on. */
    fun onFailure(failure: Failure) {
        sounding = false
        val held = current ?: return
        when {
            failure == Failure.NETWORK -> onNetworkTrouble()

            // Nothing new can be had: it ends here.
            !ticket -> stopWanting()

            failure == Failure.EXPIRED && !renewedForRefusal -> {
                renewedForRefusal = true
                held.expiresAt = scheduler.now()
                renew(first = true)
                send()
            }

            failure == Failure.SOURCE && cutOff -> {
                cutOff = false
                engine.reload(engine.positionMs)
            }

            else -> unplayable(held, if (sounded) engine.positionMs else 0)
        }
        settle()
        changed()
    }

    /** The current item is over and nothing was prepared. */
    fun onEnded() {
        sounding = false
        val held = current ?: return
        if (!ticket) {
            stopWanting()
        } else if (jobs.none { it is Job.Change && it.from == held.id }) {
            jobs.add(Job.Change(held.id, engine.positionMs, null))
        }
        settle()
        send()
        changed()
    }

    /** The media player went on to the prepared item. */
    fun onAdvanced(endPositionMs: Long) {
        val from = current ?: return
        val to = prepared ?: return
        jobs.add(Job.Change(from.id, endPositionMs, to.id))
        moveTo(to)
        // Without a gap the media player never stopped sounding and will not say that it does.
        if (sounding) {
            sounded = true
            skipDelayMs = 0
        }
        settle()
        send()
        changed()
    }

    /** The prepared item cannot be loaded: the current one ends as if nothing was prepared. */
    fun onNextFailed() {
        prepared = null
    }

    // --- talking to the server --------------------------------------------------------------

    private fun report(positionMs: Long = engine.positionMs): Job? {
        val held = current ?: return null
        val report = Job.Report(held.id, positionMs, wanted)
        val last = jobs.lastOrNull()
        // The server counts a play by the furthest position: nothing further back replaces it.
        if (last is Job.Report && last !== sent && last.entry == held.id && positionMs >= last.positionMs) {
            jobs.removeAt(jobs.lastIndex)
            if (syncJob === last) syncJob = report
        }
        jobs.add(report)
        return report
    }

    private fun renew(first: Boolean) {
        val held = current ?: return
        val job = Job.Renew(held.id)
        if (job in jobs) return
        // Ahead of what waits, behind what is on its way.
        val at = if (first) (if (sent != null && jobs.firstOrNull() === sent) 1 else 0) else jobs.size
        jobs.add(at, job)
    }

    private fun press(press: Job.Press) {
        jobs.removeAll { it is Job.Press && it !== sent }
        jobs.add(press)
        cancelPress?.invoke()
        cancelPress = scheduler.after(PRESS_MS) {
            // An answer that comes later is taken like any other.
            if (press !== sent && jobs.remove(press)) unanswered(press)
        }
        cancelRetry?.invoke()
        cancelRetry = null
        send()
    }

    /** "Previous" goes to the start of the track; "next" changes nothing. */
    private fun unanswered(press: Job.Press) {
        if (press.by < 0 && current?.id == press.entry) restart()
    }

    private fun restart() {
        if (seekable) {
            seek(0)
        } else {
            engine.reload(0)
        }
    }

    private fun send() {
        if (sent != null || holding || cancelRetry != null || !ticket) return
        val job = jobs.firstOrNull()
        if (job == null) {
            holdWaiter?.let { held(it) }
            return
        }
        val request = request(job)
        val asked = round
        sent = job
        source.progress(request) { reply ->
            // What was dropped meanwhile says nothing any more.
            if (asked == round) {
                sent = null
                answered(job, request, reply)
            }
        }
    }

    private fun request(job: Job): Progress {
        val position = if (current == null) 0 else engine.positionMs
        val next = setOf(Which.NEXT)
        val both = setOf(Which.CURRENT, Which.NEXT)
        return when (job) {
            is Job.Change -> Progress(job.from, 1, job.endMs, wanted, next)
            is Job.Report -> Progress(job.entry, 0, job.positionMs, job.playing, next)
            is Job.Press -> Progress(job.entry, job.by, job.positionMs, wanted, both)
            is Job.Unplayable -> Progress(job.entry, 1, job.positionMs, wanted, both)
            is Job.Renew -> Progress(job.entry, 0, position, wanted, both)
            is Job.Ask -> Progress(null, 0, position, wanted, both)
        }
    }

    private fun answered(job: Job, request: Progress, reply: Reply) {
        when (reply) {
            Reply.NoAnswer -> {
                if (job is Job.Press) {
                    jobs.remove(job)
                    cancelPress?.invoke()
                    unanswered(job)
                } else {
                    pauseSending()
                }
                // The actions that waited for the sync do not wait for the network.
                if (job === syncJob && current != null) synced()
            }

            Reply.Refused -> refused()

            Reply.Rejected -> if (rejected) refused() else startOver(job)

            is Reply.Answered -> {
                retryMs = 0
                rejected = false
                if (job is Job.Press) cancelPress?.invoke()
                // A change stays until an answer confirms it.
                if (job !is Job.Change) jobs.remove(job)
                answering = job
                follow(job, request, reply.answer)
                answering = null
                if (syncJob != null && syncJob !in jobs && jobs.none { it is Job.Ask }) synced()
            }
        }
        send()
        settle()
        changed()
    }

    /**
     * The server does not take what was sent, and what waits behind it would never leave: drop
     * it all and ask, after the pause, what is current.
     */
    private fun startOver(job: Job) {
        rejected = true
        if (job is Job.Press) cancelPress?.invoke()
        jobs.clear()
        val ask = Job.Ask()
        jobs.add(ask)
        if (syncJob != null) syncJob = ask
        pauseSending()
    }

    private fun pauseSending() {
        retryMs = if (retryMs == 0L) RETRY_MS else (retryMs * 2).coerceAtMost(RETRY_MAX_MS)
        cancelRetry = scheduler.after(retryMs) {
            cancelRetry = null
            send()
        }
    }

    private fun synced() {
        syncJob = null
        val actions = afterSync.toList()
        afterSync.clear()
        actions.forEach { it() }
    }

    /** What the answer to `job` says about what to play. */
    private fun follow(job: Job, request: Progress, answer: Answer) {
        val entry = answer.current
        if (answer.zone || entry == null) {
            wipeEntries()
            return
        }
        val changes = jobs.filterIsInstance<Job.Change>()
        val first = changes.firstOrNull()
        if (first != null) {
            val led = changes.indexOfFirst { it.to == entry.id }
            when {
                // The server is where the changes up to there led.
                led >= 0 -> {
                    changes.take(led + 1).forEach { jobs.remove(it) }
                    if (led == changes.lastIndex && current?.id == entry.id) keep(entry, answer.next, request)
                }

                // Asked ahead of the change: the server does not know of it yet.
                entry.id == first.from && job !== first && job !is Job.Ask -> Unit

                entry.id == first.from && job === first -> {
                    jobs.removeAll(changes)
                    endOfQueue(entry, request)
                }

                else -> {
                    jobs.removeAll(changes)
                    if (current?.id == entry.id) keep(entry, answer.next, request) else take(entry, answer, request)
                }
            }
            return
        }
        val from = when (job) {
            is Job.Press -> job.entry
            is Job.Unplayable -> job.entry
            else -> null
        }
        when {
            from == entry.id && request.by > 0 -> endOfQueue(entry, request)
            from == entry.id && request.by < 0 -> restart()
            current?.id != entry.id -> take(entry, answer, request)
            else -> keep(entry, answer.next, request)
        }
    }

    /** The answer names what the player holds: take over addresses and the entry after it. */
    private fun keep(entry: Entry, next: Entry?, request: Progress) {
        val held = current ?: return
        describe(held, entry.track)
        val address = entry.address
        if (address != null) {
            val unloaded = held.url == null
            val refused = renewedForRefusal && expired(held)
            val due = expired(held)
            held.url = address.url
            held.expiresAt = scheduler.now() + address.expiresInMs
            val item = held.item!!
            if (unloaded || refused) {
                engine.load(item, engine.positionMs, wanted)
            } else {
                engine.renew(item)
                if (due && wanted) engine.resume()
            }
        } else if (Which.CURRENT in request.addresses && expired(held)) {
            unplayable(held, engine.positionMs)
        }
        follows(next, request)
        schedule()
    }

    private fun follows(next: Entry?, request: Progress) {
        nextId = next?.id
        val address = next?.address
        // Nothing is prepared behind an entry that has no audio itself.
        if (current?.url == null) return
        when {
            next == null -> prepare(null)

            address != null -> {
                val old = prepared
                if (old?.id != next.id || old.expiresAt < currentEndsAt()) {
                    val held = Held(next.id, next.track, address.url, scheduler.now() + address.expiresInMs)
                    describe(held, next.track)
                    prepare(held)
                }
            }

            // Asked for and not given: it cannot be delivered.
            Which.NEXT in request.addresses -> prepare(null)
        }
    }

    private fun prepare(held: Held?) {
        if (held == null && prepared == null) return
        prepared = held
        engine.prepareNext(held?.item)
    }

    private fun describe(held: Held, track: Track) {
        held.track = track
        held.imageUntil = scheduler.now() + (track.image?.expiresInMs ?: 0)
    }

    /** Load the entry that the answer names, with its address or after asking for it. */
    private fun take(entry: Entry, answer: Answer, request: Progress) {
        // What `sync` sent is still to be answered, and says what to load.
        if (answering != null && answering === outdated) return
        val known = prepared?.takeIf { it.id == entry.id && !expired(it) }
        val address = entry.address
        val held = when {
            address != null ->
                Held(entry.id, entry.track, address.url, scheduler.now() + address.expiresInMs)

            Which.CURRENT in request.addresses -> Held(entry.id, entry.track, null, 0)

            known != null -> Held(entry.id, entry.track, known.url, known.expiresAt)

            else -> {
                if (jobs.none { it is Job.Ask }) jobs.add(0, Job.Ask())
                return
            }
        }
        describe(held, entry.track)
        moveTo(held)
        val item = held.item
        if (item == null) {
            engine.show(held.id, held.track)
            nextId = answer.next?.id
            unplayable(held, 0)
        } else {
            engine.load(item, answer.positionMs, wanted)
            // The address of the entry after it came along, if it was asked for.
            follows(answer.next, request)
        }
        schedule()
    }

    /** The player is at another entry now. */
    private fun moveTo(held: Held) {
        // The actions that waited for this entry are carried out; only their limit ends.
        cancelWaiting?.invoke()
        cancelWaiting = null
        current = held
        prepared = null
        nextId = null
        seekable = true
        sounded = false
        renewedForRefusal = false
        schedule()
    }

    /** The answer to "next" names the entry it was sent from. */
    private fun endOfQueue(entry: Entry, request: Progress) {
        wanted = false
        val held = current
        if (held?.id == entry.id) {
            engine.pause()
            if (held.url != null) engine.seekTo(0)
        } else {
            // It went on to an entry that is no longer there.
            take(entry, Answer(entry, null, 0, false), request)
        }
    }

    private fun unplayable(held: Held, positionMs: Long) {
        missing.add(held.id)
        if (!wanted) return
        cancelSkip?.invoke()
        val go = {
            if (current === held && wanted && jobs.none { it is Job.Unplayable }) {
                jobs.add(Job.Unplayable(held.id, positionMs))
                send()
            }
        }
        if (skipDelayMs == 0L) {
            go()
        } else {
            cancelSkip = scheduler.after(skipDelayMs) { go() }
        }
        skipDelayMs = if (skipDelayMs == 0L) SKIP_MS else (skipDelayMs * 2).coerceAtMost(SKIP_MAX_MS)
    }

    private fun refused() {
        ticket = false
        source.ticket(null)
        jobs.removeAll { it !is Job.Change }
        syncJob = null
        rejected = false
        endWaitingActions()
        prepare(null)
        holdWaiter?.let { held(it) }
        // Nothing to play on with: the wish must not come true with the next ticket.
        val held = current
        if (held == null || (!sounding && !interrupted && spent(held))) stopWanting()
    }

    private fun stopWanting() {
        wanted = false
        engine.pause()
    }

    // --- addresses ----------------------------------------------------------------------------

    private fun expired(held: Held) = held.url != null && scheduler.now() >= held.expiresAt

    /** Nothing more can be loaded for it without a new address. */
    private fun spent(held: Held) = held.url == null || expired(held) || held.id in missing

    private fun currentEndsAt(): Long {
        val held = current ?: return scheduler.now()
        val duration = engine.durationMs ?: held.track.durationMs
        return scheduler.now() + (duration - engine.positionMs).coerceAtLeast(0)
    }

    /** Replace an address that ends before the current track does, ahead of its end. */
    private fun schedule() {
        cancelRenewal?.invoke()
        cancelRenewal = null
        val ends = currentEndsAt()
        val soonest = listOfNotNull(current, prepared)
            .filter { it.url != null && it.expiresAt < ends }
            .minOfOrNull { it.expiresAt }
            ?: return
        val left = (soonest - scheduler.now()).coerceAtLeast(0)
        val delay = maxOf(left - RENEW_AHEAD_MS, left / 2, RENEW_MIN_MS)
        cancelRenewal = scheduler.after(delay) {
            cancelRenewal = null
            if (wanted) {
                renew(first = false)
                send()
            }
        }
    }

    // --- silence and regular reports --------------------------------------------------------

    /** Keep the timers in step with what is wanted and heard. */
    private fun settle() {
        val silent = wanted && !sounding && !interrupted
        engine.stayAwake(silent)
        if (!silent) {
            cancelSilence?.invoke()
            cancelSilence = null
        } else if (cancelSilence == null) {
            cancelSilence = scheduler.after(silenceLimitMs) {
                cancelSilence = null
                endWaitingActions()
                pause()
            }
        }
        if (!sounding) {
            cancelReport?.invoke()
            cancelReport = null
        } else if (cancelReport == null) {
            every()
        }
    }

    private fun every() {
        cancelReport = scheduler.after(REPORT_MS) {
            report()
            send()
            every()
        }
    }

    // --- ending -------------------------------------------------------------------------------

    /** Forget what is to be sent and what is still on its way. */
    private fun drop() {
        round++
        sent = null
        jobs.clear()
        syncJob = null
        rejected = false
        cancelRetry?.invoke()
        cancelRetry = null
        retryMs = 0
        cancelPress?.invoke()
        cancelSkip?.invoke()
        skipDelayMs = 0
    }

    private fun wipeEntries() {
        drop()
        endWaitingActions()
        wanted = false
        current = null
        prepared = null
        nextId = null
        missing.clear()
        sounding = false
        interrupted = false
        cutOff = false
        seekable = true
        cancelRenewal?.invoke()
        engine.stop()
        settle()
    }

    private fun wipe() {
        cancelHold?.invoke()
        holdWaiter?.let { it(false) }
        holdWaiter = null
        holding = false
        wipeEntries()
        owner = null
        ticket = false
        source.ticket(null)
    }

    private fun changed() {
        listener?.invoke()
    }

    companion object {
        const val SILENCE_LIMIT_MS = 10 * 60_000L
        const val REPORT_MS = 60_000L
        const val HOLD_MS = 10_000L
        const val PRESS_MS = 8_000L
        const val LAST_REPORT_MS = 2_000L
        const val RESTART_WITHIN_MS = 3_000L
        const val RETRY_MS = 1_000L
        const val RETRY_MAX_MS = 5_000L
        const val SKIP_MS = 1_000L
        const val SKIP_MAX_MS = 30_000L
        const val RENEW_AHEAD_MS = 30_000L
        const val RENEW_MIN_MS = 1_000L
    }
}
