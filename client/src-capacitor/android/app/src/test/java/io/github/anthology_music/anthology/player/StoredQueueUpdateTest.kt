package io.github.anthology_music.anthology.player

import io.github.anthology_music.anthology.offline.OfflineFolder
import io.github.anthology_music.anthology.offline.OfflineList
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

private const val ACCOUNT = "0f6f0c3e-0000-4000-8000-000000000001"
private val OWNER = Owner("https://music.example.org", ACCOUNT)

/** The app after an update: what is on the device was written by a version without the queue. */
class StoredQueueUpdateTest {
    @get:Rule
    val temporary = TemporaryFolder()

    private val time = FakeScheduler()
    private val server = FakeServer(time)

    private fun source(folder: File): StoredQueueSource {
        val store = OfflineFolder(folder)
        return StoredQueueSource(server, { store.account(it.account) }, time, { 0 })
    }

    @Test
    fun `plays on the server's queue without any file of the store`() {
        val folder = File(temporary.root, "never-made")
        val core = PlayerCore(FakeEngine(), source(folder), time)
        core.start(OWNER, "ticket")
        core.sync(true)
        time.pass(0)
        assertEquals("1", core.currentId)
        assertEquals(listOf(Progress(null, 0, 0, true, setOf(Which.CURRENT, Which.NEXT))), server.requests)
        assertFalse(folder.exists())
    }

    @Test
    fun `plays the stored files of a list that the version before wrote`() {
        val folder = temporary.newFolder()
        val file = "0f6f0c3e-0000-4000-8000-000000000002-original"
        val track = "0f6f0c3e-0000-4000-8000-000000000003"
        server.rows = mutableListOf(FakeServer.Row("1", track))
        OfflineFolder(folder).account(ACCOUNT).setList(OfflineList(mapOf(track to FileKeys(file, file))))
        File(folder, file).writeText("audio")
        val engine = FakeEngine()
        val core = PlayerCore(engine, source(folder), time)
        core.start(OWNER, "ticket")
        core.sync(true)
        time.pass(0)
        core.storedQueue {}
        time.pass(0)
        core.sync(false)
        time.pass(0)
        assertTrue(core.snapshot().queueRevision > 0)
        core.networkLost()
        var taken = false
        core.edit(QueueEdit.Play("1")) { taken = it }
        time.pass(0)
        assertTrue(taken)
        assertEquals(File(folder, file).toURI().toString(), engine.loaded?.url)
    }
}
