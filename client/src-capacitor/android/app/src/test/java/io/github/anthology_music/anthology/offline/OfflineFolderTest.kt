package io.github.anthology_music.anthology.offline

import io.github.anthology_music.anthology.player.FileKeys
import io.github.anthology_music.anthology.player.PlayMade
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.OkHttpClient
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.io.IOException
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread

private const val KEY = "0b9c1c52-6a3e-4f0e-9d0b-2f5f3c1e7a10-original"
private const val OTHER = "0b9c1c52-6a3e-4f0e-9d0b-2f5f3c1e7a10-aac-256"
private const val NEWER = "0b9c1c52-6a3e-4f0e-9d0b-2f5f3c1e7a10-alac"
private const val IMAGE = "5f0e2d8a-1c4b-4a77-9b51-6f2a0c3d9e41"
private const val TRACK = "7a1d3f66-2f55-4d0a-8b0e-0c6c6a1f2b33"
private const val ALICE = "11111111-1111-4111-8111-111111111111"
private const val BOB = "22222222-2222-4222-8222-222222222222"
private const val TAG = "\"v1\""

private fun list(stored: String?, wanted: String?, vararg covers: String) =
    OfflineList(mapOf(TRACK to FileKeys(stored, wanted)), covers.toSet())

/** The table that the desktop app's store runs too. */
private val table = JSONObject(File("../../../shared/offline-download-cases.json").readText())

private fun JSONObject.text(name: String): String? = if (isNull(name)) null else getString(name)

class OfflineFolderTest {
    @get:Rule
    val temporary = TemporaryFolder()

    private val client = OkHttpClient()
    private val room = Space(0) { Long.MAX_VALUE }

    private val directory by lazy { File(temporary.root, "server") }

    private fun folder(space: Space = room, rename: (File, File) -> Unit = OfflineFolder::atomicRename) =
        OfflineFolder(directory, space, rename)

    private fun names() = directory.list().orEmpty().sorted()

    private fun put(name: String, text: String = "x") {
        directory.mkdirs()
        File(directory, name).writeText(text)
    }

    private fun OfflineFolder.fetch(server: Server, name: String = KEY) = download(client, server.url.toHttpUrl(), name)

    private fun code(work: () -> Unit) = try {
        work()
        "ok"
    } catch (failure: StoreFailure) {
        failure.code
    }

    private fun started(bytes: String, tag: String? = TAG) {
        put(KEY + OfflineFolder.PART, bytes)
        if (tag != null) put(KEY + OfflineFolder.ETAG, JSONObject().put("etag", tag).toString())
    }

    private fun read(name: String) = File(directory, name).takeIf { it.exists() }?.readText()

    private fun tag() = read(KEY + OfflineFolder.ETAG)?.let { JSONObject(it).getString("etag") }

    @Test
    fun everyAnswerOfTheSharedTable() {
        assertEquals(KEY, table.getString("name"))
        val cases = table.getJSONArray("cases")
        for (number in 0 until cases.length()) {
            val case = cases.getJSONObject(number)
            val name = case.getString("case")
            directory.deleteRecursively()
            case.optJSONObject("before")?.let { started(it.getString("bytes"), it.text("tag")) }
            val answer = case.getJSONObject("answer")
            val headers = answer.getJSONObject("headers")
            Server {
                Answer(
                    answer.getInt("status"),
                    answer.getString("body"),
                    headers.keys().asSequence().associateWith(headers::getString),
                    answer.getString("framing"),
                )
            }.use { server ->
                val store = folder()
                assertEquals(name, case.getString("result"), code { store.fetch(server) })
                val request = case.getJSONObject("request")
                assertEquals(name, 1, server.requests.size)
                assertEquals(name, request.text("range"), server.requests[0].range)
                assertEquals(name, request.text("ifRange"), server.requests[0].ifRange)
                assertEquals(name, case.text("file"), read(KEY))
                assertEquals(name, case.text("file") != null, store.address(KEY) != null)
                val after = case.optJSONObject("after")
                assertEquals(name, after?.getString("bytes"), read(KEY + OfflineFolder.PART))
                assertEquals(name, after?.text("tag"), tag())
            }
        }
    }

    @Test
    fun aFileAppearsUnderItsNameWhenCompleteAndIsNotAskedForAgain() {
        val progress = mutableListOf<Pair<Long, Long>>()
        Server { Answer(200, "0123456789", mapOf("ETag" to TAG)) }.use { server ->
            val store = folder()
            store.download(client, server.url.toHttpUrl(), KEY) { received, total -> progress.add(received to total) }
            store.fetch(server)
            assertEquals(1, server.requests.size)
            assertEquals("identity", server.requests[0].headers["accept-encoding"])
            assertEquals(File(directory, KEY).toURI().toString(), store.address(KEY))
        }
        assertEquals(listOf(KEY), names())
        assertEquals(0L to 10L, progress.first())
        assertEquals(10L to 10L, progress.last())
        // Found again by a new process.
        assertEquals(File(directory, KEY).toURI().toString(), folder().address(KEY))
    }

    @Test
    fun aBrokenDownloadGoesOnWhereItStopped() {
        Server { Answer(200, "0123", mapOf("ETag" to TAG), "cut") }.use {
            assertEquals(StoreFailure.CONNECTION_LOST, code { folder().fetch(it) })
        }
        assertEquals(emptyMap<String, Long>(), folder().files().first)
        assertEquals(mapOf(KEY to 4L), folder().files().second)
        Server { Answer(206, "456789", mapOf("Content-Range" to "bytes 4-9/10")) }.use {
            folder().fetch(it)
            assertEquals("bytes=4-", it.requests[0].range)
        }
        assertEquals("0123456789", read(KEY))
        assertEquals(listOf(KEY), names())
    }

    // @scenario offline > Downloading in the background > Server file changed in between
    @Test
    fun aFileThatChangedOnTheServerIsTakenFromTheBeginning() {
        Server { Answer(200, "0123", mapOf("ETag" to TAG), "cut") }.use {
            assertEquals(StoreFailure.CONNECTION_LOST, code { folder().fetch(it) })
        }
        // The server answers a request for the rest of another file with the whole new one.
        Server { Answer(200, "abcdefgh", mapOf("ETag" to "\"v2\"")) }.use {
            folder().fetch(it)
            assertEquals(TAG, it.requests[0].ifRange)
        }
        assertEquals("abcdefgh", read(KEY))
        assertEquals(listOf(KEY), names())
    }

    @Test
    fun aNameThatIsNoKeyIsRefused() {
        Server { Answer(200, "x") }.use { server ->
            for (name in listOf("../escape", "server.json", "", "$KEY.part")) {
                assertEquals(name, StoreFailure.REFUSED_PATH, code { folder().fetch(server, name) })
            }
            assertTrue(server.requests.isEmpty())
        }
    }

    @Test
    fun aFullStorageStopsBeforeAByteIsStored() {
        Server { Answer(200, "0123456789") }.use { server ->
            val full = folder(Space(Long.MAX_VALUE) { 5 })
            assertEquals(StoreFailure.DISK_FULL, code { full.fetch(server) })
            assertTrue(server.requests.isEmpty())
            // Room for the minimum, but not for the file.
            val tight = folder(Space(100) { 109 })
            assertEquals(StoreFailure.DISK_FULL, code { tight.fetch(server) })
        }
        assertTrue(names().isEmpty())
    }

    @Test
    fun oneGigabyteStaysFree() {
        assertEquals(1024L * 1024 * 1024, Space.MINIMUM_FREE)
        val space = Space { Space.MINIMUM_FREE + 7 }
        assertEquals(7, space.available(directory))
        space.check(directory, 7)
        assertEquals(StoreFailure.DISK_FULL, code { space.check(directory, 8) })
        assertEquals(0, Space { 5 }.available(directory))
    }

    @Test
    fun aStorageThatFillsUpStopsTheDownloadAndKeepsThePart() {
        val size = 2 * OfflineFolder.LOOK_EVERY.toInt()
        var looks = 0
        // Enough when asked before the download and for its length, then nothing.
        val filling = Space(1) { if (looks++ < 2) Long.MAX_VALUE else 0 }
        Server { Answer(200, ByteArray(size), mapOf("ETag" to TAG)) }.use {
            assertEquals(StoreFailure.DISK_FULL, code { folder(filling).fetch(it) })
        }
        assertNull(read(KEY))
        assertTrue(File(directory, KEY + OfflineFolder.PART).length() < size)
    }

    @Test
    fun aRenameThatIsInterruptedLeavesTheOldListAndNoHalfFile() {
        var broken = false
        val rename = { from: File, to: File ->
            if (broken) throw IOException("interrupted") else OfflineFolder.atomicRename(from, to)
        }
        val account = folder(rename = rename).account(ALICE)
        account.setList(list(KEY, null))
        account.write("queue", "old")
        account.add(PlayMade("1", TRACK, TRACK, 1))
        broken = true
        assertEquals(StoreFailure.WRITE_FAILED, code { account.setList(list(OTHER, null)) })
        account.write("queue", "new")
        account.add(PlayMade("2", TRACK, TRACK, 2))
        // The list in memory is what is written; the player's documents and plays never throw.
        assertEquals(KEY, account.keys()[TRACK]?.stored)
        assertEquals(listOf("1", "2"), account.plays().map { it.id })
        val again = folder().account(ALICE)
        assertEquals(list(KEY, null), again.list())
        assertEquals("old", again.read("queue"))
        assertEquals(listOf("1"), again.plays().map { it.id })
        // The next write takes along what could not be written.
        broken = false
        account.add(PlayMade("3", TRACK, TRACK, 3))
        assertEquals(listOf("1", "2", "3"), folder().account(ALICE).plays().map { it.id })
    }

    @Test
    fun aDownloadWhoseRenameIsInterruptedIsFinishedByTheNext() {
        Server { Answer(200, "0123", mapOf("ETag" to TAG)) }.use {
            val broken = folder(rename = { from, to ->
                if (from.name.endsWith(OfflineFolder.PART)) throw IOException("interrupted")
                OfflineFolder.atomicRename(from, to)
            })
            assertEquals(StoreFailure.WRITE_FAILED, code { broken.fetch(it) })
            assertNull(broken.address(KEY))
        }
        assertNull(read(KEY))
        assertEquals("0123", read(KEY + OfflineFolder.PART))
        Server { Answer(416, "", mapOf("Content-Range" to "bytes */4")) }.use { folder().fetch(it) }
        assertEquals("0123", read(KEY))
        assertEquals(listOf(KEY), names())
    }

    @Test
    fun aFileIsRemovedOnlyIfNoAccountNeedsIt() {
        for (name in listOf(KEY, OTHER, IMAGE, OTHER + OfflineFolder.PART)) put(name)
        val store = folder()
        val alice = store.account(ALICE)
        val bob = store.account(BOB)
        alice.setList(list(KEY, OTHER, IMAGE))
        bob.setList(list(KEY, null))
        store.removeUnused(emptySet())
        assertEquals(3, store.files().first.size)
        assertEquals(1, store.files().second.size)
        // Alice removes everything; what Bob has stays.
        alice.setList(OfflineList())
        store.removeUnused(emptySet())
        assertEquals(mapOf(KEY to 1L), store.files().first)
        assertTrue(store.files().second.isEmpty())
        assertNull(store.address(OTHER))
        assertEquals(list(KEY, null), bob.list())
        assertTrue(alice.keys().isEmpty())
    }

    @Test
    fun whatIsPlayedLoadedOrNamedByTheOrderStays() {
        for (name in listOf(KEY, OTHER, IMAGE)) put(name)
        val store = folder()
        store.loaded = LoadedFiles { setOf(OTHER) }
        store.ordered = OrderedFiles { setOf(IMAGE) }
        store.removeUnused(setOf(KEY))
        assertEquals(listOf(KEY, OTHER, IMAGE).sorted(), names())
        store.loaded = LoadedFiles { emptySet() }
        store.ordered = OrderedFiles { emptySet() }
        store.removeUnused(emptySet())
        assertTrue(names().isEmpty())
    }

    @Test
    fun whatIsBeingDownloadedStays() {
        val asked = CountDownLatch(1)
        val go = CountDownLatch(1)
        val between = {
            asked.countDown()
            check(go.await(10, TimeUnit.SECONDS))
        }
        Server { Answer(200, "0123".encodeToByteArray(), mapOf("ETag" to TAG), between = between) }.use { server ->
            val store = folder()
            var failed: String? = null
            val download = thread { failed = code { store.fetch(server) } }
            assertTrue(asked.await(10, TimeUnit.SECONDS))
            assertEquals(StoreFailure.BUSY, code { store.fetch(server) })
            store.removeUnused(emptySet())
            store.account(ALICE).discard(KEY)
            go.countDown()
            download.join()
            assertEquals("ok", failed)
        }
        assertEquals("0123", read(KEY))
    }

    @Test
    fun theInterfaceCannotTakeAKeyOfTheOrderOutOfTheList() {
        put(OTHER)
        val store = folder()
        val account = store.account(ALICE)
        account.setList(list(KEY, OTHER, IMAGE))
        store.ordered = OrderedFiles { setOf(OTHER, IMAGE) }
        account.setList(OfflineList())
        assertEquals(list(null, OTHER, IMAGE), account.list())
        // The interface names another key: the ordered one is kept as stored, as its file is there.
        account.setList(list(null, NEWER))
        assertEquals(list(OTHER, NEWER, IMAGE), account.list())
        store.ordered = OrderedFiles { emptySet() }
        account.setList(OfflineList())
        assertEquals(OfflineList(), account.list())
    }

    @Test
    fun theNativePartChangesAListInOneStep() {
        val account = folder().account(ALICE)
        // Without a list there is nothing to change.
        account.updateList { list(null, KEY) }
        assertNull(account.list())
        account.setList(list(KEY, null))
        account.updateList { it.copy(tracks = mapOf(TRACK to FileKeys(KEY, OTHER))) }
        assertEquals(FileKeys(KEY, OTHER), account.keys()[TRACK])
        assertEquals(list(KEY, OTHER), folder().account(ALICE).list())
    }

    @Test
    fun aFileThatCannotBeReadIsTakenOut() {
        put(KEY)
        val store = folder()
        val account = store.account(ALICE)
        account.setList(list(KEY, KEY))
        account.discard(KEY)
        assertNull(account.file(KEY))
        assertFalse(File(directory, KEY).exists())
        assertEquals(FileKeys(null, KEY), account.keys()[TRACK])
    }

    @Test
    fun aListThatCannotBeReadStopsTheRemoval() {
        put(KEY)
        put(BOB + OfflineFolder.LIST, "{\"tracks\":{},\"covers\":[],\"more\":1}")
        assertEquals(StoreFailure.UNAVAILABLE, code { folder().removeUnused(emptySet()) })
        assertEquals("x", read(KEY))
        // The player only sees no stored files.
        assertTrue(folder().account(BOB).keys().isEmpty())
    }

    @Test
    fun theListIsWrittenAsTheDesktopWritesIt() {
        folder().account(ALICE).setList(list(KEY, null, IMAGE))
        val written = JSONObject(read(ALICE + OfflineFolder.LIST)!!)
        assertEquals(setOf("stored"), written.getJSONObject("tracks").getJSONObject(TRACK).keys().asSequence().toSet())
        assertEquals(IMAGE, written.getJSONArray("covers").getString(0))
    }

    @Test
    fun twoAccountsKeepTheirOwnListsPlaysDocumentsAndSetting() {
        val store = folder()
        val alice = store.account(ALICE)
        val bob = store.account(BOB)
        assertTrue(alice === store.account(ALICE))
        alice.setList(list(KEY, null))
        bob.setList(list(OTHER, null))
        alice.setOutbox("[1]")
        bob.setOutbox("[{\"play\":1}]")
        alice.add(PlayMade("a", TRACK, TRACK, 1))
        bob.add(PlayMade("b", TRACK, TRACK, 2))
        bob.write("state", "of bob")
        bob.setPreferStored(false)
        alice.remove(setOf("a", "b"))

        val again = folder()
        assertTrue(again.account(ALICE).plays().isEmpty())
        assertEquals(listOf(PlayMade("b", TRACK, TRACK, 2)), again.account(BOB).plays())
        assertNull(again.account(ALICE).read("state"))
        assertEquals("of bob", again.account(BOB).read("state"))
        assertTrue(again.account(ALICE).preferStored)
        assertFalse(again.account(BOB).preferStored)

        store.removeOtherLists(ALICE)
        assertNull(bob.list())
        assertTrue(bob.keys().isEmpty())
        assertEquals(list(KEY, null), alice.list())
        assertEquals("[{\"play\":1}]", bob.outbox())
        assertEquals(1, bob.plays().size)
        bob.setOutbox(null)
        bob.setOutbox(null)
        assertNull(bob.outbox())
    }

    @Test
    fun accountsAndKeysThatAreNoNamesAreRefused() {
        val store = folder()
        assertThrows(StoreFailure::class.java) { store.account("../x") }
        val account = store.account(ALICE)
        assertEquals(StoreFailure.REFUSED_PATH, code { account.setList(list("../x", null)) })
        assertEquals(StoreFailure.REFUSED_PATH, code { account.setList(OfflineList(covers = setOf("server.json"))) })
        assertThrows(IllegalArgumentException::class.java) { account.read("list") }
    }

    @Test
    fun aChangeOfTheServerDeletesTheFolderAndNothingIsWrittenAfterIt() {
        val root = temporary.newFolder("offline")
        val folders = OfflineFolders(root) { OfflineFolder(it, room) }
        val old = folders.of("https://old.example")
        assertTrue(old === folders.of("https://old.example"))
        val account = old.account(ALICE)
        account.setList(list(KEY, null))
        account.add(PlayMade("1", TRACK, TRACK, 1))
        account.write("queue", "q")

        folders.clear()

        assertFalse(root.exists())
        account.add(PlayMade("2", TRACK, TRACK, 2))
        account.write("queue", "again")
        assertEquals(StoreFailure.UNAVAILABLE, code { account.setList(list(KEY, null)) })
        Server { Answer(200, "x") }.use { assertEquals(StoreFailure.CANCELLED, code { old.fetch(it) }) }
        assertFalse(root.exists())
        assertTrue(account.keys().isEmpty())
        assertTrue(folders.of("https://old.example") !== old)
    }

    @Test
    fun aChangeOfTheServerEndsADownloadThatRuns() {
        val root = temporary.newFolder("offline")
        val folders = OfflineFolders(root) { OfflineFolder(it, room) }
        val store = folders.of("https://old.example")
        val asked = CountDownLatch(1)
        val never = CountDownLatch(1)
        val between = {
            asked.countDown()
            never.await(10, TimeUnit.SECONDS)
            Unit
        }
        Server { Answer(200, "0123".encodeToByteArray(), between = between) }.use { server ->
            var result: String? = null
            val download = thread { result = code { store.fetch(server) } }
            assertTrue(asked.await(10, TimeUnit.SECONDS))
            folders.clear()
            download.join(5000)
            assertEquals(StoreFailure.CANCELLED, result)
            never.countDown()
        }
        assertFalse(root.exists())
    }

    @Test
    fun aCancelledDownloadKeepsItsPartAndTheNextGoesOn() {
        val asked = CountDownLatch(1)
        val never = CountDownLatch(1)
        val between = {
            asked.countDown()
            never.await(10, TimeUnit.SECONDS)
            Unit
        }
        started("01")
        val store = folder()
        val headers = mapOf("Content-Range" to "bytes 2-3/4")
        Server { Answer(206, "23".encodeToByteArray(), headers, between = between) }.use { server ->
            var result: String? = null
            val download = thread { result = code { store.fetch(server) } }
            assertTrue(asked.await(10, TimeUnit.SECONDS))
            store.cancel(KEY)
            download.join(5000)
            assertEquals(StoreFailure.CANCELLED, result)
            never.countDown()
        }
        assertEquals("01", read(KEY + OfflineFolder.PART))
        Server { Answer(206, "23", headers) }.use { store.fetch(it) }
        assertEquals("0123", read(KEY))
    }

    @Test
    fun theFoldersOfOtherServersAreDeletedAtTheStart() {
        val root = temporary.newFolder("offline")
        // The same names as on the desktop (FNV-1a).
        assertEquals("cbf29ce484222325", OfflineFolders.folderName(""))
        assertEquals("af63dc4c8601ec8c", OfflineFolders.folderName("a"))
        for (server in listOf("https://current.example", "https://other.example")) {
            File(root, OfflineFolders.folderName(server) + "/inner").mkdirs()
        }
        OfflineFolders(root).clearOthers("https://current.example")
        assertEquals(listOf(OfflineFolders.folderName("https://current.example")), root.list()?.toList())
    }

    @Test
    fun readingNeverWaitsForAWrite() {
        put(KEY)
        val writing = CountDownLatch(1)
        val go = CountDownLatch(1)
        var block = false
        val store = folder(rename = { from, to ->
            if (block) {
                writing.countDown()
                check(go.await(10, TimeUnit.SECONDS))
            }
            OfflineFolder.atomicRename(from, to)
        })
        val account = store.account(ALICE)
        account.setList(list(KEY, null))
        block = true
        val writer = thread { account.setList(list(OTHER, null)) }
        assertTrue(writing.await(10, TimeUnit.SECONDS))
        var read: Pair<String?, String?>? = null
        val player = thread { read = account.keys()[TRACK]?.stored to account.file(KEY) }
        player.join(5000)
        assertEquals(KEY to File(directory, KEY).toURI().toString(), read)
        go.countDown()
        writer.join()
        assertEquals(OTHER, account.keys()[TRACK]?.stored)
    }

    @Test
    fun downloadsTheInterfaceAndThePlayerUseItAtTheSameTime() {
        val names = (0 until 20).map { "%08d-0000-4000-8000-000000000000".format(it) }
        val store = folder()
        val account = store.account(ALICE)
        val all = OfflineList(names.associateWith { FileKeys(null, it) })
        account.setList(all)
        val failures = mutableListOf<Throwable>()
        fun work(block: () -> Unit) = thread {
            runCatching(block).onFailure { synchronized(failures) { failures.add(it) } }
        }
        Server { Answer(200, "0123") }.use { server ->
            listOf(
                work { names.take(10).forEach { store.fetch(server, it) } },
                work { names.drop(10).forEach { store.fetch(server, it) } },
                work {
                    repeat(50) {
                        account.setList(all)
                        store.removeUnused(emptySet())
                    }
                },
                work {
                    repeat(100) { number ->
                        account.add(PlayMade("$number", TRACK, TRACK, 0))
                        account.write("state", "$number")
                        names.forEach { account.file(it) }
                        account.keys()
                    }
                },
                work { repeat(100) { account.remove(setOf("${it - 1}")) } },
            ).forEach { it.join() }
        }
        assertEquals(emptyList<Throwable>(), failures)
        names.forEach { assertEquals("0123", File(directory, it).readText()) }
        assertEquals(account.plays(), folder().account(ALICE).plays())
        assertEquals("99", folder().account(ALICE).read("state"))
        assertEquals(all, folder().account(ALICE).list())
    }
}
