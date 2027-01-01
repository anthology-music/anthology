package io.github.anthology_music.anthology

import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.provider.DocumentsContract
import android.provider.OpenableColumns
import android.util.Base64
import android.webkit.MimeTypeMap
import androidx.activity.result.ActivityResult
import com.getcapacitor.JSObject
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.ActivityCallback
import com.getcapacitor.annotation.CapacitorPlugin
import java.io.IOException
import kotlin.concurrent.thread

/** Saving through the system's dialog, which chooses place and name (platform/androidSave.ts). */
@CapacitorPlugin(name = "Save")
class SavePlugin : Plugin() {
    private val client by lazy { Saving.client() }

    /** `id`, `path` below the server's address, `name`. */
    @PluginMethod
    fun url(call: PluginCall) = choose(call)

    /** `name` and `data` in Base64, for a file the interface made itself. */
    @PluginMethod
    fun bytes(call: PluginCall) = choose(call)

    private fun choose(call: PluginCall) {
        val name = call.getString("name") ?: return answer(call, "failed")
        val extension = name.substringAfterLast('.', "").lowercase()
        val intent = Intent(Intent.ACTION_CREATE_DOCUMENT)
            .addCategory(Intent.CATEGORY_OPENABLE)
            .setType(MimeTypeMap.getSingleton().getMimeTypeFromExtension(extension) ?: "application/octet-stream")
            .putExtra(Intent.EXTRA_TITLE, name)
        startActivityForResult(call, intent, "chosen")
    }

    @ActivityCallback
    private fun chosen(call: PluginCall?, result: ActivityResult) {
        if (call == null) return
        val document = result.data?.data
        if (result.resultCode != Activity.RESULT_OK || document == null) return answer(call, "cancelled")
        thread {
            val saved = if (call.methodName == "url") download(call, document) else write(call, document)
            // Nothing half a file stays behind.
            if (!saved) delete(document)
            answer(call, if (saved) "saved" else "failed")
        }
    }

    private fun download(call: PluginCall, document: Uri): Boolean {
        val url = Saving.address(ServerStore(context).url(), call.getString("path").orEmpty()) ?: return false
        val name = nameOf(document) ?: call.getString("name").orEmpty()
        var told = 0L
        val open = { context.contentResolver.openOutputStream(document, "wt") }
        return Saving.download(client, url, open) { received, total ->
            val now = System.currentTimeMillis()
            if (now - told >= PROGRESS_MS || received == total) {
                told = now
                val progress = JSObject().put("id", call.getString("id")).put("name", name).put("received", received)
                total?.let { progress.put("total", it) }
                notifyListeners("progress", progress)
            }
        }
    }

    private fun write(call: PluginCall, document: Uri): Boolean = try {
        val data = Base64.decode(call.getString("data").orEmpty(), Base64.DEFAULT)
        context.contentResolver.openOutputStream(document, "wt")?.use { it.write(data) } != null
    } catch (_: IOException) {
        false
    } catch (_: IllegalArgumentException) {
        false
    }

    /** As the user named it. */
    private fun nameOf(document: Uri): String? =
        context.contentResolver.query(document, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use {
            if (it.moveToFirst()) it.getString(0) else null
        }

    /**
     * After a pause: Android's downloads note the end of writing a little later, and crash if the
     * file is gone by then. An app that has just used them is ended along with them.
     */
    private fun delete(document: Uri) {
        Thread.sleep(SETTLE_MS)
        runCatching { DocumentsContract.deleteDocument(context.contentResolver, document) }
    }

    private fun answer(call: PluginCall, result: String) {
        call.resolve(JSObject().put("result", result))
    }

    private companion object {
        const val PROGRESS_MS = 200L
        const val SETTLE_MS = 2_000L
    }
}
