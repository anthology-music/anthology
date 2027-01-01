package io.github.anthology_music.anthology.offline

import io.github.anthology_music.anthology.Sealer
import io.github.anthology_music.anthology.player.FileKeys
import okhttp3.OkHttpClient
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.net.InetAddress
import java.net.Socket
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import javax.net.SocketFactory
import kotlin.concurrent.thread

private const val ACCOUNT = "11111111-1111-4111-8111-111111111111"
private const val COVER = "5f0e2d8a-1c4b-4a77-9b51-6f2a0c3d9e41"

private fun track(number: Int) = "7a1d3f66-2f55-4d0a-8b0e-0c6c6a1f2b%02d".format(number)
private fun key(number: Int) = "0b9c1c52-6a3e-4f0e-9d0b-2f5f3c1e7a%02d-original".format(number)
private fun newKey(number: Int) = "0b9c1c52-6a3e-4f0e-9d0b-2f5f3c1e7a%02d-aac-256".format(number)

private object Plain : Sealer {
    override fun seal(text: String) = "sealed:${text.reversed()}"
    override fun open(sealed: String) = sealed.removePrefix("sealed:").reversed()
}

private class FakeRunner : Runner {
    val started = CopyOnWriteArrayList<Pair<Boolean, Long>>()
    var stops = 0

    override fun start(unmeteredOnly: Boolean, bytes: Long) {
        started.add(unmeteredOnly to bytes)
    }

    override fun stop() {
        stops++
    }
}

/** The endpoints of the downloads, over the files of `contents`. */
private class Downloadable {
    val contents = mutableMapOf<String, String>()

    /** By track ID: the key the server would store. */
    val keys = mutableMapOf<String, String>()
    val preparing = mutableMapOf<String, Int>()
    val unavailable = mutableSetOf<String>()

    /** By name: answers of the media address, one after the other, before the file. */
    val answers = mutableMapOf<String, ArrayDeque<Answer>>()
    val asked = CopyOnWriteArrayList<List<String>>()
    val tickets = CopyOnWriteArrayList<String>()
    val fetched = CopyOnWriteArrayList<String>()
    private var renewed = 0

    @Volatile
    var refused = false

    @Volatile
    var gate: ((String) -> Unit) = {}

    val server = Server(::answer)

    private fun answer(request: Request): Answer {
        if (request.path == Downloads.PATH) return downloads(request)
        val path = request.path.substringBefore('?')
        val name = if (path.startsWith("/images/")) path.split('/')[2] else path.substringAfterLast('/')
        fetched.add(name)
        gate(name)
        val scripted = synchronized(answers) { answers[name]?.removeFirstOrNull() }
        return scripted ?: Answer(200, contents.getValue(name), mapOf("ETag" to "\"1\""))
    }

    private fun downloads(request: Request): Answer {
        tickets.add(request.headers.getValue("anthology-download-ticket"))
        if (refused) return Answer(401, "{\"detail\":\"revoked\"}")
        val ids = JSONObject(request.body).getJSONArray("track_ids")
        val tracks = (0 until ids.length()).map(ids::getString)
        asked.add(tracks)
        val files = JSONArray()
        for (id in tracks) {
            val row = JSONObject().put("track_id", id)
            val waiting = preparing.getOrDefault(id, 0)
            if (waiting > 0) {
                preparing[id] = waiting - 1
                row.put("status", "preparing")
            } else if (id in unavailable) {
                row.put("status", "unavailable").put("reason", "no_original")
            } else {
                val key = keys.getValue(id)
                row.put("status", "ready").put("file_key", key).put("url", "/media/$key")
            }
            files.put(row)
        }
        val images = JSONObject().put("prefix", "/images").put("params", JSONObject().put("sig", "a b"))
        val body = JSONObject().put("files", files).put("images", images).put("ticket", "ticket-${++renewed}")
        return Answer(200, body.toString())
    }
}

class DownloadsTest {
    @get:Rule
    val temporary = TemporaryFolder()

    private val world = Downloadable()
    private val runner = FakeRunner()
    private val folders by lazy {
        val room = Space(0) { Long.MAX_VALUE }
        OfflineFolders(File(temporary.root, "offline")) { OfflineFolder(it, room) }
    }

    private fun downloads(loaded: Set<String> = emptySet()) = Downloads(
        { folders.of(world.server.origin) },
        { world.server.origin },
        Plain,
        runner,
        LoadedFiles { loaded },
        pauseMs = 1,
    )

    private val downloads by lazy { downloads() }

    @Before
    fun content() {
        for (number in 1..9) {
            world.keys[track(number)] = key(number)
            world.contents[key(number)] = "file $number"
            world.contents[newKey(number)] = "new file $number"
        }
        world.contents[COVER] = "cover"
    }

    @After
    fun end() = world.server.close()

    private fun folder() = folders.of(world.server.origin)

    private fun account() = folder().account(ACCOUNT)

    private fun order(
        vararg numbers: Int,
        covers: List<String> = emptyList(),
        unmetered: Boolean = true,
        resume: Boolean = false,
        into: Downloads = downloads,
    ) {
        account().setList(
            OfflineList(numbers.associate { track(it) to FileKeys(null, key(it)) }, covers.toSet()),
        )
        val files = numbers.map { OrderFile(key(it), 10, listOf(track(it))) }
        into.order(Order(ACCOUNT, files, covers, unmetered, "first-ticket"), resume)
    }

    private fun session(metered: Boolean = false) = Session(OkHttpClient(), metered)

    private fun run(into: Downloads = downloads) = into.run(session())

    private fun stored(number: Int) = File(folder().folder, key(number)).takeIf { it.exists() }?.readText()

    private fun waitFor(what: () -> Boolean) {
        val until = System.currentTimeMillis() + 10_000
        while (!what()) {
            check(System.currentTimeMillis() < until) { "waited too long" }
            Thread.sleep(5)
        }
    }

    @Test
    fun coversComeFirstThenThreeFilesAtATimeAndEveryAnswerRenewsTheTicket() {
        order(1, 2, 3, 4, covers = listOf(COVER))
        assertEquals(Outcome.DONE, run())
        assertEquals(COVER, world.fetched.first())
        assertEquals(listOf(emptyList<String>(), (1..3).map(::track), listOf(track(4))), world.asked)
        assertEquals(listOf("first-ticket", "ticket-1", "ticket-2"), world.tickets)
        (1..4).forEach { assertEquals("file $it", stored(it)) }
        assertEquals("cover", File(folder().folder, COVER).readText())
        // A complete file is `stored` in the list at once.
        assertEquals(FileKeys(key(1), key(1)), account().list()?.tracks?.get(track(1)))
        val state = downloads.state()!!
        assertEquals(Ended.DONE, state.ended)
        assertEquals(5 to 5, state.total to state.done)
        assertEquals(40L to 40L, state.received to state.expected)
        assertFalse(state.active)
    }

    @Test
    fun aFileThatIsBeingPreparedIsAskedForAgain() {
        world.preparing[track(1)] = 2
        order(1)
        assertEquals(Outcome.DONE, run())
        assertEquals(List(3) { listOf(track(1)) }, world.asked)
        assertEquals("file 1", stored(1))
    }

    @Test
    fun anotherKeyThanPlannedIsAddedToListAndOrderBeforeItIsFetched() {
        world.keys[track(1)] = newKey(1)
        var listed: FileKeys? = null
        var named: Set<String> = emptySet()
        world.gate = {
            listed = account().list()?.tracks?.get(track(1))
            named = folder().ordered.names()
        }
        order(1)
        assertEquals(Outcome.DONE, run())
        assertEquals(FileKeys(null, newKey(1)), listed)
        assertEquals(setOf(newKey(1)), named)
        assertEquals(FileKeys(newKey(1), newKey(1)), account().list()?.tracks?.get(track(1)))
        assertEquals(newKey(1), account().keys()[track(1)]?.stored)
        assertEquals(setOf(newKey(1)), folder().ordered.names())
    }

    // @scenario offline > Access of the downloads > Wi-Fi only after days
    @Test
    fun anOrderWhoseTicketExpiredWhileItWaitedGoesOnWithTheNextOfTheApp() {
        order(1)
        world.refused = true
        assertEquals(Outcome.DONE, run())
        assertNull(stored(1))
        // The user opens the app: its sync orders again, with a new ticket.
        world.refused = false
        downloads.visible(true)
        order(1)
        assertEquals(1, runner.started.size)
        assertEquals(Outcome.DONE, run())
        assertEquals("file 1", stored(1))
        assertEquals(Ended.DONE, downloads.state()?.ended)
    }

    @Test
    fun aRefusedTicketEndsTheOrder() {
        world.refused = true
        order(1)
        assertEquals(Outcome.DONE, run())
        assertEquals(Ended.REFUSED, downloads.state()?.ended)
        assertTrue(world.fetched.isEmpty())
        downloads.visible(true)
        assertTrue(runner.started.isEmpty())
    }

    @Test
    fun aFileThatFailsForGoodIsGivenUpAndNotOrderedAgainByItself() {
        world.unavailable.add(track(1))
        world.answers[key(2)] = ArrayDeque(List(5) { Answer(500, "no") })
        order(1, 2, 3)
        downloads.visible(true)
        runner.started.clear()
        assertEquals(Outcome.DONE, run())
        val state = downloads.state()!!
        assertEquals(Ended.DONE, state.ended)
        assertEquals(mapOf(key(1) to "no_original", key(2) to "http_status"), state.failed)
        assertEquals(3, world.fetched.count { it == key(2) })
        assertEquals("file 3", stored(3))
        downloads.visible(false)
        downloads.visible(true)
        assertTrue(runner.started.isEmpty())
        // And the state holds for the next process.
        assertEquals(state.failed, downloads().state()?.failed)
    }

    @Test
    fun aFullStorageEndsTheOrderAndSaysWhy() {
        val full = OfflineFolders(File(temporary.root, "full")) { OfflineFolder(it, Space(100) { 105 }) }
        val store = full.of(world.server.origin)
        val downloads = Downloads({ store }, { world.server.origin }, Plain, runner, pauseMs = 1)
        store.account(ACCOUNT).setList(OfflineList(mapOf(track(1) to FileKeys(null, key(1)))))
        downloads.order(Order(ACCOUNT, listOf(OrderFile(key(1), 10, listOf(track(1)))), emptyList(), true, "t"), false)
        assertEquals(Outcome.DONE, run(downloads))
        assertEquals(Ended.DISK_FULL, downloads.state()?.ended)
    }

    @Test
    fun aBrokenConnectionIsTriedAgainAtOnceAndTheFileGoesOnWhereItStopped() {
        world.answers[key(1)] = ArrayDeque(
            listOf(
                Answer(200, "file", mapOf("ETag" to "\"1\""), "cut"),
                Answer(206, " 1", mapOf("Content-Range" to "bytes 4-5/6")),
            ),
        )
        order(1)
        assertEquals(Outcome.DONE, run())
        assertEquals("file 1", stored(1))
        assertEquals(emptyMap<String, String>(), downloads.state()?.failed)
    }

    @Test
    fun aConnectionThatStaysBrokenIsLeftToTheSystemAfterThreeTries() {
        world.answers[key(1)] = ArrayDeque(List(5) { Answer(200, "", framing = "cut") })
        order(1)
        assertEquals(Outcome.RETRY, run())
        assertEquals(3, world.fetched.count { it == key(1) })
        assertNull(downloads.state()?.ended)
    }

    @Test
    fun aNewOrderStopsWhatItDoesNotNameAndOnlyThenReturns() {
        val held = CountDownLatch(1)
        val release = CountDownLatch(1)
        world.gate = { name ->
            if (name == key(1)) {
                held.countDown()
                release.await(10, TimeUnit.SECONDS)
            }
        }
        order(1)
        var outcome: Outcome? = null
        val job = thread { outcome = run() }
        assertTrue(held.await(10, TimeUnit.SECONDS))
        order(2)
        // Returned although the server still holds the old file back.
        assertNull(stored(1))
        job.join(10_000)
        assertEquals(Outcome.DONE, outcome)
        assertEquals("file 2", stored(2))
        assertNull(stored(1))
        release.countDown()
    }

    @Test
    fun aFileThatTheNewOrderNamesTooGoesOn() {
        val held = CountDownLatch(1)
        val release = CountDownLatch(1)
        world.gate = { name ->
            if (name == key(1)) {
                held.countDown()
                release.await(10, TimeUnit.SECONDS)
            }
        }
        order(1)
        val job = thread { run() }
        assertTrue(held.await(10, TimeUnit.SECONDS))
        order(1, 2)
        release.countDown()
        job.join(10_000)
        assertEquals(1, world.fetched.count { it == key(1) })
        assertEquals("file 1", stored(1))
        assertEquals("file 2", stored(2))
    }

    @Test
    fun anEmptyOrderReplacesAndEndsTheWaitingJob() {
        downloads.visible(true)
        order(1)
        order()
        assertEquals(Ended.DONE, downloads.state()?.ended)
        assertEquals(1, runner.stops)
        assertEquals(1, runner.started.size)
        assertEquals(Outcome.DONE, run())
        assertTrue(world.fetched.isEmpty())
    }

    @Test
    fun anOrderMadeWhileHiddenIsScheduledWhenTheAppIsSeenNext() {
        order(1, 2)
        assertTrue(runner.started.isEmpty())
        downloads.visible(true)
        assertEquals(listOf(true to 20L), runner.started)
    }

    @Test
    fun switchingOnlyOverWifiReplacesTheWaitingJob() {
        downloads.visible(true)
        order(1)
        order(1, unmetered = false)
        assertEquals(listOf(true to 10L, false to 10L), runner.started)
        // Switched on again while the job runs over mobile data: it ends itself.
        order(1)
        assertEquals(Outcome.RETRY, downloads.run(session(metered = true)))
        assertTrue(world.fetched.isEmpty())
    }

    @Test
    fun anUnfinishedOrderIsScheduledAtTheNextStart() {
        order(1)
        val next = downloads()
        next.visible(true)
        assertEquals(listOf(true to 10L), runner.started)
        assertEquals(Outcome.DONE, run(next))
        // With the ticket as it was sealed.
        assertEquals(listOf("first-ticket"), world.tickets)
        assertFalse(File(folder().folder, "order.json").readText().contains("ticket-1"))
    }

    @Test
    fun stopHoldsUntilTheNextStartUnlessTheUserAsks() {
        val held = CountDownLatch(1)
        val release = CountDownLatch(1)
        world.gate = {
            held.countDown()
            release.await(10, TimeUnit.SECONDS)
        }
        downloads.visible(true)
        order(1)
        var outcome: Outcome? = null
        val job = thread { outcome = run() }
        assertTrue(held.await(10, TimeUnit.SECONDS))
        downloads.stop()
        job.join(10_000)
        release.countDown()
        world.gate = {}
        assertEquals(Outcome.DONE, outcome)
        assertTrue(downloads.state()!!.stopped)
        assertEquals(1, runner.stops)
        runner.started.clear()
        // Neither a later run of the interface nor a new mark.
        order(1, 2)
        downloads.visible(true)
        assertTrue(runner.started.isEmpty())
        assertEquals(Outcome.DONE, run())
        assertNull(stored(2))
        // "Sync now" goes on.
        order(1, 2, resume = true)
        assertEquals(1, runner.started.size)
        assertEquals(Outcome.DONE, run())
        assertEquals("file 2", stored(2))
    }

    @Test
    fun aStartAfterStopGoesOn() {
        order(1)
        downloads.stop()
        val next = downloads()
        next.visible(true)
        assertEquals(1, runner.started.size)
    }

    @Test
    fun signingOutDeletesTheOrder() {
        downloads.visible(true)
        order(1)
        downloads.cancel()
        assertNull(downloads.state())
        assertFalse(File(folder().folder, "order.json").exists())
        assertEquals(Outcome.DONE, run())
        assertNull(downloads().state())
        assertTrue(folder().ordered.names().isEmpty())
        assertTrue(world.fetched.isEmpty())
    }

    @Test
    fun whatTheOrderNamesAndThePlayerHasLoadedIsNotRemoved() {
        val downloads = downloads(loaded = setOf(key(9)))
        order(1, into = downloads)
        File(folder().folder, key(1)).writeText("x")
        File(folder().folder, key(9)).writeText("x")
        File(folder().folder, key(8)).writeText("x")
        account().setList(OfflineList())
        downloads.folder()!!.removeUnused(emptySet())
        assertEquals("x", stored(1))
        assertEquals("x", stored(9))
        assertNull(stored(8))
    }

    @Test
    fun anOrderWithNamesThatAreNoneIsRefused() {
        val bad = Order(ACCOUNT, listOf(OrderFile("../x", 1, listOf(track(1)))), emptyList(), true, "t")
        val refused = runCatching { downloads.order(bad, false) }.exceptionOrNull()
        assertEquals(StoreFailure.REFUSED_PATH, (refused as StoreFailure).code)
        assertNull(downloads.state())
    }

    /** Counts the sockets it makes: every connection of a bound client has to come from it. */
    private class Counting : SocketFactory() {
        @Volatile
        var made = 0

        override fun createSocket(): Socket {
            made++
            return Socket()
        }

        override fun createSocket(host: String, port: Int) = throw UnsupportedOperationException()
        override fun createSocket(host: String, port: Int, local: InetAddress, localPort: Int) =
            throw UnsupportedOperationException()
        override fun createSocket(host: InetAddress, port: Int) = throw UnsupportedOperationException()
        override fun createSocket(host: InetAddress, port: Int, local: InetAddress, localPort: Int) =
            throw UnsupportedOperationException()
    }

    @Test
    fun everyConnectionAndLookupGoesOverTheGivenNetwork() {
        // A name only the network's own lookup knows.
        val port = world.server.origin.substringAfterLast(':')
        val origin = "http://server.invalid:$port"
        val store = folders.of(origin)
        val downloads = Downloads({ store }, { origin }, Plain, runner, pauseMs = 1)
        val sockets = Counting()
        val looked = CopyOnWriteArrayList<String>()
        val client = bound(OkHttpClient(), sockets) {
            looked.add(it)
            listOf(InetAddress.getByName("127.0.0.1"))
        }
        store.account(ACCOUNT).setList(OfflineList(mapOf(track(1) to FileKeys(null, key(1))), setOf(COVER)))
        val file = OrderFile(key(1), 10, listOf(track(1)))
        downloads.order(Order(ACCOUNT, listOf(file), listOf(COVER), true, "t"), false)
        assertEquals(Outcome.DONE, downloads.run(Session(client, false)))
        assertEquals("file 1", File(store.folder, key(1)).readText())
        assertEquals("cover", File(store.folder, COVER).readText())
        // The server closes every connection: two requests for the access, the cover and the file.
        assertEquals(4, sockets.made)
        assertEquals(setOf("server.invalid"), looked.toSet())
    }

    // @scenario offline > Metered connections > Wi-Fi left during a download
    @Test
    fun aFileThatANetworkLeftInTheMiddleGoesOnWithTheMissingPart() {
        val session = session()
        val part = File(folder().folder, key(1) + ".part")
        world.answers[key(1)] = ArrayDeque(
            listOf(
                Answer(200, "file".encodeToByteArray(), mapOf("ETag" to "\"1\""), "cut", after = {
                    waitFor { part.length() == 4L }
                    // As the system does when the job's network does not suit any more.
                    session.cancel()
                }),
                Answer(206, " 1", mapOf("Content-Range" to "bytes 4-5/6")),
            ),
        )
        order(1)
        assertEquals(Outcome.RETRY, downloads.run(session))
        assertNull(stored(1))
        assertNull(downloads.state()?.ended)
        assertEquals(Outcome.DONE, run())
        assertEquals("file 1", stored(1))
        val ranges = world.server.requests.filter { key(1) in it.path }.map { it.range }
        assertEquals(listOf(null, "bytes=4-"), ranges)
    }

    @Test
    fun aNetworkThatStopsToSuitEndsTheRunAndTheNextGoesOn() {
        val held = CountDownLatch(1)
        val release = CountDownLatch(1)
        world.gate = {
            held.countDown()
            release.await(10, TimeUnit.SECONDS)
        }
        order(1)
        val session = session()
        var outcome: Outcome? = null
        val job = thread { outcome = downloads.run(session) }
        assertTrue(held.await(10, TimeUnit.SECONDS))
        session.cancel()
        job.join(10_000)
        release.countDown()
        world.gate = {}
        assertEquals(Outcome.RETRY, outcome)
        assertNull(downloads.state()?.ended)
        assertEquals(Outcome.DONE, run())
        assertEquals("file 1", stored(1))
    }

    @Test
    fun theServicePausesWithoutASuitableNetworkAndEndsAfterTenMinutes() {
        order(1)
        var time = 0L
        val waits = mutableListOf<Long>()
        ServiceLoop(
            downloads,
            object : Networks {
                override fun await(timeoutMs: Long): Session? {
                    waits.add(timeoutMs)
                    time += timeoutMs
                    return null
                }
            },
            { time },
        ) { time += it }.run()
        assertEquals(listOf(ServiceLoop.PATIENCE_MS), waits)
        assertNull(downloads.state()?.ended)
    }

    @Test
    fun theServiceTriesAFailingServerAgainAndGivesUp() {
        world.answers[key(1)] = ArrayDeque(List(100) { Answer(200, "", framing = "cut") })
        order(1)
        var time = 0L
        val pauses = mutableListOf<Long>()
        ServiceLoop(
            downloads,
            object : Networks {
                override fun await(timeoutMs: Long) = session()
            },
            { time },
        ) {
            pauses.add(it)
            time += it
        }.run()
        assertEquals(listOf(5_000L, 10_000L, 20_000L, 40_000L, 60_000L), pauses.take(5))
        assertTrue(time >= ServiceLoop.PATIENCE_MS && time < ServiceLoop.PATIENCE_MS + ServiceLoop.LAST_RETRY_MS * 2)
        assertNull(downloads.state()?.ended)
    }

    @Test
    fun anOrderThatComesWhileARunEndsIsWorkedOnByIt() {
        order(1)
        var late = true
        downloads.addListener {
            if (late && downloads.state()?.ended == Ended.DONE) {
                late = false
                order(2)
            }
        }
        assertEquals(Outcome.DONE, run())
        assertFalse(late)
        assertEquals(Ended.DONE, downloads.state()?.ended)
        assertEquals("file 2", File(folder().folder, key(2)).readText())
    }

    @Test
    fun theServiceEndsWhenTheOrderIsDone() {
        order(1)
        ServiceLoop(
            downloads,
            object : Networks {
                override fun await(timeoutMs: Long) = session()
            },
            { 0 },
        ) {}.run()
        assertEquals(Ended.DONE, downloads.state()?.ended)
    }

    @Test
    fun theInterfaceIsAnsweredOnlyForAStoredNameOfTheAppsOwnOrigin() {
        val app = "https://localhost"
        assertEquals(COVER, offlineName("GET", "$app/_offline/$COVER", app))
        assertEquals(key(1), offlineName("GET", "$app/_offline/${key(1)}", app))
        for (url in listOf(
            "$app/_offline/order.json",
            "$app/_offline/$ACCOUNT.list.json",
            "$app/_offline/../$COVER",
            "$app/_offline/%2e%2e%2f$COVER",
            "$app/_offline/$COVER?x=1",
            "$app/_offline/$COVER/",
            "$app/_offline/",
            "$app/$COVER",
            "https://example.org/_offline/$COVER",
        )) {
            assertNull(url, offlineName("GET", url, app))
        }
        assertNull(offlineName("POST", "$app/_offline/$COVER", app))
    }

    @Test
    fun aListThatCannotBeWrittenEndsTheOrder() {
        order(1)
        File(folder().folder, "$ACCOUNT.list.json").writeText("no list")
        assertEquals(Outcome.DONE, run())
        assertEquals(Ended.WRITE_FAILED, downloads.state()?.ended)
    }

    @Test
    fun theStateOfARunningJobSaysSo() {
        order(1)
        var seen: OrderState? = null
        world.gate = { waitFor { downloads.state()?.active == true }.also { seen = downloads.state() } }
        run()
        assertTrue(seen!!.active && seen!!.unfinished)
    }
}
