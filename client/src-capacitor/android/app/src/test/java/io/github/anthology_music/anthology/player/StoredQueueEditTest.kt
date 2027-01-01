package io.github.anthology_music.anthology.player

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

private fun track(id: String) = StoredTrack(id, "r-$id", "Title $id", "Artist", "Album", DURATION, null)

private fun tracks(vararg ids: String) = ids.map(::track)

/** Carry out a change of the queue; true if the device took it. */
private fun StoredApp.edit(edit: QueueEdit): Boolean {
    var made: Boolean? = null
    core.edit(edit) { made = it }
    run()
    return made!!
}

private fun StoredApp.start(vararg ids: String, at: String? = null) = edit(QueueEdit.Start(tracks(*ids), at))

private val StoredApp.loads get() = engine.calls.count { it.startsWith("load ") }

private val StoredApp.queue get() = source.storedQueue()

private val StoredApp.queued get() = queue.entries.map { it.entry.trackId }

private val StoredApp.currentTrack get() = queue.entries.firstOrNull { it.entry.id == queue.currentId }?.entry?.trackId

private fun StoredApp.id(track: String) = queue.entries.first { it.entry.trackId == track }.entry.id

/** A started app that has lost the connection and knows it. */
private fun offline(stored: List<String> = listOf("t1", "t2", "t3", "t4", "t5")): StoredApp {
    val app = storedApp(stored)
    app.core.start(STORED_OWNER, "ticket")
    app.lose()
    app.core.networkLost()
    return app
}

/** A new process of the app over the same device and server. */
private fun StoredApp.restarted(owner: Owner = STORED_OWNER): StoredApp {
    val app = StoredApp(server, store, FakeScheduler())
    app.core.start(owner, null)
    return app
}

class StoredQueueEditTest {
    @Test
    fun `leaves the queue to the server while that is reached`() {
        val app = storedApp()
        app.core.start(STORED_OWNER, "ticket")
        val before = app.server.requests.size
        assertFalse(app.start("t1", "t2"))
        assertEquals(Progress(null, 0, 0, false, emptySet()), app.server.requests[before])
        assertNull(app.currentId)
        assertTrue(app.queued.isEmpty())
        assertFalse(app.core.snapshot().alone)
    }

    // @scenario offline > Playing without a connection > Album without a connection
    @Test
    fun `plays from the chosen track on, also when nothing was asked since the loss`() {
        val app = storedApp()
        app.core.start(STORED_OWNER, "ticket")
        app.lose()
        assertTrue(app.start("t1", "t2", "t3", "t4", "t5", at = "t3"))
        assertEquals(fileOf("t3"), app.loaded)
        assertTrue(app.core.wanted)
        assertEquals(fileOf("t4"), app.prepared)
        app.sound()
        app.advance()
        assertEquals(fileOf("t4"), app.loaded)
        assertEquals(fileOf("t5"), app.prepared)
        assertTrue(app.core.snapshot().alone)
    }

    @Test
    fun `starts without a ticket and says that one is needed`() {
        val app = storedApp()
        app.core.start(STORED_OWNER, null)
        assertTrue(app.core.snapshot().needsTicket)
        app.lose()
        app.core.networkLost()
        assertTrue(app.start("t2"))
        assertEquals(fileOf("t2"), app.loaded)
        app.core.start(STORED_OWNER, "ticket")
        assertFalse(app.core.snapshot().needsTicket)
        // One that it holds stays.
        app.core.start(STORED_OWNER, null)
        assertFalse(app.core.snapshot().needsTicket)
    }

    @Test
    fun `passes over a chosen track that is not stored`() {
        val app = offline(stored = listOf("t1", "t3"))
        app.start("t1", "t2", "t3", at = "t2")
        assertEquals(fileOf("t3"), app.loaded)
        assertEquals("t3", app.currentTrack)
        assertEquals(listOf(true, false, true), app.queue.entries.map { it.stored })
        assertTrue(app.core.snapshot().missing.isEmpty())
    }

    @Test
    fun `adds tracks next and at the end without a break`() {
        val app = offline()
        app.start("t1", "t2")
        app.sound()
        val loads = app.loads
        val revision = app.core.snapshot().queueRevision
        app.edit(QueueEdit.Insert(true, tracks("t4")))
        app.edit(QueueEdit.Insert(false, tracks("t5")))
        assertEquals(listOf("t1", "t4", "t2", "t5"), app.queued)
        assertEquals(fileOf("t4"), app.prepared)
        assertEquals(loads, app.loads)
        assertTrue(app.core.snapshot().queueRevision > revision)
        assertTrue(app.queue.entries.all { it.entry.id.startsWith("local-") })
    }

    @Test
    fun `removes entries and goes on with the successor of a removed current one`() {
        val app = offline()
        app.start("t1", "t2", "t3", "t4")
        app.sound()
        app.at(50_000)
        app.edit(QueueEdit.Remove(app.id("t2")))
        assertEquals(fileOf("t3"), app.prepared)
        app.edit(QueueEdit.Remove(app.id("t1")))
        assertEquals(fileOf("t3"), app.loaded)
        assertTrue(app.core.wanted)
        assertEquals(0L, app.engine.positionMs)
        app.edit(QueueEdit.Remove("no such entry"))
        assertEquals(listOf("t3", "t4"), app.queued)
        app.core.pause()
        app.edit(QueueEdit.Remove(app.id("t3")))
        assertEquals(fileOf("t4"), app.loaded)
        assertFalse(app.core.wanted)
        app.edit(QueueEdit.Remove(app.id("t4")))
        assertNull(app.currentId)
        assertTrue(app.queued.isEmpty())
        assertNull(app.queue.currentId)
    }

    @Test
    fun `plays a chosen entry from its start as a new play`() {
        val app = offline()
        app.start("t1", "t2")
        app.sound()
        app.at(150_000)
        app.edit(QueueEdit.Play(app.id("t1")))
        assertEquals(0L, app.engine.positionMs)
        // What was heard before the choice counts.
        assertEquals(1, app.core.snapshot().unsentPlays)
        app.sound()
        app.at(150_000)
        app.edit(QueueEdit.Play(app.id("t2")))
        assertEquals(fileOf("t2"), app.loaded)
        assertEquals(2, app.core.snapshot().unsentPlays)
        assertEquals(2, app.store.outbox.map { it.id }.toSet().size)
    }

    @Test
    fun `hands over the queue that the user changed, and the server's IDs come back`() {
        val app = offline()
        app.start("t3", "t1", "t2")
        app.sound()
        app.at(60_000)
        val revision = app.core.snapshot().queueRevision
        val loads = app.loads
        app.back()
        app.run(PlayerCore.RETRY_MAX_MS)
        val handed = app.server.returns.last().queue!!
        assertEquals(listOf("t3", "t1", "t2"), handed.trackIds)
        assertEquals(0, handed.current)
        assertEquals(60_000L, handed.positionMs)
        assertEquals(listOf("t3", "t1", "t2"), app.server.rows.map { it.track })
        assertEquals(app.server.current, app.currentId)
        assertEquals(loads, app.loads)
        assertTrue(app.core.snapshot().queueRevision > revision)
        assertEquals(app.server.rows.map { it.id }, app.queue.entries.map { it.entry.id })
    }

    @Test
    fun `sends the return again when the queue was changed while it was on its way`() {
        val app = offline()
        app.start("t1", "t2")
        app.sound()
        app.server.holding = true
        app.back()
        val sent = app.server.returns.size
        app.edit(QueueEdit.Insert(false, tracks("t3")))
        app.server.holding = false
        app.server.deliver()
        app.run()
        assertTrue(app.server.returns.size > sent)
        assertEquals(listOf("t1", "t2", "t3"), app.server.returns.last().queue!!.trackIds)
    }

    // @scenario offline > Playing without a connection > Restart without a connection
    @Test
    fun `shows the track at its position, paused, after a new start without a connection`() {
        val app = offline()
        app.start("t1", "t2", "t3", at = "t2")
        app.sound()
        app.at(70_000)
        app.run(PlayerCore.SAVE_MS)
        val next = app.restarted()
        next.core.networkLost()
        assertTrue(next.core.snapshot().alone)
        assertEquals("t2", next.currentTrack)
        next.core.sync(false)
        next.run()
        assertEquals(fileOf("t2"), next.loaded)
        assertEquals(70_000L, next.engine.positionMs)
        assertFalse(next.core.wanted)
        assertEquals(listOf("t1", "t2", "t3"), next.queued)
    }

    @Test
    fun `keeps the queue and the plays of each account apart`() {
        val time = FakeScheduler()
        val stores = mapOf("account" to FakeStore(), "other" to FakeStore())
        stores.values.forEach { it.have("t1", "t2") }
        val server = FakeServer(time)
        var ids = 0
        val source = StoredQueueSource(server, { stores[it.account] }, time, { 0 }) { "id-${++ids}" }
        val engine = FakeEngine()
        val core = PlayerCore(engine, source, time)
        server.online = false
        core.start(STORED_OWNER, null)
        core.networkLost()
        core.edit(QueueEdit.Start(tracks("t1"), null)) {}
        time.pass(0)
        core.start(STORED_OWNER.copy(account = "other"), null)
        core.networkLost()
        assertTrue(source.storedQueue().entries.isEmpty())
        assertNull(core.snapshot().entryId)
        core.edit(QueueEdit.Start(tracks("t2"), null)) {}
        time.pass(0)
        core.start(STORED_OWNER, null)
        assertEquals(listOf("t1"), source.storedQueue().entries.map { it.entry.trackId })
        assertEquals(listOf("t2"), QueueCopy.read(stores["other"]!!.documents["queue"])!!.entries.map { it.trackId })
    }

    @Test
    fun `has nothing of another server`() {
        val time = FakeScheduler()
        val store = FakeStore()
        store.have("t1")
        val source = StoredQueueSource(FakeServer(time), {
            if (it.server ==
                STORED_OWNER.server
            ) {
                store
            } else {
                null
            }
        }, time, { 0 })
        val core = PlayerCore(FakeEngine(), source, time)
        core.start(STORED_OWNER, null)
        core.networkLost()
        core.edit(QueueEdit.Start(tracks("t1"), null)) {}
        time.pass(0)
        core.start(Owner("https://elsewhere.example.org", "account"), null)
        assertTrue(source.storedQueue().entries.isEmpty())
        assertFalse(core.snapshot().alone)
        var made: Boolean? = null
        core.edit(QueueEdit.Start(tracks("t1"), null)) { made = it }
        assertEquals(false, made)
    }

    @Test
    fun `counts the queue's revision only when it would answer something else`() {
        val app = offline(stored = listOf("t1"))
        app.start("t1", "t2")
        app.sound()
        val revision = app.queue.revision
        assertEquals(revision, app.queue.revision)
        app.at(150_000)
        app.run(PlayerCore.SAVE_MS)
        assertEquals(revision, app.queue.revision)
        app.store.have("t2")
        assertEquals(revision + 1, app.queue.revision)
        assertTrue(app.queue.entries.all { it.stored })
    }

    // What the interface relies on when only its own request got no answer.
    @Test
    fun `asks the server itself, so that the retry after a sync learns of the loss`() {
        val app = storedApp()
        app.core.start(STORED_OWNER, "ticket")
        assertFalse(app.start("t1", "t2"))
        app.core.sync(false)
        app.lose()
        assertTrue(app.start("t1", "t2"))
        assertTrue(app.core.snapshot().alone)
        assertEquals(fileOf("t1"), app.loaded)
    }

    @Test
    fun `names the whole queue with the server's IDs once it is no longer alone`() {
        val app = offline()
        app.start("t1", "t2", "t3", "t4", "t5", at = "t3")
        app.sound()
        app.server.holding = true
        app.back()
        // The return is answered; the pages of the new queue are not.
        app.server.deliver()
        assertFalse(app.core.snapshot().alone)
        assertEquals(listOf("t1", "t2", "t3", "t4", "t5"), app.queued)
        assertEquals(app.server.current, app.queue.currentId)
        var told: StoredQueue? = null
        app.core.storedQueue { told = it }
        var pages = 0
        while (told == null && pages++ < 10) {
            // A part of the new queue never takes the place of the whole.
            assertEquals(5, app.queue.entries.size)
            app.server.deliver()
        }
        assertEquals(listOf("t1", "t2", "t3", "t4", "t5"), told!!.entries.map { it.entry.trackId })
        assertEquals(app.server.rows.map { it.id }, told!!.entries.map { it.entry.id })
        assertEquals(app.server.current, told!!.currentId)
    }
}
