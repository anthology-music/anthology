package io.github.anthology_music.anthology.player

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

internal val STORED_OWNER = Owner("https://music.example.org", "account")
private const val WALL = 1_800_000_000_000L
private val BOTH = setOf(Which.CURRENT, Which.NEXT)
private val NEXT = setOf(Which.NEXT)

/** The core and the source of the queue together, as the app runs them. */
internal class StoredApp(val server: FakeServer, val store: FakeStore, val time: FakeScheduler) {
    val engine = FakeEngine()
    private var ids = 0
    val source = StoredQueueSource(server, { store }, time, { WALL + time.now() }) { "play-${++ids}-${hashCode()}" }
    val core = PlayerCore(engine, source, time)

    fun run(ms: Long = 0) = time.pass(ms)

    val loaded: String? get() = engine.loaded?.url
    val prepared: String? get() = engine.prepared?.url
    val currentId: String? get() = core.currentId

    /** The interface started the server's queue. */
    fun open() {
        core.start(STORED_OWNER, "ticket")
        core.sync(true)
        run()
        sound()
    }

    fun sound() {
        core.onSounding(true)
        run()
    }

    fun at(positionMs: Long) {
        engine.positionMs = positionMs
    }

    /** The media player goes on to the prepared entry at the end of the current one. */
    fun advance() {
        val next = engine.prepared!!
        engine.loaded = next
        engine.prepared = null
        engine.positionMs = 0
        core.onAdvanced(DURATION)
        run()
    }

    /** The current entry is over and nothing is prepared. */
    fun end() {
        at(DURATION)
        core.onSounding(false)
        core.onEnded()
        run()
    }

    /** The stream stops for lack of the network. */
    fun starve(positionMs: Long = engine.positionMs) {
        at(positionMs)
        core.onSounding(false)
        core.onNetworkTrouble()
        run()
    }

    fun lose() {
        server.online = false
    }

    fun back() {
        server.online = true
        source.retry()
        run()
    }

    fun next() {
        core.next()
        run()
    }

    fun previous() {
        at(0)
        core.previous()
        run()
    }
}

internal fun storedApp(stored: List<String> = listOf("t1", "t2", "t3", "t4", "t5"), count: Int = 5): StoredApp {
    val time = FakeScheduler()
    val store = FakeStore()
    store.have(*stored.toTypedArray())
    return StoredApp(FakeServer(time, count), store, time)
}

internal fun fileOf(track: String) = "file:/${key(track)}"

internal fun streamOf(track: String) = "https://server/$track"

class StoredQueueSourceTest {
    // --- without stored files ----------------------------------------------------------------

    @Test
    fun `sends the requests of before and reads no queue without stored files`() {
        val app = storedApp(stored = emptyList())
        app.open()
        app.at(150_000)
        app.advance()
        assertEquals(
            listOf(
                Progress(null, 0, 0, true, BOTH),
                Progress("1", 1, DURATION, true, NEXT),
            ),
            app.server.requests,
        )
        assertEquals(0, app.server.pages)
        assertTrue(app.store.documents.isEmpty())
        app.lose()
        app.run(PlayerCore.REPORT_MS)
        assertFalse(app.core.snapshot().alone)
    }

    // --- connected ---------------------------------------------------------------------------

    @Test
    fun `plays stored copies and streams the others, asking no address for the stored`() {
        val app = storedApp(stored = listOf("t1", "t3"))
        app.open()
        assertEquals(fileOf("t1"), app.loaded)
        assertEquals(streamOf("t2"), app.prepared)
        app.advance()
        assertEquals(fileOf("t3"), app.prepared)
        assertTrue(app.server.requests.last().addresses.isEmpty())
        assertTrue(app.server.pages > 1)
    }

    @Test
    fun `asks once more for an entry that it wrongly took to be stored`() {
        val app = storedApp(stored = listOf("t1", "t2", "t3"))
        app.open()
        // The server's queue changed: the entry after the next one is another now.
        app.server.rows[2] = FakeServer.Row("30", "t9")
        app.server.version++
        app.advance()
        assertEquals("30", app.core.snapshot().nextId)
        assertEquals(streamOf("t9"), app.prepared)
    }

    @Test
    fun `takes only the file that the server names when stored music is not preferred`() {
        val app = storedApp(stored = listOf("t1", "t2"))
        app.store.preferStored = false
        app.store.list["t2"] = FileKeys("t2-128", null)
        app.store.files.add("t2-128")
        app.open()
        assertEquals(fileOf("t1"), app.loaded)
        assertEquals(streamOf("t2"), app.prepared)
        assertEquals(key("t1"), app.server.requests.last().stored["1"] ?: key("t1"))
    }

    @Test
    fun `names the files it has when stored music is not preferred`() {
        val app = storedApp()
        app.store.preferStored = false
        app.open()
        app.advance()
        assertEquals(mapOf("3" to key("t3")), app.server.requests.last().stored)
        assertEquals(fileOf("t3"), app.prepared)
    }

    // --- the connection is lost ---------------------------------------------------------------

    @Test
    fun `keeps a prepared stream and goes into it when it holds enough`() {
        val app = storedApp(stored = listOf("t1", "t3"))
        app.open()
        app.lose()
        app.run(PlayerCore.REPORT_MS)
        assertTrue(app.core.snapshot().alone)
        assertEquals(streamOf("t2"), app.prepared)
        app.advance()
        assertEquals("2", app.currentId)
        assertEquals(streamOf("t2"), app.loaded)
        assertEquals(fileOf("t3"), app.prepared)
    }

    @Test
    fun `goes on with a stored next track when the connection is lost while the current one plays`() {
        val app = storedApp(stored = listOf("t2", "t3"))
        app.open()
        assertEquals(streamOf("t1"), app.loaded)
        app.lose()
        app.run(PlayerCore.REPORT_MS)
        // The current one sounds from its buffer: nothing is done with it.
        assertEquals("1", app.currentId)
        assertEquals(streamOf("t1"), app.loaded)
        assertEquals(fileOf("t2"), app.prepared)
        app.advance()
        assertEquals(fileOf("t3"), app.prepared)
    }

    @Test
    fun `names the stored cover of a track that it answers for`() {
        val app = storedApp()
        app.server.cover = "cover-1"
        app.store.files.add("cover-1")
        app.open()
        app.lose()
        app.run(PlayerCore.REPORT_MS)
        app.next()
        assertEquals("file:/cover-1", app.core.snapshot().track?.image?.url)
    }

    @Test
    fun `starts the stored next track when the connection is lost after the end`() {
        val app = storedApp(stored = listOf("t5"))
        app.open()
        // The copy of the second one arrived after its stream was prepared, which then failed.
        app.store.have("t2")
        app.core.onNextFailed()
        app.engine.prepared = null
        app.lose()
        app.end()
        app.run()
        assertEquals("2", app.currentId)
        assertEquals(fileOf("t2"), app.loaded)
    }

    // @scenario offline > Playing without a connection > Stream runs dry
    @Test
    fun `goes on in the stored copy of a starving track at the same position`() {
        val app = storedApp()
        app.store.preferStored = false
        app.store.list["t1"] = FileKeys("t1-128", null)
        app.store.files.add("t1-128")
        app.open()
        assertEquals(streamOf("t1"), app.loaded)
        app.lose()
        app.starve(40_000)
        assertEquals("file:/t1-128", app.loaded)
        assertEquals("load 1 40000 true", app.engine.calls.last { it.startsWith("load") })
    }

    @Test
    fun `waits fifteen seconds before it leaves a track that it cannot load`() {
        val app = storedApp(stored = listOf("t3"))
        app.open()
        app.lose()
        app.run(PlayerCore.REPORT_MS)
        app.starve()
        app.run(PlayerCore.STARVE_MS - 1)
        assertEquals("1", app.currentId)
        app.run(1)
        assertEquals("3", app.currentId)
        assertEquals(fileOf("t3"), app.loaded)
        // The queue stays whole.
        app.back()
        assertEquals(listOf("1", "2", "3", "4", "5"), app.server.rows.map { it.id })
    }

    // @scenario offline > Playing without a connection > Short gap before a track that is not stored
    @Test
    fun `plays the track that is not stored when the network returns within the fifteen seconds`() {
        val app = storedApp(stored = listOf("t1", "t3"))
        app.open()
        app.engine.prepared = null
        app.core.onNextFailed()
        app.lose()
        app.end()
        app.run(PlayerCore.STARVE_MS - 2_000)
        assertEquals("1", app.currentId)
        app.server.online = true
        app.core.onNetworkBack()
        app.run()
        app.run(PlayerCore.RETRY_MAX_MS)
        assertEquals("2", app.currentId)
        assertEquals(streamOf("t2"), app.loaded)
    }

    // @scenario offline > Playing without a connection > Next pressed without a connection
    @Test
    fun `leads to the next stored entry at once for next, also during the wait`() {
        val app = storedApp(stored = listOf("t1", "t4"))
        app.open()
        app.lose()
        app.run(PlayerCore.REPORT_MS)
        assertEquals(streamOf("t2"), app.prepared)
        app.next()
        // Never into a prepared stream.
        assertFalse("skipToNext" in app.engine.calls)
        assertEquals("4", app.currentId)
        assertEquals(fileOf("t4"), app.loaded)
    }

    @Test
    fun `takes next ahead of the change that waits at the end of a track`() {
        val app = storedApp(stored = listOf("t1", "t3"))
        app.open()
        app.engine.prepared = null
        app.core.onNextFailed()
        app.lose()
        app.end()
        assertEquals("1", app.currentId)
        app.next()
        assertEquals("3", app.currentId)
    }

    // @scenario offline > Playing without a connection > Back to a skipped track
    @Test
    fun `goes back to the stored entry before while alone, and to a passed one once connected`() {
        val app = storedApp(stored = listOf("t1", "t3"))
        app.open()
        app.lose()
        app.run(PlayerCore.REPORT_MS)
        app.next()
        assertEquals("3", app.currentId)
        app.previous()
        assertEquals("1", app.currentId)
        app.next()
        app.sound()
        app.back()
        app.previous()
        app.run()
        assertEquals("2", app.currentId)
        assertEquals(streamOf("t2"), app.loaded)
        assertTrue(app.core.snapshot().missing.isEmpty())
    }

    @Test
    fun `stops at the end of the queue`() {
        val app = storedApp(count = 2)
        app.open()
        app.lose()
        app.run(PlayerCore.REPORT_MS)
        app.advance()
        app.sound()
        app.end()
        assertFalse(app.core.wanted)
        assertEquals("2", app.currentId)
        app.next()
        assertEquals("2", app.currentId)
    }

    // @scenario offline > Playing without a connection > Nothing stored follows
    @Test
    fun `waits ten minutes when only tracks follow that are not stored, and goes on by itself`() {
        val app = storedApp(stored = listOf("t1"))
        app.open()
        app.engine.prepared = null
        app.core.onNextFailed()
        app.lose()
        app.end()
        app.run(9 * 60_000)
        assertTrue(app.core.wanted)
        assertEquals("1", app.currentId)
        app.server.online = true
        app.run(StoredQueueSource.PROBE_MS + PlayerCore.RETRY_MAX_MS)
        assertEquals("2", app.currentId)
        assertEquals(streamOf("t2"), app.loaded)
        assertTrue(app.core.wanted)
    }

    @Test
    fun `stops waiting after ten minutes`() {
        val app = storedApp(stored = listOf("t1"))
        app.open()
        app.engine.prepared = null
        app.core.onNextFailed()
        app.lose()
        app.end()
        app.run(PlayerCore.SILENCE_LIMIT_MS)
        assertFalse(app.core.wanted)
    }

    @Test
    fun `names something else for a stored file that cannot be read`() {
        val app = storedApp()
        app.open()
        app.lose()
        app.run(PlayerCore.REPORT_MS)
        app.core.onFailure(Failure.SOURCE)
        app.run()
        assertEquals(listOf(key("t1")), app.store.discarded)
        assertEquals("2", app.currentId)
        assertTrue(app.core.snapshot().missing.isEmpty())
    }

    // --- counting and the return --------------------------------------------------------------

    @Test
    fun `counts what is played without a connection and hands it back with the times`() {
        val app = storedApp()
        app.open()
        app.lose()
        app.run(PlayerCore.REPORT_MS)
        repeat(3) {
            app.run(1_000)
            app.advance()
        }
        assertEquals(listOf("t1", "t2", "t3"), app.store.outbox.map { it.trackId })
        val times = app.store.outbox.map { it.playedAtMs }
        assertEquals(times.sorted().distinct(), times)
        app.at(30_000)
        app.back()
        assertFalse(app.core.snapshot().alone)
        assertTrue(app.store.outbox.isEmpty())
        assertEquals(listOf("t1", "t2", "t3"), app.server.plays.values.toList())
        assertEquals("4", app.server.current)
        assertEquals(30_000L, app.server.position)
        // The music plays on: nothing was loaded anew.
        assertEquals(fileOf("t4"), app.loaded)
        assertEquals(1, app.engine.calls.count { it.startsWith("load") })
    }

    @Test
    fun `leaves the server's queue when nothing was played`() {
        val app = storedApp()
        app.open()
        app.core.pause()
        app.run()
        app.source.networkLost()
        app.back()
        assertNull(app.server.returns.single().at)
        assertNull(app.server.returns.single().queue)
    }

    // @scenario offline > Plays and favorites without a connection > Play counted before the loss
    @Test
    fun `counts a play once that the server counted and whose answer was lost`() {
        val app = storedApp()
        app.open()
        app.server.losing = true
        app.at(150_000)
        app.core.pause()
        app.run()
        assertEquals(1, app.server.plays.size)
        assertEquals(1, app.store.outbox.size)
        app.back()
        // The first answer to the return is lost too.
        app.back()
        assertEquals(1, app.server.plays.size)
        assertTrue(app.store.outbox.isEmpty())
    }

    // @scenario offline > Plays and favorites without a connection > Track played across the return
    @Test
    fun `counts a track played across the return once`() {
        val app = storedApp()
        app.open()
        app.lose()
        app.at(120_000)
        app.core.pause()
        app.run()
        assertEquals(1, app.store.outbox.size)
        app.core.play()
        app.run()
        app.sound()
        app.back()
        app.at(190_000)
        app.run(PlayerCore.REPORT_MS)
        assertEquals(1, app.server.plays.size)
    }

    // @scenario offline > Plays and favorites without a connection > Gap while streaming on the phone
    @Test
    fun `counts a streamed track once, at its time, when it ends without a connection`() {
        val app = storedApp(stored = listOf("t5"))
        app.open()
        assertEquals(streamOf("t1"), app.loaded)
        app.at(40_000)
        app.lose()
        app.run(PlayerCore.REPORT_MS)
        // The rest of it was loaded.
        app.at(150_000)
        app.core.pause()
        app.run()
        val play = app.store.outbox.single()
        assertEquals("t1", play.trackId)
        app.run(60 * 60_000L)
        app.back()
        assertEquals(listOf("t1"), app.server.plays.values.toList())
        assertEquals(listOf(play.playedAtMs), app.server.playedAt.values.toList())
        assertTrue(app.store.outbox.isEmpty())
    }

    // @scenario offline > Plays and favorites without a connection > Answer lost
    @Test
    fun `plays on with every first answer lost, and the server has each play once`() {
        val app = storedApp()
        app.server.losing = true
        app.open()
        app.run(PlayerCore.REPORT_MS)
        app.sound()
        repeat(4) {
            // Long enough for the retries after each lost answer.
            app.run(5 * 60_000)
            app.at(DURATION)
            app.advance()
            app.sound()
        }
        app.at(150_000)
        app.core.pause()
        // Paused nothing probes: the app becomes visible a few times.
        repeat(5) {
            app.run(PlayerCore.REPORT_MS)
            app.back()
        }
        app.run(PlayerCore.REPORT_MS)
        assertFalse(app.core.snapshot().alone)
        assertEquals("5", app.currentId)
        assertEquals("5", app.server.current)
        assertEquals(150_000L, app.server.position)
        assertTrue(app.store.outbox.isEmpty())
        assertEquals(listOf("t1", "t2", "t3", "t4", "t5"), app.server.plays.values.toList())
    }

    @Test
    fun `sends the return again when the core moved on meanwhile`() {
        val app = storedApp()
        app.open()
        app.lose()
        app.run(PlayerCore.REPORT_MS)
        app.advance()
        app.sound()
        app.server.online = true
        app.server.holding = true
        app.source.retry()
        app.run()
        assertEquals("2", app.server.returns.single().at?.entryId)
        // The answer is on its way while the next track starts, answered by the device.
        app.advance()
        assertEquals("3", app.currentId)
        assertEquals(fileOf("t4"), app.prepared)
        app.server.holding = false
        app.server.deliver()
        assertEquals("3", app.server.returns.last().at?.entryId)
        assertEquals("3", app.server.current)
        assertFalse(app.core.snapshot().alone)
    }

    @Test
    fun `sends more than five hundred plays ahead and drops only one that is refused`() {
        val app = storedApp()
        app.open()
        app.lose()
        app.run(PlayerCore.REPORT_MS)
        repeat(1_002) { app.store.outbox.add(PlayMade("old-$it", "t1", "r-t1", WALL)) }
        app.server.invalid.add("old-700")
        app.back()
        assertEquals(1_001, app.server.plays.size)
        assertTrue(app.store.outbox.isEmpty())
        assertTrue(app.server.returns.all { it.plays.size <= 500 })
        assertFalse(app.core.snapshot().alone)
    }

    @Test
    fun `plays a deleted current track to its end and then the next one`() {
        val app = storedApp()
        app.open()
        app.lose()
        app.run(PlayerCore.REPORT_MS)
        app.advance()
        app.sound()
        app.server.delete("t2")
        app.at(50_000)
        app.back()
        assertEquals(2, app.server.returns.size)
        assertEquals(listOf("t1", "t2", "t3", "t4", "t5"), app.server.returns.last().queue?.trackIds)
        assertEquals("2", app.currentId)
        assertEquals(fileOf("t2"), app.loaded)
        assertEquals("t3", app.server.currentTrack)
        assertEquals(app.server.current, app.core.snapshot().nextId)
        app.run(PlayerCore.REPORT_MS)
        assertEquals("2", app.currentId)
        app.advance()
        assertEquals(app.server.current, app.currentId)
        assertEquals("t3", app.server.currentTrack)
        assertEquals(fileOf("t3"), app.loaded)
    }

    @Test
    fun `leaves out what the user removed when that report was lost`() {
        val app = storedApp()
        app.open()
        // The user removes the current entry; the answer to the app's sync does not come.
        app.server.remove("1")
        app.server.losing = true
        app.lose()
        app.core.sync(false)
        app.run()
        app.at(150_000)
        app.core.pause()
        app.run()
        app.server.online = true
        // The first answers to the returns and to the question after them are lost too, and
        // paused nothing probes: the app becomes visible a few times.
        repeat(5) { app.back() }
        assertEquals(listOf("2", "3", "4", "5"), app.server.rows.map { it.id })
        assertTrue(app.server.returns.all { it.queue == null })
        assertEquals(listOf("t1"), app.server.plays.values.toList())
        assertEquals("2", app.currentId)
    }

    @Test
    fun `hands the queue over for a deleted track also when answers are lost`() {
        val app = storedApp()
        app.open()
        app.lose()
        app.run(PlayerCore.REPORT_MS)
        app.advance()
        app.sound()
        app.server.delete("t2")
        app.server.losing = true
        app.server.online = true
        repeat(5) { app.back() }
        assertTrue(app.server.returns.any { it.queue != null })
        assertFalse(app.source.alone)
        assertEquals("t3", app.server.currentTrack)
        app.run(PlayerCore.REPORT_MS)
        app.back()
        // The deleted track plays on to its end.
        assertEquals("2", app.currentId)
        assertEquals(fileOf("t2"), app.loaded)
        app.advance()
        app.run(PlayerCore.REPORT_MS)
        assertEquals("t3", app.server.currentTrack)
        assertEquals(app.server.current, app.currentId)
        assertEquals(fileOf("t3"), app.loaded)
    }

    @Test
    fun `holds at once while alone when the sign-in has ended`() {
        val app = storedApp()
        app.open()
        app.lose()
        app.run(PlayerCore.REPORT_MS)
        app.server.online = true
        app.server.refusal = Reply.Refused
        val waiting = mutableListOf<Boolean>()
        app.core.hold(waiting::add)
        app.run()
        // The return is refused while it waits, and afterwards there is nothing to wait for.
        val later = mutableListOf<Boolean>()
        app.core.hold(later::add)
        app.run()
        assertEquals(listOf(true) to listOf(true), waiting to later)
    }

    @Test
    fun `takes the new entry IDs of a queue handed back without touching the audio`() {
        val app = storedApp()
        app.open()
        app.lose()
        app.run(PlayerCore.REPORT_MS)
        app.advance()
        app.sound()
        app.at(30_000)
        app.core.pause()
        app.run()
        // As the app's own queue operations will mark it.
        val state = app.store.documents.getValue("state")
        app.store.documents["state"] = state.replace("\"changed\":false", "\"changed\":true")
        val second = StoredApp(app.server, app.store, app.time)
        second.core.start(STORED_OWNER, "ticket")
        second.core.sync(false)
        second.run()
        assertEquals("2", second.currentId)
        second.server.online = true
        second.back()
        assertEquals(listOf("t1", "t2", "t3", "t4", "t5"), second.server.returns.last().queue?.trackIds)
        assertEquals(30_000L, second.server.position)
        assertEquals(second.server.current, second.currentId)
        assertTrue("rename 2 ${second.server.current}" in second.engine.calls)
        assertEquals(fileOf("t2"), second.loaded)
        assertEquals(1, second.engine.calls.count { it.startsWith("load") })
    }

    @Test
    fun `leaves a queue that was replaced meanwhile to the server and adds the plays`() {
        val app = storedApp()
        app.open()
        app.lose()
        app.at(150_000)
        app.core.pause()
        app.run()
        app.server.generation = "g2"
        app.server.current = "4"
        app.back()
        assertEquals("4", app.server.current)
        assertEquals(listOf("t1"), app.server.plays.values.toList())
        assertEquals("4", app.currentId)
    }

    @Test
    fun `ends when the device controls a zone, and lets go of it with its own queue`() {
        val app = storedApp()
        app.open()
        app.lose()
        app.at(150_000)
        app.core.pause()
        app.run()
        app.server.zone = true
        app.back()
        assertEquals(listOf("t1"), app.server.plays.values.toList())
        assertNull(app.currentId)
    }

    // --- hold and sync --------------------------------------------------------------------------

    @Test
    fun `holds while alone only once the return has arrived`() {
        val app = storedApp()
        app.open()
        app.lose()
        app.run(PlayerCore.REPORT_MS)
        app.advance()
        val held = mutableListOf<Boolean>()
        app.core.hold(held::add)
        app.run()
        assertEquals(listOf(false), held)
        app.server.online = true
        app.core.hold(held::add)
        app.run()
        assertEquals(listOf(false, true), held)
        assertEquals("2", app.server.current)
        app.core.sync(true)
        app.run()
        assertFalse(app.core.snapshot().alone)
    }

    @Test
    fun `holds with nothing held only once the server is reached`() {
        val app = storedApp()
        app.lose()
        app.core.start(STORED_OWNER, "ticket")
        app.source.networkLost()
        val held = mutableListOf<Boolean>()
        app.core.hold(held::add)
        app.run()
        assertEquals(listOf(false), held)
        app.server.online = true
        app.core.hold(held::add)
        app.run()
        assertEquals(listOf(false, true), held)
    }

    @Test
    fun `never plays an old copy over what was started just before the connection was lost`() {
        val app = storedApp()
        app.open()
        // The interface started another album; the answer to its sync does not come.
        app.server.rows = (11..13).map { FakeServer.Row("$it", "t$it") }.toMutableList()
        app.server.current = "11"
        app.server.generation = "g2"
        app.server.version++
        app.lose()
        app.core.sync(true)
        app.run()
        assertTrue(app.core.snapshot().alone)
        app.end()
        app.run(PlayerCore.STARVE_MS * 2)
        app.next()
        assertEquals("1", app.currentId)
        assertEquals(1, app.engine.calls.count { it.startsWith("load") })
        app.server.online = true
        app.back()
        app.run(PlayerCore.RETRY_MAX_MS)
        assertEquals("11", app.currentId)
        assertEquals("11", app.server.current)
    }

    // --- after the end of the process -------------------------------------------------------------

    @Test
    fun `shows the track at its position, paused, after a restart without a connection`() {
        val first = storedApp()
        first.open()
        first.lose()
        first.run(PlayerCore.REPORT_MS)
        first.advance()
        first.sound()
        first.at(30_000)
        first.run(PlayerCore.SAVE_MS)
        val second = StoredApp(first.server, first.store, first.time)
        second.core.start(STORED_OWNER, "ticket")
        second.core.sync(false)
        second.run()
        assertEquals("2", second.currentId)
        assertEquals("load 2 30000 false", second.engine.calls.first { it.startsWith("load") })
    }

    @Test
    fun `counts the same entry after a restart as one play and hands it back then`() {
        val first = storedApp()
        first.open()
        first.lose()
        first.at(150_000)
        first.core.pause()
        first.run()
        assertEquals(1, first.store.outbox.size)
        val second = StoredApp(first.server, first.store, first.time)
        second.core.start(STORED_OWNER, "ticket")
        second.core.sync(false)
        second.run()
        second.core.play()
        second.run()
        second.at(180_000)
        second.core.pause()
        second.run()
        assertEquals(1, second.store.outbox.size)
        second.server.online = true
        second.back()
        assertEquals(1, second.server.plays.size)
        assertEquals("1", second.server.current)
        assertEquals(180_000L, second.server.position)
    }

    // --- the ticket ------------------------------------------------------------------------------

    @Test
    fun `stays alone with a ticket that is not accepted and asks for a new one`() {
        val app = storedApp(stored = listOf("t1", "t2"))
        app.open()
        app.server.refusal = Reply.InvalidTicket
        app.run(PlayerCore.REPORT_MS)
        assertTrue(app.core.snapshot().alone)
        assertFalse(app.core.snapshot().ticket)
        app.advance()
        assertEquals("2", app.currentId)
        app.server.refusal = null
        app.core.start(STORED_OWNER, "new")
        app.run()
        assertTrue(app.core.snapshot().ticket)
        assertFalse(app.core.snapshot().alone)
        assertEquals("2", app.server.current)
    }

    @Test
    fun `plays stored tracks and loads nothing else when the ticket has expired`() {
        val app = storedApp(stored = listOf("t3", "t4"))
        app.open()
        app.core.pause()
        app.run()
        app.server.refusal = Reply.InvalidTicket
        app.run(25 * 60 * 60_000L)
        app.core.onFailure(Failure.EXPIRED)
        app.run()
        app.core.play()
        app.run(PlayerCore.STARVE_MS)
        app.sound()
        assertEquals("3", app.currentId)
        assertEquals(fileOf("t3"), app.loaded)
        assertEquals(fileOf("t4"), app.prepared)
        assertEquals(1, app.engine.calls.count { it == "load 1 0 true" })
    }

    @Test
    fun `stops when the sign-in has ended`() {
        val app = storedApp()
        app.open()
        app.server.refusal = Reply.Refused
        app.run(PlayerCore.REPORT_MS)
        assertNull(app.engine.prepared)
        val sent = app.server.requests.size
        app.end()
        assertFalse(app.core.wanted)
        assertEquals(sent, app.server.requests.size)
    }

    @Test
    fun `stops when a return says that the sign-in has ended`() {
        val app = storedApp()
        app.open()
        app.lose()
        app.run(PlayerCore.REPORT_MS)
        app.server.online = true
        app.server.refusal = Reply.Refused
        app.back()
        app.end()
        assertFalse(app.core.wanted)
        assertNull(app.engine.prepared)
    }
}
