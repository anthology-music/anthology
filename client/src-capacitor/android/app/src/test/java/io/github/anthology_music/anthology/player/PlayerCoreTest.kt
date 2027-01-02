package io.github.anthology_music.anthology.player

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The engine as a list of what was asked of it. */
internal class FakeEngine : Engine {
    val calls = mutableListOf<String>()
    var prepared: Item? = null
    var loaded: Item? = null
    var awake = false
    override var positionMs = 0L
    override var durationMs: Long? = null

    override fun load(item: Item, positionMs: Long, play: Boolean) {
        this.positionMs = positionMs
        loaded = item
        prepared = null
        calls.add("load ${item.entry} $positionMs $play")
    }

    override fun prepareNext(item: Item?) {
        prepared = item
        calls.add("prepare ${item?.entry}")
    }

    override fun renew(item: Item) {
        calls.add("renew ${item.entry} ${item.url}")
    }

    override fun play() {
        calls.add("play")
    }

    override fun resume() {
        calls.add("resume")
    }

    override fun pause() {
        calls.add("pause")
    }

    override fun seekTo(positionMs: Long) {
        this.positionMs = positionMs
        calls.add("seek $positionMs")
    }

    override fun skipToNext() {
        calls.add("skipToNext")
    }

    override fun reload(positionMs: Long) {
        calls.add("reload $positionMs")
    }

    override fun show(entry: String, track: Track) {
        loaded = null
        prepared = null
        calls.add("show $entry")
    }

    override fun rename(old: String, new: String) {
        calls.add("rename $old $new")
    }

    override fun stop() {
        loaded = null
        prepared = null
        calls.add("stop")
    }

    override fun stayAwake(awake: Boolean) {
        this.awake = awake
    }
}

/** Time that passes when the test says so. */
internal class FakeScheduler : Scheduler {
    private class Task(val at: Long, val run: () -> Unit)

    private var now = 0L
    private val tasks = mutableListOf<Task>()

    override fun now() = now

    override fun after(delayMs: Long, task: () -> Unit): () -> Unit {
        val scheduled = Task(now + delayMs, task)
        tasks.add(scheduled)
        return { tasks.remove(scheduled) }
    }

    fun pass(ms: Long) {
        val end = now + ms
        while (true) {
            val due = tasks.filter { it.at <= end }.minByOrNull { it.at } ?: break
            tasks.remove(due)
            now = due.at
            due.run()
        }
        now = end
    }
}

/** A server whose answers the test gives, one request at a time. */
private class FakeSource : QueueSource {
    val requests = mutableListOf<Progress>()
    private val waiting = mutableListOf<(Reply) -> Unit>()
    var ticket: String? = null

    override fun progress(request: Progress, done: (Reply) -> Unit) {
        requests.add(request)
        waiting.add(done)
    }

    override fun ticket(ticket: String?) {
        this.ticket = ticket
    }

    val open: Int get() = waiting.size

    fun reply(reply: Reply) = waiting.removeAt(0)(reply)
}

private const val HOUR = 3_600_000L
private val OWNER = Owner("https://music.example.org", "account")

private fun entry(id: String, address: Boolean = true, expiresIn: Long = HOUR) = Entry(
    id,
    Track("Title $id", "Artist", "Album", 200_000, Address("/image/$id", HOUR)),
    if (address) Address("/audio/$id", expiresIn) else null,
)

private val CURRENT = setOf(Which.CURRENT, Which.NEXT)
private val NEXT = setOf(Which.NEXT)

class PlayerCoreTest {
    private val engine = FakeEngine()
    private val time = FakeScheduler()
    private val source = FakeSource()
    private val core = PlayerCore(engine, source, time).apply { start(OWNER, "ticket") }

    private fun answer(current: Entry?, next: Entry? = null, positionMs: Long = 0, zone: Boolean = false) =
        source.reply(Reply.Answered(Answer(current, next, positionMs, zone)))

    private fun lose() = source.reply(Reply.NoAnswer)

    private fun request() = source.requests.last()

    /** Entry 1 plays, entry 2 is prepared, nothing is open. */
    private fun playing() {
        core.sync(true)
        answer(entry("1"), entry("2"))
        core.onSounding(true)
        source.requests.clear()
        engine.calls.clear()
    }

    /** What the media player does at the end of a track with a prepared one. */
    private fun advance(at: Long = 200_000) {
        engine.positionMs = 0
        core.onAdvanced(at)
        core.onSounding(true)
    }

    // --- starting and going on --------------------------------------------------------------

    @Test
    fun `sends nothing when it is told who it plays for`() {
        assertEquals(0, source.requests.size)
        assertEquals("ticket", source.ticket)
    }

    @Test
    fun `asks what is current, loads it where the server has it and prepares the next`() {
        core.sync(true)
        assertEquals(Progress(null, 0, 0, true, CURRENT), request())
        answer(entry("1"), entry("2"), positionMs = 5_000)
        assertEquals(listOf("load 1 5000 true", "prepare 2"), engine.calls)
        assertEquals("2", core.snapshot().nextId)
    }

    @Test
    fun `goes on by itself, tells the server and prepares the entry after`() {
        playing()
        advance()
        assertEquals("2", core.currentId)
        assertEquals(Progress("1", 1, 200_000, true, NEXT), request())
        answer(entry("2", address = false), entry("3"))
        assertEquals("3", engine.prepared?.entry)
        assertEquals(listOf("prepare 3"), engine.calls)
    }

    @Test
    fun `knows that it still sounds after a change of track without a gap`() {
        playing()
        // The media player goes on without ever having stopped: it reports nothing.
        engine.positionMs = 0
        core.onAdvanced(200_000)
        answer(entry("2", address = false), entry("3"))
        assertFalse(core.snapshot().waiting)
        assertFalse(engine.awake)
        time.pass(PlayerCore.SILENCE_LIMIT_MS)
        assertTrue(core.wanted)
        assertEquals(0, request().by)
    }

    @Test
    fun `repeats a change of track until it is answered`() {
        playing()
        advance()
        lose()
        time.pass(PlayerCore.RETRY_MS)
        assertEquals(Progress("1", 1, 200_000, true, NEXT), request())
        assertEquals(2, source.requests.size)
        lose()
        core.onNetworkBack()
        assertEquals(3, source.requests.size)
    }

    @Test
    fun `sends several unanswered changes in order and follows the last`() {
        playing()
        advance()
        // The next one could not be prepared without an answer: it ends here.
        core.onSounding(false)
        engine.positionMs = 200_000
        core.onEnded()
        assertEquals(1, source.requests.size)
        lose()
        time.pass(PlayerCore.RETRY_MS)
        answer(entry("2", address = false), entry("3", address = false))
        assertEquals(Progress("2", 1, 200_000, true, NEXT), request())
        answer(entry("3", address = false), entry("4"))
        assertEquals(Progress(null, 0, 200_000, true, CURRENT), request())
        answer(entry("3"), entry("4"))
        assertEquals("3", engine.loaded?.entry)
        assertEquals("4", engine.prepared?.entry)
    }

    @Test
    fun `takes an answer naming the target of a later change as confirmation of all up to there`() {
        playing()
        advance()
        core.onSounding(false)
        engine.positionMs = 200_000
        core.onEnded()
        answer(entry("3", address = false), entry("4"))
        assertEquals(Progress(null, 0, 200_000, true, CURRENT), request())
        assertEquals(2, source.requests.size)
    }

    @Test
    fun `gives up a next that could not be sent within eight seconds`() {
        core.sync(true)
        answer(entry("1"), entry("2", address = false))
        core.pause()
        source.requests.clear()
        core.next()
        time.pass(PlayerCore.PRESS_MS)
        answer(entry("1"), entry("2", address = false))
        assertEquals(0, source.requests.size)
    }

    @Test
    fun `drops its changes and asks once what is current when a request is rejected`() {
        playing()
        advance()
        source.reply(Reply.Rejected)
        assertEquals(1, source.requests.size)
        time.pass(PlayerCore.RETRY_MS)
        assertEquals(Progress(null, 0, 0, true, CURRENT), request())
        answer(entry("2"), entry("3"))
        assertTrue(core.snapshot().ticket)
        assertEquals("3", engine.prepared?.entry)
    }

    @Test
    fun `gives up the ticket when the question after a rejection is rejected too`() {
        playing()
        core.sync(false)
        source.reply(Reply.Rejected)
        time.pass(PlayerCore.RETRY_MS)
        source.reply(Reply.Rejected)
        assertFalse(core.snapshot().ticket)
        assertNull(engine.prepared)
        time.pass(PlayerCore.REPORT_MS)
        assertEquals(2, source.requests.size)
    }

    @Test
    fun `gives up what waits for a first entry after ten minutes`() {
        core.sync(true)
        core.next()
        lose()
        time.pass(PlayerCore.SILENCE_LIMIT_MS)
        assertFalse(core.wanted)
        assertFalse(engine.awake)
        while (source.open > 0) answer(entry("1"), entry("2"))
        assertEquals("load 1 0 false", engine.calls.first { it.startsWith("load") })
        assertFalse("skipToNext" in engine.calls)
    }

    @Test
    fun `gives up what waits for a first entry with a pause, a newer sync and a release`() {
        core.sync(true)
        core.next()
        core.pause()
        core.seek(30_000)
        core.sync(false)
        core.seek(40_000)
        core.release()
        assertFalse(core.wanted)
        while (source.open > 0) answer(entry("1"), entry("2"))
        assertEquals(listOf("load 1 0 false", "prepare 2"), engine.calls.filter { it != "pause" })
    }

    @Test
    fun `drops its changes when the server names an entry they did not lead to`() {
        playing()
        advance()
        answer(entry("7", address = false), entry("8"))
        assertEquals(Progress(null, 0, 0, true, CURRENT), request())
        answer(entry("7"), entry("8"), positionMs = 1_000)
        assertEquals("load 7 1000 true", engine.calls.first())
    }

    @Test
    fun `ignores what an answer asked ahead of a change says about the entry it left`() {
        playing()
        core.sync(false)
        advance()
        answer(entry("1"), entry("2"))
        assertEquals("2", core.currentId)
        assertEquals(1, request().by)
    }

    // --- next, previous, seek ----------------------------------------------------------------

    @Test
    fun `goes to the prepared entry at once for next`() {
        playing()
        core.next()
        assertEquals(listOf("skipToNext"), engine.calls)
        assertEquals(0, source.requests.size)
    }

    @Test
    fun `asks the server for next when nothing is prepared, and changes nothing without an answer`() {
        core.sync(true)
        answer(entry("1"), entry("2", address = false))
        source.requests.clear()
        engine.calls.clear()
        core.next()
        assertEquals(Progress("1", 1, 0, true, CURRENT), request())
        time.pass(PlayerCore.PRESS_MS)
        lose()
        time.pass(PlayerCore.HOLD_MS)
        assertEquals("1", core.currentId)
        assertEquals(1, source.requests.size)
        assertEquals(emptyList<String>(), engine.calls)
    }

    @Test
    fun `goes back one entry only within the first seconds`() {
        playing()
        engine.positionMs = PlayerCore.RESTART_WITHIN_MS
        core.previous()
        assertEquals(Progress("1", -1, 3_000, true, CURRENT), request())
        answer(entry("0"), entry("1"))
        assertEquals("load 0 0 true", engine.calls.first())
        engine.positionMs = PlayerCore.RESTART_WITHIN_MS + 1
        engine.calls.clear()
        core.previous()
        assertEquals("seek 0", engine.calls.first())
    }

    @Test
    fun `goes to the start of the track when previous is not answered`() {
        playing()
        engine.positionMs = 2_000
        core.previous()
        lose()
        assertEquals("seek 0", engine.calls.first())
    }

    @Test
    fun `keeps the report before a seek back past half of the track`() {
        playing()
        engine.positionMs = 150_000
        core.seek(10_000)
        assertEquals(150_000L, request().positionMs)
        answer(entry("1"), entry("2"))
        assertEquals(10_000L, request().positionMs)
    }

    @Test
    fun `replaces a waiting report only by one that is not further back`() {
        playing()
        core.pause()
        engine.positionMs = 40_000
        core.play()
        engine.positionMs = 50_000
        core.pause()
        answer(entry("1"), entry("2"))
        assertEquals(Progress("1", 0, 50_000, false, NEXT), request())
        answer(entry("1"), entry("2"))
        assertEquals(2, source.requests.size)
    }

    @Test
    fun `does not seek while a transcode is written`() {
        playing()
        core.onSeekable(false)
        core.seek(30_000)
        assertEquals(emptyList<String>(), engine.calls)
    }

    @Test
    fun `reports every minute while it plays`() {
        playing()
        engine.positionMs = 60_000
        time.pass(PlayerCore.REPORT_MS)
        assertEquals(Progress("1", 0, 60_000, true, NEXT), request())
    }

    // --- hold and sync -----------------------------------------------------------------------

    @Test
    fun `holds once the last report is answered and then sends nothing for a while`() {
        playing()
        val held = mutableListOf<Boolean>()
        core.hold(held::add)
        assertEquals(emptyList<Boolean>(), held)
        answer(entry("1"), entry("2"))
        assertEquals(listOf(true), held)
        source.requests.clear()
        advance()
        assertEquals(0, source.requests.size)
        time.pass(PlayerCore.HOLD_MS)
        assertEquals(1, source.requests.size)
    }

    @Test
    fun `fails to hold without an answer`() {
        playing()
        val held = mutableListOf<Boolean>()
        core.hold(held::add)
        lose()
        time.pass(PlayerCore.HOLD_MS)
        assertEquals(listOf(false), held)
        advance()
        assertTrue(source.requests.size > 1)
    }

    @Test
    fun `drops the changes since hold and takes over what was chosen`() {
        playing()
        core.hold {}
        answer(entry("1"), entry("2"))
        advance()
        source.requests.clear()
        core.sync(true)
        assertEquals(Progress(null, 0, 0, true, CURRENT), request())
        assertEquals(1, source.requests.size)
        answer(entry("9"), entry("10"))
        assertEquals("9", engine.loaded?.entry)
    }

    @Test
    fun `does not load again what it already holds after sync`() {
        playing()
        core.sync(true)
        answer(entry("1"), entry("2"), positionMs = 9_000)
        assertFalse(engine.calls.any { it.startsWith("load") })
    }

    @Test
    fun `keeps the wish to play when the queue is changed during sync(true)`() {
        core.sync(true)
        core.sync(false)
        assertTrue(core.wanted)
        // What was asked before the change loads nothing; what was asked after it does.
        answer(entry("7"), entry("8"))
        answer(entry("1"), entry("2"))
        assertEquals("load 1 0 true", engine.calls.first { it.startsWith("load") })
        playing()
        core.sync(true)
        core.sync(false)
        assertTrue(core.wanted)
    }

    @Test
    fun `plays the entry that it has loaded paused when the interface then starts it`() {
        // It looked up by itself and found the new queue before the interface knew of it.
        core.sync(false)
        answer(entry("1"), entry("2"))
        assertEquals(listOf("load 1 0 false", "prepare 2"), engine.calls)
        core.sync(true)
        answer(entry("1"), entry("2"))
        assertEquals("resume", engine.calls.last())
        assertEquals(1, engine.calls.count { it.startsWith("load") })
    }

    @Test
    fun `stays paused when a pause follows the start of the entry it has loaded`() {
        core.sync(false)
        answer(entry("1"), entry("2"))
        core.sync(true)
        core.pause()
        while (source.open > 0) answer(entry("1"), entry("2"))
        assertFalse("resume" in engine.calls)
    }

    @Test
    fun `ends a waiting hold, and a granted one, with clear`() {
        playing()
        val held = mutableListOf<Boolean>()
        core.hold(held::add)
        core.clear()
        assertEquals(listOf(false), held)
        time.pass(PlayerCore.HOLD_MS)
        assertEquals(listOf(false), held)
        core.start(OWNER, "ticket")
        core.sync(true)
        answer(entry("1"))
        answer(entry("1"))
        core.hold(held::add)
        while (source.open > 0) answer(entry("1"))
        core.clear()
        while (source.open > 0) answer(entry("1"))
        core.start(OWNER, "ticket")
        source.requests.clear()
        core.sync(true)
        assertEquals(1, source.requests.size)
    }

    @Test
    fun `loads nothing from an answer to what was asked before a sync`() {
        playing()
        engine.positionMs = 60_000
        time.pass(PlayerCore.REPORT_MS)
        core.sync(false)
        answer(entry("7"), entry("8"))
        assertFalse(engine.calls.any { it.startsWith("load") })
        answer(entry("9"), entry("10"))
        assertEquals("9", engine.loaded?.entry)
    }

    @Test
    fun `lets a pause win over an unanswered sync`() {
        core.sync(true)
        core.pause()
        answer(entry("1"), entry("2"))
        assertEquals("load 1 0 false", engine.calls.first { it.startsWith("load") })
    }

    @Test
    fun `carries out an action that arrives during a sync after it, on the loaded entry`() {
        core.sync(false)
        core.next()
        assertEquals(1, source.requests.size)
        answer(entry("1"), entry("2"))
        assertEquals(listOf("load 1 0 false", "prepare 2", "skipToNext"), engine.calls)
    }

    @Test
    fun `loads paused for a command while it holds nothing`() {
        core.seek(30_000)
        assertEquals(Progress(null, 0, 0, false, CURRENT), request())
        answer(entry("1"), entry("2"))
        assertEquals("load 1 0 false", engine.calls.first())
        assertTrue("seek 30000" in engine.calls)
    }

    // --- the queue changed --------------------------------------------------------------------

    @Test
    fun `takes the successor of a removed current entry`() {
        playing()
        core.sync(false)
        answer(entry("2", address = false), entry("3"))
        // It had the successor's address already.
        assertEquals("2", engine.loaded?.entry)
        assertEquals("3", engine.prepared?.entry)
        assertEquals(1, source.requests.size)
    }

    @Test
    fun `asks for the address of an entry it does not hold`() {
        playing()
        core.sync(false)
        answer(entry("5", address = false), entry("6"))
        assertEquals(Progress(null, 0, 0, true, CURRENT), request())
        answer(entry("5"), entry("6"))
        assertEquals("5", engine.loaded?.entry)
    }

    @Test
    fun `replaces the prepared entry when the next one was removed`() {
        playing()
        core.sync(false)
        answer(entry("1"), entry("3"))
        assertEquals("3", engine.prepared?.entry)
    }

    @Test
    fun `ends when nothing is current`() {
        playing()
        core.sync(false)
        answer(null)
        assertNull(core.currentId)
        assertTrue("stop" in engine.calls)
        assertFalse(core.wanted)
    }

    // @scenario playback > Access of the app's player > Zone chosen
    @Test
    fun `ends when the device controls a zone`() {
        playing()
        // The player still reports; the answer says that the device controls a zone.
        time.pass(PlayerCore.REPORT_MS)
        assertEquals(0, request().by)
        answer(null, zone = true)
        assertNull(core.currentId)
        assertEquals(listOf("stop"), engine.calls)
        assertNull(engine.loaded)
        assertNull(engine.prepared)
        assertFalse(core.wanted)
        assertFalse(engine.awake)
        source.requests.clear()
        time.pass(HOUR)
        assertEquals(emptyList<Progress>(), source.requests)
    }

    @Test
    fun `stops at the start of the last entry at the end of the queue`() {
        core.sync(true)
        answer(entry("1"))
        core.onSounding(true)
        engine.calls.clear()
        core.onSounding(false)
        engine.positionMs = 200_000
        core.onEnded()
        answer(entry("1", address = false))
        assertEquals(listOf("pause", "seek 0"), engine.calls)
        assertFalse(core.wanted)
    }

    @Test
    fun `ends the queue also on an entry that cannot be delivered`() {
        core.sync(true)
        answer(entry("1", address = false))
        assertEquals(Progress("1", 1, 0, true, CURRENT), request())
        answer(entry("1", address = false))
        assertFalse(core.wanted)
        assertEquals(setOf("1"), core.snapshot().missing)
        assertEquals("1", core.currentId)
        assertEquals(0, source.open)
    }

    // --- what cannot be played -----------------------------------------------------------------

    @Test
    fun `skips entries without an address, waiting longer each time`() {
        core.sync(true)
        answer(entry("1", address = false), entry("2"))
        assertEquals(Progress("1", 1, 0, true, CURRENT), request())
        answer(entry("2", address = false), entry("3"))
        assertEquals(2, source.requests.size)
        time.pass(PlayerCore.SKIP_MS)
        assertEquals("2", request().entryId)
        answer(entry("3", address = false))
        time.pass(PlayerCore.SKIP_MS)
        assertEquals(3, source.requests.size)
        time.pass(PlayerCore.SKIP_MS)
        assertEquals("3", request().entryId)
    }

    @Test
    fun `stays on an entry that cannot be played while no sound is wanted`() {
        core.sync(false)
        answer(entry("1", address = false), entry("2"))
        assertEquals(1, source.requests.size)
        assertEquals(setOf("1"), core.snapshot().missing)
    }

    @Test
    fun `skips a broken file from where it got to`() {
        playing()
        engine.positionMs = 30_000
        core.onFailure(Failure.SOURCE)
        assertEquals(Progress("1", 1, 30_000, true, CURRENT), request())
    }

    @Test
    fun `loads a file anew once if its load was cut off`() {
        playing()
        engine.positionMs = 3_000
        core.onNetworkTrouble()
        core.onFailure(Failure.SOURCE)
        assertEquals(listOf("reload 3000"), engine.calls)
        core.onFailure(Failure.SOURCE)
        assertEquals(1, request().by)
    }

    // --- addresses ------------------------------------------------------------------------------

    @Test
    fun `asks once for a new address when one is refused`() {
        playing()
        engine.positionMs = 8_000
        core.onFailure(Failure.EXPIRED)
        assertEquals(Progress("1", 0, 8_000, true, CURRENT), request())
        answer(entry("1"), entry("2"))
        assertEquals("load 1 8000 true", engine.calls.first())
        core.onFailure(Failure.EXPIRED)
        assertEquals(1, request().by)
    }

    @Test
    fun `replaces an address before it expires in the middle of a track`() {
        core.sync(true)
        answer(entry("1", expiresIn = 100_000), entry("2"))
        core.onSounding(true)
        engine.calls.clear()
        source.requests.clear()
        time.pass(100_000 - PlayerCore.RENEW_AHEAD_MS)
        while (source.open > 0) answer(entry("1"), entry("2"))
        assertEquals(CURRENT, source.requests.last().addresses)
        assertTrue("renew 1 /audio/1" in engine.calls)
    }

    @Test
    fun `asks for a new address before it plays after a long pause`() {
        playing()
        core.pause()
        core.onSounding(false)
        answer(entry("1"), entry("2"))
        engine.calls.clear()
        time.pass(2 * HOUR)
        source.requests.clear()
        core.play()
        assertEquals(CURRENT, request().addresses)
        assertEquals(emptyList<String>(), engine.calls)
        answer(entry("1"), entry("2"))
        assertEquals(listOf("renew 1 /audio/1", "resume", "prepare 2"), engine.calls)
    }

    @Test
    fun `plays on with a new address after a call without asking to play`() {
        core.sync(true)
        answer(entry("1", expiresIn = 100_000), entry("2"))
        core.onSounding(true)
        core.onInterrupted(true)
        core.onSounding(false)
        engine.calls.clear()
        // Asked for ahead of its end, and answered only after it: the network was gone.
        time.pass(100_000)
        while (source.open > 0) answer(entry("1"), entry("2"))
        assertTrue("resume" in engine.calls)
        assertFalse(engine.calls.any { it == "play" || it.startsWith("load") })
        assertTrue(core.wanted)
    }

    // --- without a network or a ticket --------------------------------------------------------

    @Test
    fun `stays awake for ten minutes of silence and then pauses`() {
        playing()
        core.onNetworkTrouble()
        core.onSounding(false)
        assertTrue(engine.awake)
        assertTrue(core.snapshot().waiting)
        time.pass(PlayerCore.SILENCE_LIMIT_MS - 1)
        assertTrue(core.wanted)
        time.pass(1)
        assertFalse(core.wanted)
        assertFalse(engine.awake)
        assertTrue("pause" in engine.calls)
    }

    // @scenario playback > Playback on this device > Network gone for long
    @Test
    fun `stays paused where it stopped when the network returns too late`() {
        playing()
        engine.positionMs = 90_000
        core.onNetworkTrouble()
        core.onSounding(false)
        time.pass(PlayerCore.SILENCE_LIMIT_MS + 60_000)
        engine.calls.clear()
        core.onNetworkBack()
        while (source.open > 0) answer(entry("1"), entry("2"))
        assertFalse(core.wanted)
        assertEquals(90_000L, core.snapshot().positionMs)
        assertFalse(engine.calls.any { it == "play" || it.startsWith("load") })
    }

    @Test
    fun `does not count the silence of a call`() {
        playing()
        core.onInterrupted(true)
        core.onSounding(false)
        time.pass(PlayerCore.SILENCE_LIMIT_MS)
        assertTrue(core.wanted)
        assertFalse(core.snapshot().waiting)
    }

    @Test
    fun `takes unplugged headphones for a pause of the user`() {
        playing()
        core.onPausedBySystem()
        assertFalse(core.wanted)
        assertFalse(request().playing)
    }

    @Test
    fun `plays on without a ticket to the end of what is loaded and then stops`() {
        playing()
        core.sync(false)
        source.reply(Reply.Refused)
        assertNull(engine.prepared)
        assertFalse(core.snapshot().ticket)
        assertNull(source.ticket)
        assertTrue(core.wanted)
        core.onSounding(false)
        core.onEnded()
        assertFalse(core.wanted)
        assertEquals(1, source.requests.size)
    }

    // @scenario playback > Access of the app's player > A day without the server
    @Test
    fun `loads nothing after a day without the server until the app brings a new ticket`() {
        playing()
        core.pause()
        core.onSounding(false)
        answer(entry("1"), entry("2"))
        // No contact for more than a day.
        time.pass(25 * HOUR)
        source.requests.clear()
        engine.calls.clear()

        // "Play" on the lock screen: the server refuses the ticket, which has ended.
        core.play()
        source.reply(Reply.Refused)
        assertFalse(core.snapshot().ticket)
        core.play()
        time.pass(HOUR)
        assertEquals(1, source.requests.size)
        assertFalse(engine.calls.any { it.startsWith("load") || it.startsWith("renew") || it.startsWith("reload") })
        assertFalse("play" in engine.calls || "resume" in engine.calls)

        core.start(OWNER, "new")
        assertTrue(core.snapshot().ticket)
    }

    @Test
    fun `does not start by itself when the app is opened soon after a refused play`() {
        playing()
        core.pause()
        core.onSounding(false)
        answer(entry("1"), entry("2"))
        time.pass(25 * HOUR)
        core.play()
        source.reply(Reply.Refused)
        assertFalse(core.wanted)
        core.play()
        assertFalse(core.wanted)

        // The user opens the app, which brings a ticket and asks what is current.
        engine.calls.clear()
        core.start(OWNER, "new")
        core.sync(false)
        while (source.open > 0) answer(entry("1"), entry("2"))
        assertFalse(core.wanted)
        assertFalse(engine.calls.any { it == "play" || it == "resume" })

        core.play()
        assertTrue(core.wanted)
        assertTrue("play" in engine.calls)
    }

    @Test
    fun `keeps the wish through a call when the ticket is refused during it`() {
        playing()
        core.onInterrupted(true)
        core.onSounding(false)
        core.sync(false)
        source.reply(Reply.Refused)
        assertTrue(core.wanted)
    }

    @Test
    fun `does not start the music by itself with a new ticket`() {
        playing()
        core.sync(false)
        source.reply(Reply.Refused)
        core.onSounding(false)
        core.onEnded()
        engine.calls.clear()
        core.start(OWNER, "new")
        assertFalse(core.wanted)
        assertTrue(core.snapshot().ticket)
        assertEquals(emptyList<String>(), engine.calls)
    }

    // --- ending ---------------------------------------------------------------------------------

    @Test
    fun `sends a last report and ends everything`() {
        playing()
        var done = 0
        engine.positionMs = 12_000
        core.clear { done++ }
        assertEquals(Progress("1", 0, 12_000, false, emptySet()), request())
        assertNull(core.currentId)
        assertNull(core.snapshot().owner)
        assertNull(source.ticket)
        assertEquals(0, done)
        time.pass(PlayerCore.LAST_REPORT_MS)
        assertEquals(1, done)
    }

    @Test
    fun `ends what plays for another account, and keeps it for the same one`() {
        playing()
        core.start(OWNER, "second")
        assertEquals("1", core.currentId)
        core.start(Owner(OWNER.server, "other"), "third")
        assertNull(core.currentId)
    }

    @Test
    fun `ignores an answer to what was asked before it ended`() {
        core.sync(true)
        core.clear()
        answer(entry("1"), entry("2"))
        assertNull(core.currentId)
    }

    @Test
    fun `tells the interface what it shows`() {
        engine.durationMs = null
        playing()
        time.pass(1_000)
        val snapshot = core.snapshot()
        assertEquals("1", snapshot.entryId)
        assertEquals(200_000L, snapshot.track?.durationMs)
        assertEquals(HOUR - 1_000, snapshot.track?.image?.expiresInMs)
        engine.durationMs = 201_000
        assertEquals(201_000L, core.snapshot().track?.durationMs)
    }
}
