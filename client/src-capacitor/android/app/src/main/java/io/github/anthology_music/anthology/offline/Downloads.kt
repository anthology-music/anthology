package io.github.anthology_music.anthology.offline

import io.github.anthology_music.anthology.Sealer
import io.github.anthology_music.anthology.player.FileKeys
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.util.concurrent.CopyOnWriteArraySet
import java.util.concurrent.ExecutionException
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import java.util.concurrent.locks.ReentrantLock
import kotlin.concurrent.withLock

/** What starts and ends the system's job or service that calls [Downloads.run]. */
interface Runner {
    /** Schedule it, replacing one that waits or runs. Only while the app is visible. */
    fun start(unmeteredOnly: Boolean, bytes: Long)

    /** A run that works is cancelled before. */
    fun stop()
}

/** How a run ends: nothing more to do, or it has to be tried again later. */
enum class Outcome { DONE, RETRY }

/**
 * The downloads of the Android app (design of change android-offline, decision 3). There is one
 * order at a time, kept next to the files (`order.json`), and one job that works on it. A new
 * order replaces the old one, also an empty one; signing out, another account or server and
 * "Stop" end it, nothing else.
 */
class Downloads(
    /** The store of the server the app belongs to; null while none is chosen. */
    private val store: () -> OfflineFolder?,
    private val server: () -> String?,
    private val sealer: Sealer,
    private val runner: Runner,
    /** What the player has loaded from the store (joined in task 3.1). */
    private val loaded: LoadedFiles = LoadedFiles { emptySet() },
    private val pauseMs: Long = PREPARING_MS,
    private val background: ExecutorService = Executors.newFixedThreadPool(BATCH),
) {
    private val listeners = CopyOnWriteArraySet<() -> Unit>()

    /** `listener` is called on any thread when [state] has changed. */
    fun addListener(listener: () -> Unit) {
        listeners.add(listener)
    }

    fun removeListener(listener: () -> Unit) {
        listeners.remove(listener)
    }

    private fun changed() = listeners.forEach { it() }

    private class Kept(val id: Long, val order: Order, val failed: Map<String, String>, val ended: Ended?)

    private val lock = Object()

    /** Held for a whole run, so that a new one meets no files of the old one. */
    private val running = ReentrantLock()

    /** The folder whose order is in `kept`. */
    private var of: OfflineFolder? = null
    private var kept: Kept? = null

    /** A ticket that could not be sealed lasts as long as the process. */
    private var unsealed: String? = null

    /** "Stop" holds until the app's process is started anew. */
    private var stopped = false
    private var visible = false
    private var session: Session? = null

    /** The names being fetched now, with the bytes received and expected. */
    private val fetching = mutableMapOf<String, Pair<Long, Long>>()

    /** The folder of the server, knowing what the order names and what the player has loaded. */
    fun folder(): OfflineFolder? = synchronized(lock) {
        val found = store()
        if (found !== of || found?.closed == true) {
            of = found
            kept = found?.let(::read)
        }
        found?.ordered = OrderedFiles { synchronized(lock) { kept?.order?.names().orEmpty() } }
        found?.loaded = loaded
        found
    }

    fun state(): OrderState? = synchronized(lock) {
        val folder = folder() ?: return null
        val kept = kept ?: return null
        val order = kept.order
        var received = 0L
        var expected = 0L
        var done = 0
        for (file in order.files) {
            val live = fetching[file.key]
            val there = folder.address(file.key) != null
            expected += live?.second?.takeIf { it > 0 } ?: file.size
            received += if (there) file.size else live?.first ?: 0
            if (there || file.key in kept.failed) done++
        }
        done += order.covers.count { folder.address(it) != null || it in kept.failed }
        OrderState(
            kept.id,
            order.account,
            order.files.size + order.covers.size,
            done,
            received,
            expected,
            session?.cancelled == false,
            order.unmeteredOnly,
            kept.failed,
            kept.ended,
            stopped,
        )
    }

    /**
     * Take a new order. Returns when downloads that it does not name have stopped. The account's
     * list has to be written before. `resume`: the user asked for it ("Sync now"), so what "Stop"
     * has ended goes on.
     */
    fun order(order: Order, resume: Boolean) {
        if (!order.valid()) throw StoreFailure(StoreFailure.REFUSED_PATH)
        val folder = folder() ?: throw StoreFailure(StoreFailure.UNAVAILABLE)
        val networkChanged: Boolean
        synchronized(lock) {
            val before = kept
            if (resume) stopped = false
            networkChanged = before != null && before.order.unmeteredOnly != order.unmeteredOnly
            val next = Kept((before?.id ?: 0) + 1, order, emptyMap(), null)
            write(folder, next)
            kept = next
            if (pending(folder, next).isEmpty()) end(next.id, Ended.DONE)
        }
        cancelOthers(folder, order.names())
        // A job that waits for the other kind of network is replaced.
        schedule(networkChanged)
        changed()
    }

    /** "Stop" of the notification: nothing is downloaded until the app is started anew. */
    fun stop() {
        synchronized(lock) { stopped = true }
        session?.cancel()
        runner.stop()
        changed()
    }

    /** Signed out, or another server: the order is gone. */
    fun cancel() {
        val folder = folder()
        synchronized(lock) {
            folder?.let { runCatching { it.delete(File(it.folder, ORDER)) } }
            kept = null
            unsealed = null
        }
        session?.cancel()
        runner.stop()
        folder?.let { cancelOthers(it, emptySet()) }
        changed()
    }

    /**
     * Whether the app can be seen: only then the system lets a job be scheduled. An unfinished
     * order is scheduled whenever it can be, unless a run works on it: after the app's process
     * ended the system may wait long before it starts the job again.
     */
    fun visible(now: Boolean) {
        synchronized(lock) { visible = now }
        if (now) schedule(false)
    }

    private fun schedule(replace: Boolean) {
        var start: Pair<Boolean, Long>? = null
        var end = false
        synchronized(lock) {
            val folder = folder() ?: return
            val found = kept ?: return
            val busy = session?.cancelled == false
            if (found.ended != null) {
                // A job that still waits has nothing to do.
                end = !busy
            } else if (!stopped && visible && (!busy || replace)) {
                start = found.order.unmeteredOnly to pending(folder, found).sumOf { it.second }
            }
        }
        if (end) runner.stop()
        start?.let { (unmetered, bytes) -> runner.start(unmetered, bytes) }
    }

    /** Covers first, then files: what is neither there nor given up, with its size. */
    private fun pending(folder: OfflineFolder, kept: Kept): List<Pair<String, Long>> {
        fun missing(name: String) = folder.address(name) == null && name !in kept.failed
        return kept.order.covers.filter(::missing).map { it to 0L } +
            kept.order.files.filter { missing(it.key) }.map { it.key to it.size }
    }

    private fun cancelOthers(folder: OfflineFolder, names: Set<String>) {
        synchronized(lock) {
            while (true) {
                val others = fetching.keys.filter { it !in names }
                if (others.isEmpty()) return
                // Asked again and again: one may just be about to begin.
                others.forEach(folder::cancel)
                lock.wait(WAIT_MS)
            }
        }
    }

    // --- the run ---------------------------------------------------------------------------

    /** Work on the order over the session's network. Blocks. */
    fun run(next: Session): Outcome {
        session?.cancel()
        return running.withLock {
            if (next.cancelled) return@withLock Outcome.RETRY
            synchronized(lock) { session = next }
            next.interrupt = { synchronized(lock) { fetching.keys.toList() }.forEach { of?.cancel(it) } }
            changed()
            try {
                var outcome: Outcome
                do outcome = Run(next).work() while (!leave(outcome))
                outcome
            } finally {
                synchronized(lock) { session = null }
                changed()
            }
        }
    }

    /**
     * False if an order came after the run had found nothing more to do: it was not scheduled,
     * because a run was at work.
     */
    private fun leave(outcome: Outcome): Boolean = synchronized(lock) {
        if (outcome == Outcome.DONE && !stopped && kept != null && kept?.ended == null) return false
        session = null
        true
    }

    private class Batch(val id: Long, val order: Order, val names: List<String>)

    private inner class Run(private val session: Session) {
        /** By name: tries that failed for the moment. */
        private val tries = mutableMapOf<String, Int>()

        private var lost = false

        /** Connections lost in a row, without a file stored in between. */
        private var losses = 0
        private var images: Pair<String, Map<String, String>>? = null

        fun work(): Outcome {
            while (true) {
                val folder = folder() ?: return Outcome.DONE
                if (session.cancelled) return if (synchronized(lock) { stopped }) Outcome.DONE else Outcome.RETRY
                val batch = synchronized(lock) {
                    val found = kept?.takeIf { it.ended == null && !stopped } ?: return Outcome.DONE
                    // The switch "only over Wi-Fi" went on while the job runs on mobile data.
                    if (found.order.unmeteredOnly && session.metered) return Outcome.RETRY
                    val names = pending(folder, found).map { it.first }.take(BATCH)
                    if (names.isEmpty()) end(found.id, Ended.DONE)
                    Batch(found.id, found.order, names)
                }
                if (batch.names.isEmpty()) {
                    changed()
                    return Outcome.DONE
                }
                try {
                    if (batch.names.first() in batch.order.covers) covers(folder, batch) else files(folder, batch)
                } catch (_: Refused) {
                    synchronized(lock) { end(batch.id, Ended.REFUSED) }
                } catch (_: IOException) {
                    lost = true
                } catch (_: JSONException) {
                    return retry()
                } catch (_: StoreFailure) {
                    // The list or the order could not be read or written.
                    synchronized(lock) { end(batch.id, Ended.WRITE_FAILED) }
                }
                if (lost && !again()) return retry()
            }
        }

        /**
         * Try a lost connection again at once: what the system is left to retry it may start much
         * later, with the screen off. A network that went cancels the session instead.
         */
        private fun again(): Boolean {
            lost = false
            return ++losses < TRIES && session.sleep(pauseMs)
        }

        private fun retry() = if (synchronized(lock) { stopped }) Outcome.DONE else Outcome.RETRY

        private fun covers(folder: OfflineFolder, batch: Batch) {
            val grant = images ?: ask(batch, emptyList()).getJSONObject("images").let { json ->
                val params = json.getJSONObject("params")
                json.getString("prefix") to params.keys().asSequence().associateWith(params::getString)
            }.also { images = it }
            val wanted = batch.names.filter { it in batch.order.covers }
            together(folder, wanted) { name ->
                val url = address("${grant.first}/$name/$COVER_SIZE")?.newBuilder()
                grant.second.forEach { (key, value) -> url?.addQueryParameter(key, value) }
                fetch(folder, batch.id, name, url?.build())
            }
        }

        private fun files(folder: OfflineFolder, batch: Batch) {
            val wanted = batch.order.files.filter { it.key in batch.names }
            val answer = ask(batch, wanted.map { it.tracks.first() }).getJSONArray("files")
            val found = (0 until answer.length()).map(answer::getJSONObject)
            var preparing = 0
            val ready = mutableMapOf<String, Pair<OrderFile, HttpUrl?>>()
            for (file in wanted) {
                val entry = found.firstOrNull { it.optString("track_id") == file.tracks.first() }
                val status = entry?.optString("status")
                if (status == "preparing") {
                    preparing++
                    continue
                }
                val key = entry?.optString("file_key").orEmpty()
                val path = entry?.optString("url").orEmpty()
                if (status != "ready" || !Names.isFileName(key) || path.isEmpty()) {
                    val reason = entry?.optString("reason").orEmpty()
                    giveUp(batch.id, file.key, reason.ifEmpty { "unknown_track" })
                    continue
                }
                val named = if (key == file.key) file else rename(folder, batch.id, file, key) ?: continue
                ready[named.key] = named to address(path)
            }
            together(folder, ready.keys.toList()) { name ->
                val (file, url) = ready.getValue(name)
                if (fetch(folder, batch.id, name, url)) {
                    losses = 0
                    stored(folder, batch.order.account, file)
                }
            }
            // Everything asked for is being written.
            if (preparing == wanted.size) session.sleep(pauseMs)
        }

        /** Each name in a thread of its own, known as being fetched until it is through. */
        private fun together(folder: OfflineFolder, names: List<String>, work: (String) -> Unit) {
            synchronized(lock) { names.forEach { fetching[it] = 0L to 0L } }
            names.map { name ->
                background.submit {
                    try {
                        // The order may have been replaced since the batch was chosen.
                        val named = synchronized(lock) { name in kept?.order?.names().orEmpty() }
                        if (named && !session.cancelled) work(name)
                    } finally {
                        synchronized(lock) {
                            fetching.remove(name)
                            lock.notifyAll()
                        }
                        changed()
                    }
                }
            }.forEach {
                try {
                    it.get()
                } catch (failed: ExecutionException) {
                    throw failed.cause ?: failed
                }
            }
        }

        /** True if the file is there. */
        private fun fetch(folder: OfflineFolder, id: Long, name: String, url: HttpUrl?): Boolean {
            if (url == null) {
                failedNow(id, name, StoreFailure.HTTP_STATUS)
                return false
            }
            try {
                folder.download(session.client, url, name) { received, total ->
                    synchronized(lock) { fetching[name] = received to total }
                    changed()
                }
                return true
            } catch (failure: StoreFailure) {
                when (failure.code) {
                    StoreFailure.CANCELLED -> Unit

                    StoreFailure.CONNECTION_LOST -> lost = true

                    StoreFailure.DISK_FULL -> synchronized(lock) { end(id, Ended.DISK_FULL) }

                    StoreFailure.NOT_READY, StoreFailure.CHANGED, StoreFailure.BUSY, StoreFailure.HTTP_STATUS ->
                        failedNow(id, name, failure.code)

                    else -> synchronized(lock) { end(id, Ended.WRITE_FAILED) }
                }
                return false
            }
        }

        /** Failed for the moment: given up after the third time. */
        private fun failedNow(id: Long, name: String, reason: String) {
            val count = synchronized(lock) { (tries.getOrDefault(name, 0) + 1).also { tries[name] = it } }
            if (count >= TRIES) giveUp(id, name, reason)
        }

        /** The server names another key than planned: list and order learn it before the file. */
        private fun rename(folder: OfflineFolder, id: Long, file: OrderFile, key: String): OrderFile? =
            synchronized(lock) {
                val found = kept?.takeIf { it.id == id } ?: return null
                val named = file.copy(key = key)
                folder.account(found.order.account).updateList { list ->
                    list.copy(
                        tracks = list.tracks + file.tracks.associateWith {
                            FileKeys(list.tracks[it]?.stored, key)
                        },
                    )
                }
                val order = found.order.copy(files = found.order.files.map { if (it.key == file.key) named else it })
                val next = Kept(found.id, order, found.failed, found.ended)
                write(folder, next)
                kept = next
                named
            }

        /** A complete file is `stored` in the account's list at once. */
        private fun stored(folder: OfflineFolder, account: String, file: OrderFile) {
            folder.account(account).updateList { list ->
                list.copy(
                    tracks = list.tracks.mapValues { (track, keys) ->
                        if (track in file.tracks && keys.wanted == file.key) keys.copy(stored = file.key) else keys
                    },
                )
            }
        }

        private fun address(path: String): HttpUrl? {
            val base = server()?.toHttpUrlOrNull() ?: return null
            // A path of the server only: never another host.
            if (!path.startsWith("/") || path.startsWith("//")) return null
            return base.resolve(path)
        }

        private fun ask(batch: Batch, tracks: List<String>): JSONObject {
            val url = address(PATH) ?: throw IOException("no server")
            val ticket = synchronized(lock) { kept?.takeIf { it.id == batch.id }?.order?.ticket } ?: batch.order.ticket
            val body = JSONObject().put("track_ids", JSONArray(tracks)).toString()
            val request = Request.Builder().url(url).header(HEADER, ticket)
                .post(body.toRequestBody(JSON)).build()
            val direct = session.client.newBuilder().followRedirects(false).followSslRedirects(false).build()
            val answer = session.asking(direct.newCall(request)).execute().use { response ->
                val code = response.code
                if (code == 408 || code == 429 || code >= 500) throw IOException("status $code")
                if (code != 200) throw Refused()
                JSONObject(response.body!!.string())
            }
            // Every answer renews the ticket.
            synchronized(lock) {
                val found = kept?.takeIf { it.id == batch.id }
                val folder = of
                if (found != null && folder != null) {
                    val order = found.order.copy(ticket = answer.getString("ticket"))
                    val next = Kept(found.id, order, found.failed, found.ended)
                    runCatching { write(folder, next) }
                    kept = next
                }
            }
            return answer
        }
    }

    private class Refused : Exception()

    private fun giveUp(id: Long, name: String, reason: String) = synchronized(lock) {
        val found = kept?.takeIf { it.id == id } ?: return@synchronized
        change(Kept(found.id, found.order, found.failed + (name to reason), found.ended))
    }

    /** Must hold `lock`. */
    private fun end(id: Long, how: Ended) {
        val found = kept?.takeIf { it.id == id && it.ended == null } ?: return
        change(Kept(found.id, found.order, found.failed, how))
    }

    /** Must hold `lock`. What cannot be written holds as long as the process. */
    private fun change(next: Kept) {
        kept = next
        of?.let { runCatching { write(it, next) } }
    }

    private fun write(folder: OfflineFolder, kept: Kept) {
        val sealed = runCatching { sealer.seal(kept.order.ticket) }.getOrNull()
        unsealed = if (sealed == null) kept.order.ticket else null
        val failed = JSONObject()
        kept.failed.forEach { (name, reason) -> failed.put(name, reason) }
        val json = kept.order.write().put(ID, kept.id).put(FAILED, failed)
            .putOpt(TICKET, sealed).putOpt(ENDED, kept.ended?.code)
        folder.replace(File(folder.folder, ORDER), json.toString())
    }

    /** An order that cannot be read is none: the next sync brings a new one. */
    private fun read(folder: OfflineFolder): Kept? = runCatching {
        folder.readFile(File(folder.folder, ORDER)) { text ->
            val json = JSONObject(text)
            // Without its key the ticket is gone; the server refuses an empty one.
            val ticket = json.optString(TICKET).takeIf { it.isNotEmpty() }
                ?.let { runCatching { sealer.open(it) }.getOrNull() } ?: unsealed.orEmpty()
            val failed = json.getJSONObject(FAILED)
            val ended = json.optString(ENDED)
            Kept(
                json.getLong(ID),
                Order.read(json, ticket),
                failed.keys().asSequence().associateWith(failed::getString),
                Ended.entries.firstOrNull { it.code == ended },
            ).takeIf { it.order.valid() }
        }
    }.getOrNull()

    companion object {
        /** Files asked for in one request; the server takes no more. */
        const val BATCH = 3

        /** How often a file that failed for the moment is asked for again. */
        const val TRIES = 3

        /** How long to wait before asking again for files that are being prepared. */
        const val PREPARING_MS = 3_000L
        const val PATH = "/api/v1/offline/downloads"
        const val HEADER = "Anthology-Download-Ticket"

        /** The size the interface stores covers in. */
        const val COVER_SIZE = 600
        private const val ORDER = "order.json"
        private const val ID = "id"
        private const val FAILED = "failed"
        private const val ENDED = "ended"
        private const val TICKET = "sealedTicket"
        private const val WAIT_MS = 20L
        private val JSON = "application/json".toMediaType()
    }
}
