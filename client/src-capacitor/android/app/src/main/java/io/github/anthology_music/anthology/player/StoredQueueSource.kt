package io.github.anthology_music.anthology.player

import java.util.UUID

/**
 * The queue from the server or, without one, from the device (design of change android-offline,
 * decision 4). It stands between the core and [remote]. While the server is reached it keeps a
 * copy of the queue and gives stored files instead of streams; without a connection it answers
 * from the copy and the [OfflineStore], counts plays, and hands both back on the return.
 * Without stored files of the account it passes everything through. All calls come from the
 * thread of the core.
 */
class StoredQueueSource(
    private val remote: RemoteQueue,
    private val stores: (Owner) -> OfflineStore?,
    private val scheduler: Scheduler,
    private val wallClock: () -> Long,
    private val newId: () -> String = { UUID.randomUUID().toString() },
) : QueueSource {
    /** A current entry whose track was deleted while it was played without a connection. */
    private class Ghost(val entry: CopyEntry)

    private lateinit var player: SourceListener
    private var owner: Owner? = null

    /** Asked for each time: the folder of the files can be another one, once all were deleted. */
    private val store: OfflineStore? get() = owner?.let(stores)
    private var state = Kept()
    private var copy: QueueCopy? = null

    override var alone = false
        private set(value) {
            if (field == value) return
            field = value
            player.changed()
        }
    override var ticketNeeded = false
        private set(value) {
            if (field == value) return
            field = value
            player.changed()
        }
    private var revoked = false

    /** Raised when what is on its way from the server belongs to something else. */
    private var epoch = 0
    private var ghost: Ghost? = null

    /** The tracks of the entries that the server named last, which the copy may not have yet. */
    private var named = emptyMap<String, String>()

    private var reading = false

    /** The server has made new entries of the device's queue, which is not read anew yet. */
    private var renewing = false

    /** Waiting for that read. */
    private val readers = mutableListOf<() -> Unit>()
    private var readAgain: (() -> Unit)? = null
    private var lastReadAt: Long? = null

    private var returning = false

    /** Counts the changes the user made to the queue of the device. */
    private var edits = 0

    private var rows = emptyList<QueueRow>()
    private var revision = 0L

    /** What [rows] were made of. */
    private var seen: List<Any?> = emptyList()

    /** A return was refused for good: its plays go one by one. */
    private var single = false
    private val reached = mutableListOf<(Boolean) -> Unit>()
    private var cancelProbe: (() -> Unit)? = null

    override fun attach(listener: SourceListener) {
        player = listener
    }

    override val playsStored: Boolean get() = !revoked && active()

    /** There are stored files, or something that happened without the server. */
    private fun active(): Boolean {
        val store = store ?: return false
        return alone || state.moved || store.plays().isNotEmpty() || hasFiles(store)
    }

    private fun hasFiles(store: OfflineStore) = store.keys().values.any { keys ->
        listOfNotNull(keys.wanted, keys.stored).any(store::has)
    }

    // --- who and with what access -----------------------------------------------------------

    override fun owner(owner: Owner?) {
        if (owner == this.owner) return
        this.owner = owner
        epoch++
        stopProbe()
        answerWaiting(false)
        state = Kept.read(store?.read(STATE))
        copy = QueueCopy.read(store?.read(QUEUE))
        ghost = null
        named = emptyMap()
        reading = false
        renewing = false
        answerReaders()
        readAgain?.invoke()
        readAgain = null
        lastReadAt = null
        returning = false
        single = false
        revoked = false
        edits++
        ticketNeeded = false
        alone = false
        // What happened without the server before the process ended is handed back first.
        if (store != null && (state.moved || store!!.plays().isNotEmpty())) goAlone()
    }

    override fun ticket(ticket: String?) {
        remote.ticket(ticket)
        if (ticket == null) return
        revoked = false
        ticketNeeded = false
        if (alone) later { tryReturn() }
    }

    // --- the requests of the core ------------------------------------------------------------

    override fun progress(request: Progress, done: (Reply) -> Unit) {
        if (!playsStored) return remote.progress(request, done)
        if (request.by != 0 && !request.pressed && request.at == request.entryId) {
            state.over = request.entryId
        }
        when {
            request.starved != null -> starve(request, done)
            ghost != null -> haunted(request, done)
            alone -> fromDevice(request, done)
            else -> connected(request, done)
        }
    }

    private fun connected(request: Progress, done: (Reply) -> Unit) {
        val store = store!!
        val prefer = store.preferStored
        val expected = expected(request)
        // Preferred: no address is asked for what is stored, whatever its key.
        val asked = if (prefer) {
            request.addresses.filter { name -> expected[name]?.let(::present) == null }.toSet()
        } else {
            request.addresses
        }
        val stored = if (prefer) {
            emptyMap()
        } else {
            asked.mapNotNull { name ->
                val entry = expected[name] ?: return@mapNotNull null
                present(entry.trackId)?.let { entry.id to it }
            }.toMap()
        }
        val sent = epoch
        remote.progress(request.copy(addresses = asked, stored = stored)) { reply ->
            when {
                sent != epoch -> done(reply)
                reply is Reply.Answered -> answered(request, asked, reply.answer, done)
                else -> failed(request, reply, done)
            }
        }
    }

    private fun failed(request: Progress, reply: Reply, done: (Reply) -> Unit) {
        when (reply) {
            Reply.NoAnswer -> {
                goAlone()
                fromDevice(request, done)
            }

            Reply.InvalidTicket -> {
                ticketNeeded = true
                goAlone()
                fromDevice(request, done)
            }

            Reply.Refused -> {
                revoke()
                done(reply)
            }

            else -> done(reply)
        }
    }

    private fun answered(request: Progress, asked: Set<Which>, answer: Answer, done: (Reply) -> Unit) {
        learned(answer)
        if (answer.zone || answer.current == null) return done(Reply.Answered(answer))
        fun entry(name: Which) = if (name == Which.CURRENT) answer.current else answer.next
        // What was expected to be stored and is not: ask once more, now with addresses.
        val unasked = request.addresses.filter { name ->
            name !in asked && entry(name)?.let { it.address == null && fileFor(it) == null } == true
        }
        if (unasked.isEmpty()) return done(Reply.Answered(completed(answer, request.addresses)))
        val again = request.addresses.filter { name -> entry(name)?.let { fileFor(it) == null } == true }.toSet()
        val sent = epoch
        val ask = request.copy(entryId = null, by = 0, addresses = again, playId = null, pressed = false)
        remote.progress(ask) { reply ->
            when {
                sent != epoch -> done(reply)

                reply is Reply.Answered -> {
                    learned(reply.answer)
                    done(Reply.Answered(completed(reply.answer, request.addresses)))
                }

                else -> failed(request, reply, done)
            }
        }
    }

    /** The stored file that takes the place of the stream of an entry of an answer. */
    private fun fileFor(entry: Entry): String? {
        val trackId = entry.trackId ?: return null
        val store = store ?: return null
        if (store.preferStored) return present(trackId)
        // Only exactly what the server would deliver.
        val key = entry.fileKey ?: return null
        val keys = store.keys()[trackId] ?: return null
        return key.takeIf { (it == keys.wanted || it == keys.stored) && store.file(it) != null }
    }

    private fun completed(answer: Answer, asked: Set<Which>): Answer {
        fun completed(entry: Entry?, name: Which): Entry? {
            if (entry == null || name !in asked) return entry
            return fileFor(entry)?.let { entry.copy(address = fileAddress(it)) } ?: entry
        }
        return answer.copy(
            current = completed(answer.current, Which.CURRENT),
            next = completed(answer.next, Which.NEXT),
        )
    }

    /** The entries that the answer to a request will most likely name. */
    private fun expected(request: Progress): Map<Which, CopyEntry> {
        val entries = copy?.entries ?: return emptyMap()
        val from = request.entryId ?: state.current
        val index = entries.indexOfFirst { it.id == from }
        if (index < 0) return emptyMap()
        val current = index + request.by
        return buildMap {
            entries.getOrNull(current)?.let { put(Which.CURRENT, it) }
            entries.getOrNull(current + 1)?.let { put(Which.NEXT, it) }
        }
    }

    // --- stored files ------------------------------------------------------------------------

    /** The stored file of a track: the wanted one before an older copy. */
    private fun present(trackId: String): String? {
        val store = store ?: return null
        val keys = store.keys()[trackId] ?: return null
        return listOfNotNull(keys.wanted, keys.stored).firstOrNull(store::has)
    }

    private fun present(entry: CopyEntry) = present(entry.trackId)

    private fun fileAddress(name: String) = Address(store!!.file(name)!!, FOREVER_MS, name)

    override fun unreadable(name: String): Boolean {
        val store = store ?: return false
        store.discard(name)
        return true
    }

    // --- without a connection ----------------------------------------------------------------

    private fun fromDevice(request: Progress, done: (Reply) -> Unit) {
        note(request)
        val answer = local(request)
        // Written before it is answered.
        later { done(if (answer == null) Reply.NoAnswer else Reply.Answered(answer)) }
    }

    private fun note(request: Progress) {
        val about = request.entryId
        val playId = request.playId
        if (about != null && playId != null) count(about, playId, request.positionMs)
        if (request.by != 0) {
            state.moved = true
            persist()
        }
    }

    /** The copy's answer; null if there is none and the core has to wait. */
    private fun local(request: Progress): Answer? {
        val kept = copy ?: return null
        val entries = kept.entries
        // The server's queue was replaced: the old copy must not play over the new choice.
        if (state.stale || entries.isEmpty()) return null
        val at = request.at ?: state.current
        val from = request.entryId
        fun index(id: String?) = entries.indexOfFirst { it.id == id }.takeIf { it >= 0 }
        val current = when {
            from != null && request.by != 0 && request.pressed -> {
                val start = index(from) ?: return null
                // None before: the core goes to the start. None at all after: the queue is over.
                storedFrom(entries, start + request.by, request.by)
                    ?: start.takeIf { request.by < 0 || (start == entries.lastIndex && kept.toEnd) }
                    ?: return null
            }

            // The track is over and nothing was prepared.
            from != null && request.by > 0 && at == from -> {
                val start = index(from) ?: return null
                when {
                    start == entries.lastIndex -> start.takeIf { kept.toEnd }
                    present(entries[start + 1]) != null -> start + 1
                    else -> return null
                }
            }

            at == null -> 0

            else -> index(at) ?: return null
        }
        if (current == null) return null
        val position = when {
            request.at != null && entries[current].id == request.at -> request.positionMs
            request.at == null && entries[current].id == state.current -> state.positionMs
            else -> 0
        }
        return deviceAnswer(kept, current, position)
    }

    /** The first stored entry from `index` on, forwards or backwards. */
    private fun storedFrom(entries: List<CopyEntry>, index: Int, by: Int): Int? {
        var found = index
        while (found in entries.indices) {
            if (present(entries[found]) != null) return found
            found += by
        }
        return null
    }

    /** A stored file is named whether its address was asked for or not: it costs nothing. */
    private fun deviceAnswer(kept: QueueCopy, current: Int, positionMs: Long): Answer {
        val entries = kept.entries
        fun entry(index: Int): Entry {
            val found = entries[index]
            val file = present(found)
            val cover = found.cover?.let { store?.file(it) }?.let { Address(it, FOREVER_MS) }
            return Entry(
                found.id,
                Track(found.title, found.artist, found.album, found.durationMs, cover),
                file?.let(::fileAddress),
                found.trackId,
            )
        }
        return Answer(
            entry(current),
            if (current < entries.lastIndex) entry(current + 1) else null,
            positionMs,
            zone = false,
            fromDevice = true,
            openEnd = !kept.toEnd,
        )
    }

    /**
     * Sound is wanted and the network keeps it away: first the stored copy of the same entry,
     * after 15 seconds also the next stored one.
     */
    private fun starve(request: Progress, done: (Reply) -> Unit) {
        val kept = copy.takeUnless { state.stale }
        val entries = kept?.entries
        val index = entries?.indexOfFirst { it.id == request.at } ?: -1
        val over = request.at == state.over
        var target: Int? = null
        if (index >= 0) {
            target = index.takeIf { !over && present(entries!![index]) != null }
            if (target == null && request.starved == Starved.LONG && alone) {
                target = storedFrom(entries!!, index + 1, 1)
            }
        }
        if (target != null) {
            val position = if (target == index) request.positionMs else 0
            val answer = deviceAnswer(kept!!, target, position)
            later { done(Reply.Answered(answer)) }
        } else if (alone) {
            later { done(Reply.NoAnswer) }
        } else {
            // The server may still give a new address; without an answer the device goes on.
            val sent = epoch
            remote.progress(request) { reply ->
                when {
                    sent != epoch -> done(reply)

                    reply is Reply.Answered -> done(Reply.Answered(completed(reply.answer, request.addresses)))

                    reply == Reply.NoAnswer || reply == Reply.InvalidTicket -> {
                        ticketNeeded = ticketNeeded || reply == Reply.InvalidTicket
                        goAlone()
                        starve(request, done)
                    }

                    else -> failed(request, reply, done)
                }
            }
        }
    }

    /**
     * The current track was deleted: until it has ended it stays the current one and the
     * server's current entry is its next; then the server is asked without a skip.
     */
    private fun haunted(request: Progress, done: (Reply) -> Unit) {
        val gone = ghost!!.entry
        val stays = request.by == 0 && (request.at ?: request.entryId) == gone.id
        val asked = when {
            !stays -> request.addresses
            Which.NEXT in request.addresses -> setOf(Which.CURRENT)
            else -> emptySet()
        }
        val ask = request.copy(entryId = null, by = 0, addresses = asked, playId = null, pressed = false)
        val sent = epoch
        remote.progress(ask) { reply ->
            when {
                sent != epoch -> done(reply)

                reply is Reply.Answered -> {
                    if (!stays) ghost = null
                    val answer = completed(reply.answer, asked)
                    if (!stays || answer.zone) {
                        done(Reply.Answered(answer))
                    } else {
                        val track = Track(gone.title, gone.artist, gone.album, gone.durationMs, null)
                        val current = Entry(gone.id, track, null, gone.trackId)
                        done(
                            Reply.Answered(
                                answer.copy(current = current, next = answer.current, positionMs = request.positionMs),
                            ),
                        )
                    }
                }

                // It is not forgotten over a lost answer: the server would cut the track off.
                reply == Reply.NoAnswer || reply == Reply.InvalidTicket -> {
                    ticketNeeded = ticketNeeded || reply == Reply.InvalidTicket
                    goAlone()
                    fromDevice(request) { local ->
                        // The device went on to another entry.
                        if (!stays && local is Reply.Answered) ghost = null
                        done(local)
                    }
                }

                else -> failed(request, reply, done)
            }
        }
    }

    // --- where the core is, and counting -------------------------------------------------------

    override fun current(entryId: String): String? {
        if (!playsStored) return null
        if (state.current != entryId) {
            state.current = entryId
            state.trackId = trackOf(entryId)
            state.playId = newId()
            state.positionMs = 0
            if (alone) state.moved = true
            if (state.over != entryId) state.over = null
            persist()
        }
        return state.playId
    }

    private fun trackOf(entryId: String) = copy?.entries?.firstOrNull { it.id == entryId }?.trackId ?: named[entryId]

    override fun position(entryId: String, positionMs: Long) {
        if (!playsStored || entryId != state.current) return
        state.positionMs = positionMs
        if (alone) state.moved = true
        persist()
        state.playId?.let { count(entryId, it, positionMs) }
    }

    /** A play counts without a connection by the rule of the server, once per ID. */
    private fun count(entryId: String, playId: String, positionMs: Long) {
        val store = store ?: return
        if (!alone || playId in state.counted) return
        val entry = copy?.entries?.firstOrNull { it.id == entryId } ?: return
        if (positionMs < threshold(entry.durationMs)) return
        store.add(PlayMade(playId, entry.trackId, entry.recordingId, wallClock()))
        state.counted.add(playId)
        while (state.counted.size > COUNTED_KEPT) state.counted.removeAt(0)
        persist()
    }

    private fun persist() {
        store?.write(STATE, state.write())
    }

    private fun persistCopy() {
        copy?.let { store?.write(QUEUE, it.write()) }
    }

    // --- the copy of the queue -----------------------------------------------------------------

    override fun replaced() {
        if (!playsStored) return
        epoch++
        reading = false
        renewing = false
        answerReaders()
        returning = false
        lastReadAt = null
        ghost = null
        state.stale = true
        state.moved = false
        state.changed = false
        state.over = null
        persist()
    }

    private fun learned(answer: Answer) {
        if (answer.zone) return
        named = listOfNotNull(answer.current, answer.next)
            .mapNotNull { entry -> entry.trackId?.let { entry.id to it } }
            .toMap()
        val kept = copy
        val version = answer.queueVersion ?: return
        if (kept == null || state.stale || !kept.complete) {
            read(answer.current?.id, soon = true)
        } else if (kept.version != version) {
            read(answer.current?.id, soon = false)
        }
    }

    /** Read the queue anew: at once if there is no usable copy, else at most every ten seconds. */
    private fun read(from: String?, soon: Boolean) {
        if (reading) return
        val wait = lastReadAt?.let { it + READ_EVERY_MS - scheduler.now() } ?: 0
        if (!soon && wait > 0) {
            if (readAgain == null) {
                readAgain = scheduler.after(wait) {
                    readAgain = null
                    read(state.current, soon = true)
                }
            }
            return
        }
        reading = true
        lastReadAt = scheduler.now()
        Reading(from, epoch).page(from, null)
    }

    /** One read: from an entry to the end, then from the start up to it; used page by page. */
    private inner class Reading(private val startedAt: String?, private val asked: Int) {
        private val tail = mutableListOf<CopyEntry>()
        private val head = mutableListOf<CopyEntry>()
        private var generation: String? = null
        private var version = 0L
        private var wrapped = startedAt == null
        private val editsBefore = edits

        fun page(from: String?, after: String?) {
            remote.page(from, after) { reply ->
                if (asked != epoch) return@page
                // The user has changed the queue meanwhile: the copy is the queue now.
                if (editsBefore != edits) {
                    reading = false
                    answerReaders()
                    return@page
                }
                when (reply) {
                    is PageReply.Got -> got(reply.page)

                    PageReply.Unknown -> {
                        reading = false
                        if (from != null) {
                            reading = true
                            Reading(null, asked).page(null, null)
                        } else {
                            answerReaders()
                        }
                    }

                    PageReply.NoAnswer -> {
                        reading = false
                        answerReaders()
                    }
                }
            }
        }

        private fun got(page: Page) {
            if (generation == null) {
                generation = page.generation
                version = page.version
            } else if (generation != page.generation || version != page.version) {
                // Changed in between: start over, at once.
                reading = false
                read(state.current, soon = true)
                return
            }
            var done = false
            if (!wrapped || startedAt == null) {
                tail.addAll(page.entries)
                if (page.next == null) {
                    if (startedAt == null) done = true else wrapped = true
                }
            } else {
                val met = page.entries.indexOfFirst { it.id == tail.firstOrNull()?.id }
                head.addAll(if (met < 0) page.entries else page.entries.take(met))
                done = met >= 0 || page.next == null
            }
            val following = if (done) null else page.next
            // Once the tail has reached the end, only what stands before it can be missing.
            val toEnd = done || (startedAt != null && wrapped)
            // A read that breaks off must not leave less than was known of the same queue.
            val known = copy
            val read = head + tail
            val more = !done && known != null && known.generation == generation && known.version == version &&
                known.entries.mapTo(HashSet()) { it.id }.containsAll(read.map { it.id })
            // After a return the whole queue with the old IDs is better than a part with new ones.
            if (!more && (done || !renewing)) copy = QueueCopy(generation!!, version, read, done, toEnd)
            if (state.stale) {
                state.stale = false
                persist()
            }
            when {
                done -> {
                    reading = false
                    renewing = false
                    persistCopy()
                    player.changed()
                    answerReaders()
                }

                else -> {
                    persistCopy()
                    // Without a next page the end is reached: go on from the start.
                    page(null, following)
                }
            }
        }
    }

    // --- the state "alone" and the return ------------------------------------------------------

    private fun goAlone() {
        if (alone) return
        alone = true
        probe()
    }

    private fun probe() {
        cancelProbe = scheduler.after(PROBE_MS) {
            if (!alone) return@after
            if (player.wanted) tryReturn()
            probe()
        }
    }

    private fun stopProbe() {
        cancelProbe?.invoke()
        cancelProbe = null
    }

    override fun networkLost() {
        if (playsStored) goAlone()
    }

    /** The system reports a network, or the app became visible; also "play". */
    override fun retry() {
        tryReturn()
    }

    override fun reach(done: (Boolean) -> Unit) {
        // A sign-in that has ended hands nothing back: there is nothing to wait for.
        if (!alone || revoked || store == null) return done(true)
        reached.add(done)
        tryReturn()
    }

    private fun answerWaiting(ok: Boolean) {
        val waiting = reached.toList()
        reached.clear()
        waiting.forEach { it(ok) }
    }

    private fun revoke() {
        revoked = true
        edits++
        stopProbe()
    }

    private fun tryReturn() {
        if (!alone || returning || revoked || store == null) return
        returning = true
        sendReturn()
    }

    /** What there is to hand back, as it is now. */
    private data class Mark(val current: String?, val playId: String?, val edits: Int)

    private fun sendReturn() {
        val store = store ?: return
        val plays = store.plays()
        val sent = epoch
        if (plays.isNotEmpty() && (single || plays.size > BATCH)) {
            val batch = plays.take(if (single) 1 else BATCH)
            remote.handBack(Return(wallClock(), batch, null, null)) { reply ->
                if (sent != epoch) return@handBack
                when {
                    reply is Reply.Answered || (single && reply == Reply.Rejected) -> {
                        store.remove(batch.map { it.id }.toSet())
                        sendReturn()
                    }

                    reply == Reply.Rejected -> {
                        single = true
                        sendReturn()
                    }

                    else -> returnFailed(reply)
                }
            }
            return
        }
        val mark = Mark(state.current, state.playId, edits)
        // A deleted track that still plays has no place in the server's queue.
        val tells = state.moved && !state.stale && ghost == null
        val queue = if (tells && state.changed) queueBack() else null
        val at = if (tells && !state.changed) atBack() else null
        remote.handBack(Return(wallClock(), plays, at, queue)) { reply ->
            if (sent != epoch) return@handBack
            when {
                reply is Reply.Answered -> {
                    store.remove(plays.map { it.id }.toSet())
                    returned(reply.answer, mark, at, queue)
                }

                reply == Reply.Rejected && plays.isNotEmpty() -> {
                    single = true
                    sendReturn()
                }

                // A queue refused for good is given up for the server's.
                reply == Reply.Rejected && (at != null || queue != null) -> {
                    state.moved = false
                    state.changed = false
                    persist()
                    sendReturn()
                }

                else -> returnFailed(reply)
            }
        }
    }

    private fun returned(answer: Answer, mark: Mark, at: At?, queue: QueueBack?) {
        val store = store ?: return
        // The core has moved on, or more was played: the return is sent again.
        if (mark != Mark(state.current, state.playId, edits) || store.plays().isNotEmpty()) return sendReturn()
        if (answer.entryGone && at != null) {
            // Its track was deleted: the whole queue is handed over.
            state.changed = true
            persist()
            return sendReturn()
        }
        returning = false
        single = false
        stopProbe()
        state.moved = false
        state.changed = false
        persist()
        // Before it is no longer alone: who sees that finds the new IDs.
        if (queue != null && !answer.zone) takenOver(answer)
        alone = false
        ticketNeeded = false
        learned(answer)
        answerWaiting(true)
        player.askAgain()
        player.changed()
    }

    private fun returnFailed(reply: Reply) {
        returning = false
        if (reply == Reply.InvalidTicket) ticketNeeded = true
        if (reply == Reply.Refused) {
            revoke()
            player.refused()
        }
        answerWaiting(reply == Reply.Refused)
    }

    private fun atBack(): At? {
        val kept = copy ?: return null
        val current = state.current ?: return null
        val trackId = state.trackId ?: trackOf(current) ?: return null
        val position = if (player.currentId == current) player.positionMs else state.positionMs
        return At(kept.generation, current, trackId, position, player.wanted, state.playId)
    }

    private fun queueBack(): QueueBack? {
        val entries = copy?.entries ?: return null
        val index = entries.indexOfFirst { it.id == state.current }.takeIf { it >= 0 }
        val position = if (player.currentId == state.current) player.positionMs else state.positionMs
        return QueueBack(
            entries.map { it.trackId },
            index ?: 0.takeIf { entries.isNotEmpty() },
            position,
            player.wanted,
            state.playId,
        )
    }

    /** The server made new entries of the queue handed over: the core takes their IDs. */
    private fun takenOver(answer: Answer) {
        val kept = copy ?: return
        val index = kept.entries.indexOfFirst { it.id == state.current }
        if (index < 0) return
        val old = kept.entries[index]
        val following = kept.entries.getOrNull(index + 1)
        val renames = mutableMapOf<String, String>()
        val current = answer.current
        if (current != null && current.trackId == old.trackId) {
            renames[old.id] = current.id
            val next = answer.next
            if (following != null && next != null && next.trackId == following.trackId) {
                renames[following.id] = next.id
            }
        } else {
            ghost = Ghost(old)
            if (following != null && current != null && current.trackId == following.trackId) {
                renames[following.id] = current.id
            }
        }
        // Old until it is read anew, but consistent with the core.
        copy = QueueCopy(
            kept.generation,
            OUTDATED,
            kept.entries.map { entry -> renames[entry.id]?.let { entry.copy(id = it) } ?: entry },
            false,
            kept.toEnd,
        )
        renames[state.current]?.let { state.current = it }
        edits++
        reading = false
        renewing = true
        persist()
        persistCopy()
        renames.forEach { (from, to) -> player.rename(from, to) }
    }

    // --- the queue of the device ---------------------------------------------------------------

    override val unsentPlays: Int get() = store?.plays()?.size ?: 0

    override val queueRevision: Long
        get() {
            // Made anew only when something it is made of is another.
            val now = listOf(store, copy, store?.changes, state.stale)
            if (now.size != seen.size || now.indices.any { now[it] !== seen[it] && now[it] != seen[it] }) {
                seen = now
                val found = copy.takeUnless { state.stale }?.entries.orEmpty().map { QueueRow(it, stored(it)) }
                if (found != rows) {
                    rows = found
                    revision++
                }
            }
            return revision
        }

    override fun settledQueue(done: (StoredQueue) -> Unit) {
        if (alone || !renewing) return done(storedQueue())
        var answered = false
        val answer = {
            if (!answered) {
                answered = true
                done(storedQueue())
            }
        }
        readers.add(answer)
        // Not longer than an interface may wait.
        scheduler.after(SETTLE_MS) { answer() }
        read(state.current, soon = true)
    }

    private fun answerReaders() {
        val waiting = readers.toList()
        readers.clear()
        waiting.forEach { it() }
    }

    override fun storedQueue(): StoredQueue {
        val revision = queueRevision
        return StoredQueue(revision, state.current?.takeIf { id -> rows.any { it.entry.id == id } }, rows)
    }

    private fun stored(entry: CopyEntry): Boolean {
        val store = store ?: return false
        val keys = store.keys()[entry.trackId] ?: return false
        return listOfNotNull(keys.wanted, keys.stored).any(store::has)
    }

    override fun edit(edit: QueueEdit, done: (Effect?) -> Unit) {
        if (store == null || revoked) return done(null)
        if (alone) return done(apply(edit))
        // Nothing may have been asked since the connection was lost: ask now.
        val sent = epoch
        remote.progress(Progress(null, 0, 0, false, emptySet())) { reply ->
            when {
                sent != epoch -> done(null)

                alone || reply == Reply.NoAnswer || reply == Reply.InvalidTicket -> {
                    if (reply == Reply.InvalidTicket) ticketNeeded = true
                    goAlone()
                    done(apply(edit))
                }

                else -> {
                    if (reply == Reply.Refused) revoke()
                    done(null)
                }
            }
        }
    }

    private fun apply(edit: QueueEdit): Effect {
        val base = copy.takeUnless { state.stale }
        val entries = base?.entries.orEmpty()
        val index = entries.indexOfFirst { it.id == state.current }.takeIf { it >= 0 }
        val queue = Rows(entries, index, state.positionMs)
        val id = { "local-" + newId() }
        val next = when (edit) {
            is QueueEdit.Start -> OfflineQueue.replaced(edit.tracks, edit.start, id)

            is QueueEdit.Insert -> {
                if (edit.tracks.isEmpty()) return Effect.NOTHING
                OfflineQueue.inserted(queue, edit.next, edit.tracks, id)
            }

            is QueueEdit.Play -> {
                val found = entries.indexOfFirst { it.id == edit.id }
                if (found < 0) return Effect.NOTHING
                Rows(entries, found, 0)
            }

            is QueueEdit.Remove -> {
                if (entries.none { it.id == edit.id }) return Effect.NOTHING
                OfflineQueue.removed(queue, edit.id)
            }
        }
        val current = next.current?.let { next.entries[it] }
        val chosen = edit is QueueEdit.Start || edit is QueueEdit.Play
        val another = chosen || current?.id != state.current
        edits++
        ghost = null
        reading = false
        copy = QueueCopy(base?.generation ?: LOCAL, base?.version ?: OUTDATED, next.entries, true, true)
        state.stale = false
        state.moved = true
        // A choice among the entries hands over the place only.
        if (edit !is QueueEdit.Play) state.changed = true
        if (another) {
            state.current = current?.id
            state.trackId = current?.trackId
            state.playId = current?.let { newId() }
            state.positionMs = 0
            state.over = null
        }
        persist()
        persistCopy()
        return when {
            current == null -> Effect.EMPTY
            chosen -> Effect.PLAY
            another -> Effect.RELOAD
            else -> Effect.FOLLOW
        }
    }

    private fun later(task: () -> Unit) {
        scheduler.after(0) { task() }
    }

    companion object {
        const val PROBE_MS = 15_000L
        const val SETTLE_MS = 10_000L
        const val READ_EVERY_MS = 10_000L
        const val BATCH = 500

        /** A stored file has no end of its own: long enough, and no overflow. */
        const val FOREVER_MS = 100L * 365 * 24 * 60 * 60 * 1000

        /** A version that no queue of the server has. */
        private const val OUTDATED = -1L

        /** The generation of a queue that was made on the device. */
        private const val LOCAL = "local"
        private const val COUNTED_KEPT = 50
        private const val STATE = "state"
        private const val QUEUE = "queue"
    }
}
