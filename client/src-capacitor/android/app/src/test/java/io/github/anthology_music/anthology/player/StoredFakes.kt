package io.github.anthology_music.anthology.player

internal const val DURATION = 200_000L

/** The track of entry `n` is `t<n>`, its file on the server has this key. */
internal fun key(track: String) = "$track-original"

/**
 * The server's queue of one device, with the rules of its endpoints. Every reply comes on the next
 * turn of the scheduler; it can be offline, lose answers, or hold them back.
 */
internal class FakeServer(private val time: FakeScheduler, count: Int = 5) : RemoteQueue {
    class Row(val id: String, val track: String)

    var rows = (1..count).map { Row("$it", "t$it") }.toMutableList()
    var current: String? = "1"
    var position = 0L
    var generation = "g1"
    var version = 1L
    var zone = false
    private var counted: String? = null
    private var made = 100

    /** The history: play ID and track, one per ID. */
    val plays = linkedMapOf<String, String>()
    val playedAt = mutableMapOf<String, Long>()

    var online = true

    /** Why the ticket is refused, as a reply. */
    var refusal: Reply? = null

    /** The first answer to every request that has not been seen is lost, after it is done. */
    var losing = false
    private val lost = mutableSetOf<String>()

    /** Play IDs that the server refuses for good. */
    val invalid = mutableSetOf<String>()

    /** Tracks that are gone from the library. */
    private val deleted = mutableSetOf<String>()

    /** Replies are kept here until the test delivers them. */
    var holding = false
    val held = mutableListOf<() -> Unit>()

    var pageSize = 2
    var cover: String? = null
    val requests = mutableListOf<Progress>()
    val returns = mutableListOf<Return>()
    var pages = 0
    var ticket: String? = null

    override fun ticket(ticket: String?) {
        this.ticket = ticket
    }

    private fun <T> answer(signature: String, done: (T) -> Unit, nothing: T, work: () -> T) {
        val reply = if (online) work() else nothing
        val dropped = online && losing && lost.add(signature)
        val deliver = { done(if (dropped) nothing else reply) }
        if (holding) held.add(deliver) else time.after(0) { deliver() }
    }

    fun deliver() {
        val waiting = held.toList()
        held.clear()
        waiting.forEach { it() }
        time.pass(0)
    }

    private fun count(positionMs: Long, playId: String?) {
        val id = current ?: return
        if (positionMs < DURATION / 2 || counted == id) return
        counted = id
        val track = rows.first { it.id == id }.track
        plays.putIfAbsent(playId ?: "server-${made++}", track)
    }

    private fun entry(id: String?, asked: Boolean, stored: Map<String, String>): Entry? {
        val row = rows.firstOrNull { it.id == id } ?: return null
        val address = if (asked && stored[row.id] != key(row.track)) {
            Address("https://server/${row.track}", 3_600_000)
        } else {
            null
        }
        return Entry(
            row.id,
            Track("Title ${row.track}", "Artist", "Album", DURATION, null),
            address,
            row.track,
            key(row.track),
        )
    }

    private fun state(asked: Set<Which>, stored: Map<String, String>, gone: Boolean = false): Reply {
        if (zone) return Reply.Answered(Answer(null, null, 0, true, version, entryGone = gone))
        val index = rows.indexOfFirst { it.id == current }
        return Reply.Answered(
            Answer(
                entry(current, Which.CURRENT in asked, stored),
                if (index < 0) null else entry(rows.getOrNull(index + 1)?.id, Which.NEXT in asked, stored),
                position,
                false,
                version,
                entryGone = gone,
            ),
        )
    }

    override fun progress(request: Progress, done: (Reply) -> Unit) {
        requests.add(request)
        val signature = "progress ${request.entryId} ${request.by} ${request.addresses}"
        answer(signature, done, Reply.NoAnswer) {
            refusal ?: run {
                val index = rows.indexOfFirst { it.id == request.entryId }
                if (!zone && request.entryId != null && request.entryId == current) {
                    position = request.positionMs
                    count(request.positionMs, request.playId)
                    val target = if (request.by == 0) null else rows.getOrNull(index + request.by)
                    if (target != null) {
                        current = target.id
                        position = 0
                        counted = null
                    }
                }
                state(request.addresses, request.stored)
            }
        }
    }

    override fun page(from: String?, after: String?, done: (PageReply) -> Unit) {
        pages++
        answer("page $from $after", done, PageReply.NoAnswer) {
            val start = after?.toInt() ?: from?.let { id -> rows.indexOfFirst { it.id == id } } ?: 0
            if (refusal != null) {
                PageReply.NoAnswer
            } else if (start < 0) {
                PageReply.Unknown
            } else {
                val end = minOf(start + pageSize, rows.size)
                PageReply.Got(
                    Page(
                        generation,
                        version,
                        rows.subList(minOf(start, end), end).map {
                            CopyEntry(
                                it.id,
                                it.track,
                                "r-${it.track}",
                                "Title ${it.track}",
                                "Artist",
                                "Album",
                                DURATION,
                                cover,
                            )
                        },
                        if (end < rows.size) "$end" else null,
                    ),
                )
            }
        }
    }

    override fun handBack(back: Return, done: (Reply) -> Unit) {
        returns.add(back)
        val signature = "return ${back.plays.map { it.id }} ${back.at?.entryId} ${back.queue?.current}"
        answer(signature, done, Reply.NoAnswer) {
            refusal ?: if (back.plays.any { it.id in invalid }) {
                Reply.Rejected
            } else {
                back.plays.forEach {
                    if (plays.putIfAbsent(it.id, it.trackId) == null) playedAt[it.id] = it.playedAtMs
                }
                var gone = false
                val at = back.at
                val queue = back.queue
                if (queue != null) {
                    takeOver(queue)
                } else if (at != null && !zone && at.generation == generation) {
                    if (rows.any { it.id == at.entryId }) {
                        if (current != at.entryId) counted = null
                        current = at.entryId
                        position = at.positionMs
                        count(at.positionMs, at.playId)
                    } else {
                        // Removed by the user: the server's queue wins.
                        gone = at.trackId in deleted
                    }
                }
                state(emptySet(), emptyMap(), gone)
            }
        }
    }

    private fun takeOver(queue: QueueBack) {
        zone = false
        val tracks = rows.map { it.track }.toSet()
        val kept = queue.trackIds.withIndex().filter { it.value in tracks }
        rows = kept.map { Row("${made++}", it.value) }.toMutableList()
        val number = kept.indexOfFirst { it.index >= (queue.current ?: 0) }
        current = rows.getOrNull(number)?.id
        position = if (number >= 0 && kept[number].index == queue.current) queue.positionMs else 0
        generation = "g${made++}"
        version++
        counted = null
    }

    /** The track of the server's current entry. */
    val currentTrack: String? get() = rows.firstOrNull { it.id == current }?.track

    /** The user removes an entry at the server. */
    fun remove(entryId: String) {
        val index = rows.indexOfFirst { it.id == entryId }
        rows.removeAt(index)
        if (current == entryId) {
            current = rows.getOrNull(index)?.id
            position = 0
        }
        version++
    }

    fun delete(track: String) {
        deleted.add(track)
        if (currentTrack == track) {
            current = null
            position = 0
        }
        rows.removeAll { it.track == track }
        version++
    }
}

internal class FakeStore : OfflineStore {
    val list = mutableMapOf<String, FileKeys>()
    val files = mutableSetOf<String>()
    val documents = mutableMapOf<String, String>()
    val outbox = mutableListOf<PlayMade>()
    val discarded = mutableListOf<String>()
    override var preferStored = true
    override var changes = 0L

    fun have(vararg tracks: String) = tracks.forEach {
        changes++
        list[it] = FileKeys(null, key(it))
        files.add(key(it))
    }

    override fun keys() = list.toMap()

    override fun file(name: String) = if (name in files) "file:/$name" else null

    override fun discard(name: String) {
        changes++
        discarded.add(name)
        files.remove(name)
    }

    override fun read(document: String) = documents[document]

    override fun write(document: String, text: String) {
        documents[document] = text
    }

    override fun plays() = outbox.toList()

    override fun add(play: PlayMade) {
        outbox.add(play)
    }

    override fun remove(ids: Set<String>) {
        outbox.removeAll { it.id in ids }
    }
}
