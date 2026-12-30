package io.github.anthology_music.anthology.player

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** The engine as a list of what was asked of it. */
private class FakeEngine : Engine {
    val calls = mutableListOf<String>()
    override var positionMs = 0L

    override fun load(item: Item, positionMs: Long, play: Boolean) {
        this.positionMs = positionMs
        calls.add("load ${item.entry} $positionMs $play")
    }

    override fun prepareNext(item: Item?) {
        calls.add("prepareNext ${item?.entry}")
    }

    override fun play() {
        calls.add("play")
    }

    override fun pause() {
        calls.add("pause")
    }

    override fun seekTo(positionMs: Long) {
        calls.add("seek $positionMs")
    }

    override fun skipToNext() {
        calls.add("skipToNext")
    }

    override fun reload(positionMs: Long) {
        calls.add("reload $positionMs")
    }

    override fun stop() {
        calls.add("stop")
    }
}

/** Time that passes when the test says so. */
private class FakeScheduler : Scheduler {
    private data class Task(val at: Long, val run: () -> Unit)

    private var now = 0L
    private val tasks = mutableListOf<Task>()

    override fun after(delayMs: Long, task: () -> Unit): () -> Unit {
        val scheduled = Task(now + delayMs, task)
        tasks.add(scheduled)
        return { tasks.remove(scheduled) }
    }

    fun pass(ms: Long) {
        now += ms
        tasks.filter { it.at <= now }.forEach {
            tasks.remove(it)
            it.run()
        }
    }
}

private fun item(entry: String) =
    Item(entry, "https://music.example.org/$entry", Track("Title $entry", "", "", 200_000, null))

class PlayerCoreTest {
    private val engine = FakeEngine()
    private val time = FakeScheduler()
    private val wanted = mutableListOf<Boolean>()
    private val events = mutableListOf<Pair<String, Map<String, Any?>>>()
    private val core = PlayerCore(engine, time) { wanted.add(it) }.apply {
        listener = { type, data -> events.add(type to data) }
        owner = Owner("https://music.example.org", "account")
    }

    private fun types() = events.map { it.first }

    private fun last() = events.last()

    /** Entry 1 plays, entry 2 is prepared. */
    private fun playing() {
        core.load(item("1"), 10, 0, true)
        core.prepareNext(10, item("2"), 11)
        core.onSounding(true)
        events.clear()
        engine.calls.clear()
    }

    // --- the prepared entry -----------------------------------------------------------------

    @Test
    fun `prepares only behind the entry that is current`() {
        core.load(item("1"), 10, 0, true)
        core.prepareNext(9, item("2"), 11)
        assertNull(core.preparedItem)
        core.prepareNext(10, item("2"), 11)
        assertEquals("2", core.preparedItem?.entry)
    }

    @Test
    fun `drops the prepared entry with a new one, and reports no pause`() {
        playing()
        core.load(item("3"), 12, 5_000, true)
        assertNull(core.preparedItem)
        assertEquals(listOf("load 3 5000 true"), engine.calls)
        assertEquals(emptyList<String>(), types())
    }

    @Test
    fun `goes on to the prepared entry, without a pause and with its change listed`() {
        playing()
        core.onAdvanced(199_000)
        assertEquals("2", core.currentItem?.entry)
        assertEquals(listOf("advanced"), types())
        assertEquals(
            mapOf(
                "generation" to 11L,
                "from" to "1",
                "to" to "2",
                "url" to "https://music.example.org/2",
                "endPositionMs" to 199_000L,
            ),
            last().second,
        )
        assertEquals(listOf(Advance("1", "2", 199_000)), core.snapshot()?.advances)
    }

    @Test
    fun `lists every change until it is acknowledged, also without a listener`() {
        playing()
        core.listener = null
        core.onAdvanced(199_000)
        core.prepareNext(11, item("3"), 12)
        core.onAdvanced(198_000)
        val both = listOf(Advance("1", "2", 199_000), Advance("2", "3", 198_000))
        assertEquals(both, core.snapshot()?.advances)
        assertEquals("3", core.snapshot()?.item?.entry)
        core.acknowledge(both[0])
        assertEquals(both.drop(1), core.snapshot()?.advances)
    }

    @Test
    fun `goes on at once when asked for the prepared entry only`() {
        playing()
        core.goOn("3")
        assertEquals(emptyList<String>(), engine.calls)
        core.goOn("2")
        assertEquals(listOf("skipToNext"), engine.calls)
        // The engine reports the change with the position that was left.
        core.onAdvanced(42_000)
        assertEquals(42_000L, last().second["endPositionMs"])
    }

    @Test
    fun `stays paused when it goes on while paused`() {
        playing()
        core.pause()
        engine.calls.clear()
        core.goOn("2")
        core.onAdvanced(1_000)
        assertEquals(false, core.wanted)
        assertEquals(listOf("skipToNext"), engine.calls)
    }

    @Test
    fun `forgets a prepared entry that cannot be loaded`() {
        playing()
        core.onNextFailed()
        core.goOn("2")
        assertEquals(emptyList<String>(), engine.calls)
    }

    // --- the system's controls --------------------------------------------------------------

    @Test
    fun `reports play and pause of the system's controls without a reason of its own`() {
        playing()
        core.systemPlayWhenReady(false)
        assertEquals("pause", last().first)
        assertNull(last().second["reason"])
        assertEquals(false, core.wanted)
        core.systemPlayWhenReady(true)
        assertEquals("play", last().first)
        assertEquals(true, core.wanted)
    }

    @Test
    fun `gives next to the interface, and goes on itself only without an answer`() {
        playing()
        core.command(Action.NEXT)
        assertEquals("command", last().first)
        assertEquals("next", last().second["action"])
        time.pass(PlayerCore.COMMAND_TIMEOUT_MS)
        assertEquals("commandWithdrawn", last().first)
        assertEquals(listOf("skipToNext"), engine.calls)
    }

    @Test
    fun `no longer goes on by itself for a command that was taken`() {
        playing()
        core.command(Action.NEXT)
        core.commandTaken(last().second["id"] as Long)
        time.pass(PlayerCore.COMMAND_TIMEOUT_MS)
        assertEquals(emptyList<String>(), engine.calls)
        assertEquals(listOf("command"), types())
    }

    @Test
    fun `cancels a command when another one follows`() {
        playing()
        core.command(Action.NEXT)
        time.pass(1_000)
        core.command(Action.PREVIOUS)
        time.pass(PlayerCore.COMMAND_TIMEOUT_MS)
        assertEquals(emptyList<String>(), engine.calls)
    }

    @Test
    fun `does not seek for the system while a transcode is written`() {
        playing()
        core.onSeekable(false)
        core.systemSeek(30_000)
        assertEquals(emptyList<String>(), engine.calls)
        core.onSeekable(true)
        core.systemSeek(30_000)
        assertEquals(listOf("seek 30000"), engine.calls)
    }

    // --- reasons ----------------------------------------------------------------------------

    @Test
    fun `keeps the wish for sound through an interruption only`() {
        playing()
        core.onInterrupted(true)
        assertEquals("interrupted", last().second["reason"])
        assertEquals(true, core.wanted)
        core.onInterrupted(false)
        assertEquals("play", last().first)

        core.onPausedBySystem(PauseReason.UNPLUGGED)
        assertEquals("unplugged", last().second["reason"])
        assertEquals(false, core.wanted)
        core.play()
        core.onPausedBySystem(PauseReason.FOCUS_LOST)
        assertEquals("focus_lost", last().second["reason"])
        assertEquals(false, core.wanted)
    }

    @Test
    fun `tells whoever keeps the web view alive what is wanted`() {
        playing()
        core.pause()
        core.play()
        assertEquals(listOf(true, false, true), wanted)
    }

    // --- without a network ------------------------------------------------------------------

    @Test
    fun `reports a lost network once while it tries again`() {
        playing()
        core.onNetworkTrouble()
        core.onNetworkTrouble()
        assertEquals(listOf("error"), types())
        assertEquals("network", last().second["failure"])
    }

    @Test
    fun `stops wanting sound after ten minutes of silence, and loads again on play`() {
        playing()
        core.onNetworkTrouble()
        core.onBuffering()
        time.pass(PlayerCore.SILENCE_LIMIT_MS - 1)
        assertEquals(true, core.wanted)
        time.pass(1)
        assertEquals("pause", last().first)
        assertNull(last().second["reason"])
        assertEquals(false, core.wanted)

        engine.calls.clear()
        events.clear()
        core.play()
        // The engine prepares again if it gave up; the limit begins anew.
        assertEquals(listOf("play"), engine.calls)
        time.pass(PlayerCore.SILENCE_LIMIT_MS)
        assertEquals("pause", last().first)
    }

    @Test
    fun `does not count the ten minutes while there is sound or the network is back`() {
        playing()
        core.onNetworkTrouble()
        time.pass(PlayerCore.SILENCE_LIMIT_MS)
        assertEquals(true, core.wanted)
        core.onBuffering()
        core.onNetworkBack()
        time.pass(PlayerCore.SILENCE_LIMIT_MS)
        assertEquals(true, core.wanted)
    }

    @Test
    fun `asks once anew for an unfinished stream that ran dry`() {
        playing()
        engine.positionMs = 7_000
        core.onSeekable(false)
        core.onNetworkTrouble()
        core.onBuffering()
        core.onBuffering()
        assertEquals(listOf("reload 7000"), engine.calls)
    }

    @Test
    fun `reports a refused address and a broken file`() {
        playing()
        core.onFailure(Failure.EXPIRED)
        assertEquals("expired", last().second["failure"])
        core.onFailure(Failure.SOURCE)
        core.onFailure(Failure.SOURCE)
        assertEquals("source", last().second["failure"])
    }

    @Test
    fun `loads a file anew before it calls it broken`() {
        playing()
        engine.positionMs = 3_000
        core.onNetworkTrouble()
        events.clear()
        core.onFailure(Failure.SOURCE)
        assertEquals(listOf("reload 3000"), engine.calls)
        assertEquals(emptyList<Pair<String, Map<String, Any?>>>(), events)
        core.onFailure(Failure.SOURCE)
        assertEquals("source", last().second["failure"])
        // After the network failed again, the next failure may come from that again.
        core.onNetworkTrouble()
        core.onFailure(Failure.SOURCE)
        assertEquals(listOf("reload 3000", "reload 3000"), engine.calls)
    }

    // --- ending -----------------------------------------------------------------------------

    @Test
    fun `clear ends everything, also the changes of track and the owner`() {
        playing()
        core.onAdvanced(1)
        core.command(Action.NEXT)
        core.clear()
        assertNull(core.snapshot())
        assertNull(core.currentItem)
        assertEquals(false, core.wanted)
        assertEquals("stop", engine.calls.last())
        core.owner = Owner("https://music.example.org", "account")
        core.load(item("9"), 20, 0, false)
        assertEquals(emptyList<Advance>(), core.snapshot()?.advances)
    }

    @Test
    fun `holds nothing for a new interface before an owner is named`() {
        core.owner = null
        core.load(item("1"), 10, 0, true)
        assertNull(core.snapshot())
    }
}
