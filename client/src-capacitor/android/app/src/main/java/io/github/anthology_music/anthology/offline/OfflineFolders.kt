package io.github.anthology_music.anthology.offline

import android.content.Context
import java.io.File

/**
 * The folders of the servers below `offline/` in the app's private files, one [OfflineFolder]
 * each. That place is on the phone, never on a memory card, goes with the app and is in no
 * backup (res/xml/data_extraction_rules.xml and backup_rules.xml exclude all files).
 */
class OfflineFolders(private val root: File, private val make: (File) -> OfflineFolder = { OfflineFolder(it) }) {
    private val open = mutableMapOf<String, OfflineFolder>()

    @Synchronized
    fun of(server: String): OfflineFolder = open.getOrPut(folderName(server)) { make(File(root, folderName(server))) }

    /** Delete the folders of every server but this one: what an earlier change has left. */
    @Synchronized
    fun clearOthers(server: String) {
        val keep = folderName(server)
        open.keys.filter { it != keep }.forEach { open.remove(it)?.close() }
        root.listFiles().orEmpty().filter { it.name != keep }.forEach(::delete)
    }

    /** The server changes: every download ends, and files, lists, plays and queues go. */
    @Synchronized
    fun clear() {
        open.values.forEach { it.close() }
        open.clear()
        delete(root)
    }

    companion object {
        private var shared: OfflineFolders? = null

        /** The one registry of the app's process. */
        @Synchronized
        fun of(context: Context): OfflineFolders =
            shared ?: OfflineFolders(File(context.applicationContext.filesDir, "offline")).also { shared = it }

        /** The name of a server's folder, as `store.rs` makes it (FNV-1a). */
        fun folderName(server: String): String {
            var hash = 0xcbf29ce484222325uL
            for (byte in server.encodeToByteArray()) hash = (hash xor byte.toUByte().toULong()) * 0x100000001b3uL
            return hash.toString(16).padStart(16, '0')
        }

        /** As far as possible; a link is removed, not followed. */
        private fun delete(file: File) {
            if (!java.nio.file.Files.isSymbolicLink(file.toPath())) file.listFiles()?.forEach(::delete)
            file.delete()
        }
    }
}
