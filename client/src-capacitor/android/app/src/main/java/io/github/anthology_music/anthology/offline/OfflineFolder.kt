package io.github.anthology_music.anthology.offline

import io.github.anthology_music.anthology.player.FileKeys
import okhttp3.Call
import okhttp3.HttpUrl
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import org.json.JSONException
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.io.InputStream
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicLong

/** What the current order names (design of change android-offline, decision 3). */
fun interface OrderedFiles {
    /** File keys and image IDs. */
    fun names(): Set<String>
}

/** What the player has loaded: the files of its current and its prepared entry. */
fun interface LoadedFiles {
    fun names(): Set<String>
}

/**
 * The files of the offline content of one server, with the same names and rules as `store.rs` of
 * the desktop app: `<key>` for complete files, `<key>.part` with `<key>.part.json` (entity tag)
 * for others, `<image ID>` for covers, and per account its list and what [AccountStore] keeps.
 *
 * Downloads, the interface and the player use it at the same time; there is one per folder
 * ([OfflineFolders]). Which files are complete is held in memory, so that reading it never waits.
 */
class OfflineFolder(
    val folder: File,
    private val space: Space = Space(),
    private val rename: (File, File) -> Unit = ::atomicRename,
) {
    @Volatile
    var ordered = OrderedFiles { emptySet() }

    @Volatile
    var loaded = LoadedFiles { emptySet() }

    /** Held for lists, removal and the start and end of downloads. */
    private val lock = Object()
    private val complete: MutableSet<String> = ConcurrentHashMap.newKeySet()
    private val running = mutableMapOf<String, Call?>()
    private val cancelled = mutableSetOf<String>()
    private val accounts = ConcurrentHashMap<String, AccountStore>()
    private val completeChanges = AtomicLong()

    /** Counts the files that have come and gone. */
    internal val changes: Long get() = completeChanges.get()

    /** Set when the server changes: nothing is written any more. */
    @Volatile
    var closed = false
        private set

    init {
        complete.addAll(folder.list().orEmpty().filter { Names.isFileName(it) && File(folder, it).isFile })
    }

    /** The one store of this account. */
    fun account(account: String): AccountStore {
        if (!Names.isUuid(account)) throw StoreFailure(StoreFailure.REFUSED_PATH)
        return accounts.getOrPut(account) { AccountStore(this, account) }
    }

    /** The complete file of this name, or null. */
    fun file(name: String): File? = if (name in complete) File(folder, name) else null

    /** The address of the complete file of this name, or null. */
    fun address(name: String): String? = if (name in complete) File(folder, name).toURI().toString() else null

    /** What is on the device: complete files and started ones, by name with their size. */
    fun files(): Pair<Map<String, Long>, Map<String, Long>> {
        val all = folder.listFiles().orEmpty().filter { it.isFile }
        val whole = all.filter { Names.isFileName(it.name) }.associate { it.name to it.length() }
        val started = all.filter { it.name.endsWith(PART) && Names.isFileName(it.name.removeSuffix(PART)) }
            .associate { it.name.removeSuffix(PART) to it.length() }
        return whole to started
    }

    fun freeSpace(): Long {
        create()
        return space.available(folder)
    }

    /**
     * Delete every file, started download and cover that no account's list names and that is not
     * in `playing`, loaded by the player, named by the order or being downloaded. A list that
     * cannot be read stops it: nothing may cost another account its files.
     */
    fun removeUnused(playing: Set<String>) = synchronized(lock) {
        val entries = folder.list().orEmpty()
        val used = (playing + loaded.names() + ordered.names() + running.keys).toMutableSet()
        entries.filter { it.endsWith(LIST) }.forEach { used.addAll(readList(File(folder, it))?.names().orEmpty()) }
        for (entry in entries) {
            val name = entry.removeSuffix(ETAG).removeSuffix(PART)
            if (!Names.isFileName(name) || name in used) continue
            if (entry == name && complete.remove(name)) completeChanges.incrementAndGet()
            delete(File(folder, entry))
        }
    }

    /** Remove the lists of every account but this one. Their outboxes and plays stay. */
    fun removeOtherLists(account: String) = synchronized(lock) {
        val own = account(account).listName
        folder.list().orEmpty().filter { it.endsWith(LIST) && it != own }.forEach {
            delete(File(folder, it))
            accounts[it.removeSuffix(LIST)]?.forgetList()
        }
    }

    /** Take a file that cannot be read away; the next sync fetches it again. */
    internal fun drop(name: String) = synchronized(lock) {
        // Only a complete file: a started one may just be downloaded.
        if (complete.remove(name)) {
            completeChanges.incrementAndGet()
            File(folder, name).delete()
        }
    }

    /**
     * Fetch `url` into the file `name`, going on where an earlier try stopped. The file appears
     * under its name only when it is complete: the server named a length and exactly that many
     * bytes arrived. No redirect is followed; `progress` gets bytes and total. Blocks.
     * Errors are not logged: they name the signed address.
     */
    fun download(client: OkHttpClient, url: HttpUrl, name: String, progress: (Long, Long) -> Unit = { _, _ -> }) {
        if (!Names.isFileName(name)) throw StoreFailure(StoreFailure.REFUSED_PATH)
        synchronized(lock) {
            if (closed) throw StoreFailure(StoreFailure.CANCELLED)
            if (name in complete) return
            if (name in running) throw StoreFailure(StoreFailure.BUSY)
            running[name] = null
        }
        try {
            fetch(client, url, name, progress)
        } finally {
            synchronized(lock) {
                running.remove(name)
                cancelled.remove(name)
                lock.notifyAll()
            }
        }
    }

    fun cancel(name: String) = synchronized(lock) {
        if (name in running) {
            cancelled.add(name)
            running[name]?.cancel()
        }
    }

    /** End every download and let nothing be written any more; returns when all files are closed. */
    fun close() {
        synchronized(lock) {
            closed = true
            while (running.isNotEmpty()) {
                running.values.forEach { it?.cancel() }
                lock.wait(CLOSE_WAIT_MS)
            }
            complete.clear()
            completeChanges.incrementAndGet()
        }
        accounts.values.forEach { it.close() }
    }

    private fun fetch(client: OkHttpClient, url: HttpUrl, name: String, progress: (Long, Long) -> Unit) {
        create()
        space.check(folder, 0)
        // Without the entity tag nobody can say whether the rest still belongs to the part.
        val tag = readTag(name)
        val have = if (tag != null) part(name).length() else 0
        // A compressed answer would name no length.
        val request = Request.Builder().url(url).header("Accept-Encoding", "identity")
        if (tag != null && have > 0) request.header("Range", "bytes=$have-").header("If-Range", tag)
        // The download stays with the server it was sent to.
        val direct = client.newBuilder().followRedirects(false).followSslRedirects(false).build()
        val call = direct.newCall(request.build())
        synchronized(lock) {
            if (closed || name in cancelled) throw StoreFailure(StoreFailure.CANCELLED)
            running[name] = call
        }
        val lost = {
            StoreFailure(if (call.isCanceled()) StoreFailure.CANCELLED else StoreFailure.CONNECTION_LOST)
        }
        val response = try {
            call.execute()
        } catch (_: IOException) {
            throw lost()
        }
        response.use { receive(it, name, have, progress, lost) }
    }

    private fun receive(
        response: Response,
        name: String,
        have: Long,
        progress: (Long, Long) -> Unit,
        lost: () -> StoreFailure,
    ) {
        val code = response.code
        if (code in 300..399) throw StoreFailure(StoreFailure.REDIRECTED)
        val body = response.body!!
        val start: Long
        val total: Long
        if (code == 200) {
            start = 0
            total = body.contentLength().takeIf { it >= 0 } ?: throw StoreFailure(StoreFailure.NOT_READY)
        } else if (code == 206 && have > 0) {
            val range = contentRange(response)
            if (range == null || range.second <= have || range.first != "$have-${range.second - 1}") {
                changed(name)
            }
            start = have
            total = range.second
        } else if (code == 416 && have > 0) {
            if (contentRange(response)?.second != have) changed(name)
            finish(name)
            return
        } else {
            throw StoreFailure(StoreFailure.HTTP_STATUS)
        }
        space.check(folder, total - start)

        if (start == 0L) {
            // A weak tag does not say that the bytes are the same.
            val tag = response.header("ETag")?.takeUnless { it.startsWith("W/") }
            // The old tag goes before the old bytes and the new one comes after them.
            discardPart(name)
            writing { part(name).createNewFile() }
            if (tag != null) replace(File(folder, name + ETAG), JSONObject().put(TAG, tag).toString())
        }
        val received = writing { FileOutputStream(part(name), true) }.use { out ->
            copy(body.byteStream(), out, name, start, total, progress, lost)
        }
        if (received != total) throw lost()
        finish(name)
    }

    private fun copy(
        from: InputStream,
        out: FileOutputStream,
        name: String,
        start: Long,
        total: Long,
        progress: (Long, Long) -> Unit,
        lost: () -> StoreFailure,
    ): Long {
        var received = start
        var looked = start
        val block = ByteArray(BLOCK)
        progress(received, total)
        while (true) {
            val read = try {
                from.read(block)
            } catch (_: IOException) {
                throw lost()
            }
            if (read < 0) return received
            if (received + read > total) changed(name)
            if (received + read - looked >= LOOK_EVERY) {
                space.check(folder, read.toLong())
                looked = received + read
            }
            writing { out.write(block, 0, read) }
            received += read
            progress(received, total)
        }
    }

    private fun finish(name: String) {
        writing { FileOutputStream(part(name), true).use { it.fd.sync() } }
        synchronized(lock) {
            if (closed) throw StoreFailure(StoreFailure.CANCELLED)
            writing { rename(part(name), File(folder, name)) }
            File(folder, name + ETAG).delete()
            complete.add(name)
            completeChanges.incrementAndGet()
        }
    }

    private fun changed(name: String): Nothing {
        discardPart(name)
        throw StoreFailure(StoreFailure.CHANGED)
    }

    private fun part(name: String) = File(folder, name + PART)

    private fun discardPart(name: String) {
        File(folder, name + ETAG).delete()
        part(name).delete()
    }

    private fun readTag(name: String): String? = try {
        JSONObject(File(folder, name + ETAG).readText()).getString(TAG)
    } catch (_: IOException) {
        null
    } catch (_: JSONException) {
        null
    }

    private fun create() {
        if (closed) throw StoreFailure(StoreFailure.UNAVAILABLE)
        if (!folder.isDirectory && !folder.mkdirs() && !folder.isDirectory) {
            throw StoreFailure(StoreFailure.WRITE_FAILED)
        }
    }

    /** Replaced as a whole: after a crash it is the old one or the new one. */
    internal fun replace(file: File, content: String) {
        create()
        val temporary = File(file.path + ".new")
        writing {
            FileOutputStream(temporary).use {
                it.write(content.encodeToByteArray())
                it.fd.sync()
            }
            rename(temporary, file)
        }
    }

    internal fun delete(file: File) {
        if (!file.delete() && file.exists()) throw StoreFailure(StoreFailure.WRITE_FAILED)
    }

    /** Null for a missing file; one that cannot be read or understood is an error. */
    internal fun <T> readFile(file: File, understand: (String) -> T): T? {
        if (!file.exists()) return null
        return try {
            understand(file.readText())
        } catch (_: IOException) {
            throw StoreFailure(StoreFailure.UNAVAILABLE)
        } catch (_: JSONException) {
            throw StoreFailure(StoreFailure.UNAVAILABLE)
        }
    }

    private fun readList(file: File): OfflineList? = readFile(file, OfflineList::read)

    /** Run `change` while no list changes and nothing is removed. */
    internal fun <T> exclusively(change: () -> T): T = synchronized(lock) { change() }

    /**
     * What the interface writes over `before`: a key that the order names is not taken out of the
     * list. Where both places of a track are taken by other keys, the order alone keeps the file.
     */
    internal fun keepOrdered(before: OfflineList, list: OfflineList): OfflineList {
        val names = ordered.names()
        val tracks = list.tracks.toMutableMap()
        for ((track, old) in before.tracks) {
            var keys = tracks[track] ?: FileKeys(null, null)
            for ((key, stored) in listOf(old.stored to true, old.wanted to false)) {
                if (key == null || key !in names || key == keys.stored || key == keys.wanted) continue
                // `stored` says that the file is there.
                if (keys.stored == null && (stored || (keys.wanted != null && key in complete))) {
                    keys = keys.copy(stored = key)
                } else if (keys.wanted == null) {
                    keys = keys.copy(wanted = key)
                }
            }
            if (keys.stored != null || keys.wanted != null) tracks[track] = keys
        }
        return OfflineList(tracks, list.covers + before.covers.filter { it in names })
    }

    private inline fun <T> writing(block: () -> T): T = try {
        block()
    } catch (_: IOException) {
        throw StoreFailure(StoreFailure.WRITE_FAILED)
    }

    private fun contentRange(response: Response): Pair<String, Long>? {
        val value = response.header("Content-Range")?.removePrefixOrNull("bytes ") ?: return null
        val total = value.substringAfter('/', "").toLongOrNull() ?: return null
        return value.substringBefore('/') to total
    }

    private fun String.removePrefixOrNull(prefix: String) = if (startsWith(prefix)) removePrefix(prefix) else null

    internal companion object {
        const val PART = ".part"
        const val ETAG = ".part.json"
        const val LIST = ".list.json"
        private const val TAG = "etag"

        /** Bytes written between two looks at the free space. */
        const val LOOK_EVERY = 4L * 1024 * 1024
        private const val BLOCK = 64 * 1024
        private const val CLOSE_WAIT_MS = 100L

        fun atomicRename(from: File, to: File) {
            Files.move(from.toPath(), to.toPath(), StandardCopyOption.ATOMIC_MOVE)
        }
    }
}
