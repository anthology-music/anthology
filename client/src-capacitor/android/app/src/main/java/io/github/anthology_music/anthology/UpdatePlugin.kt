package io.github.anthology_music.anthology

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInfo
import android.content.pm.PackageInstaller
import android.content.pm.PackageManager
import android.content.pm.Signature
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import androidx.core.content.IntentCompat
import androidx.core.net.toUri
import com.getcapacitor.JSObject
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.CapacitorPlugin
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.util.concurrent.Executors

/** A file that passed the checks, in the app's private storage, and what was checked. */
private data class CheckedFile(val file: File, val sha256: String)

/**
 * What outlives the interface, which may be loaded anew at any time: the downloaded file and the
 * installation that waits for the system's answer.
 */
private object Updates {
    /** One download or installation at a time. */
    val work = Executors.newSingleThreadExecutor()

    @Volatile
    var ready: CheckedFile? = null

    /** The session that was handed to the system, and who is told how it ended. */
    var session: Int? = null
    var ended: ((failure: String) -> Unit)? = null

    /** The question was put in front of the user and has no answer yet. */
    var asked = false

    /** The system's question, until the app is in front and can show it. */
    var question: Intent? = null
    var show: ((Intent) -> Boolean)? = null

    private var cleaned = false

    /** Once per process: what an earlier run left is no longer wanted. */
    @Synchronized
    fun cleanUp(context: Context) {
        if (cleaned) return
        cleaned = true
        folder(context).deleteRecursively()
        val installer = context.packageManager.packageInstaller
        installer.mySessions.forEach { runCatching { installer.abandonSession(it.sessionId) } }
    }

    fun folder(context: Context) = File(context.cacheDir, "update")

    fun ask(question: Intent) {
        asked = show?.invoke(question) == true
        if (!asked) this.question = question
    }

    /**
     * The app was started again, which removes the question from above it without an answer of the
     * system: it ends as declined. The session stays, in case it installs all the same; the next
     * one abandons it.
     */
    fun dismissed() {
        if (!asked) return
        asked = false
        session = null
        val told = ended
        ended = null
        told?.invoke(UpdateFailure.CANCELLED)
    }

    /** The system's answer about a session; an installed app is ended before it gets one. */
    fun answered(context: Context, id: Int, status: Int) {
        if (id != session) return
        session = null
        question = null
        asked = false
        ready = null
        folder(context).deleteRecursively()
        val told = ended
        ended = null
        if (status != PackageInstaller.STATUS_SUCCESS) told?.invoke(failureOf(status))
    }
}

/** How a session that did not install anything ends for the interface. */
fun failureOf(status: Int): String = if (status == PackageInstaller.STATUS_FAILURE_ABORTED) {
    UpdateFailure.CANCELLED
} else {
    UpdateFailure.FAILED
}

/**
 * The app updates itself from its server (change android-app, decision 9; platform/android.ts).
 * The download is checked here; the system asks the user before it installs.
 */
@CapacitorPlugin(name = "Update")
class UpdatePlugin : Plugin() {
    private var visible = false
    private val main = Handler(Looper.getMainLooper())

    override fun load() {
        val app = context.applicationContext
        Updates.work.execute { Updates.cleanUp(app) }
        Updates.show = { question ->
            visible.also { if (it) activity.startActivity(question) }
        }
    }

    override fun handleOnStart() {
        visible = true
        Updates.question?.let {
            Updates.question = null
            Updates.asked = true
            activity.startActivity(it)
        }
    }

    override fun handleOnNewIntent(intent: Intent) {
        super.handleOnNewIntent(intent)
        Updates.dismissed()
    }

    override fun handleOnStop() {
        visible = false
    }

    override fun handleOnDestroy() {
        Updates.show = null
    }

    @PluginMethod
    fun state(call: PluginCall) {
        val answer = JSObject().put("package", UpdateDownload.PACKAGE)
        answer.put("blocked", if (mayInstall()) JSONObject.NULL else "permission")
        call.resolve(answer)
    }

    /** The system's switch "Install unknown apps" of this app. */
    @PluginMethod
    fun allowInstalls(call: PluginCall) {
        val app = Uri.fromParts("package", context.packageName, null)
        activity.startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, app))
        call.resolve()
    }

    /** Fetch and check the server's version; nothing is installed. */
    @PluginMethod
    fun download(call: PluginCall) {
        val token = call.getString("token") ?: return fail(call, UpdateFailure.FAILED)
        val app = context.applicationContext
        Updates.work.execute {
            Updates.ready = null
            val folder = Updates.folder(app)
            folder.deleteRecursively()
            try {
                call.resolve(fetch(app, folder, token))
            } catch (failure: UpdateFailure) {
                folder.deleteRecursively()
                fail(call, failure.code)
            } catch (_: RuntimeException) {
                folder.deleteRecursively()
                fail(call, UpdateFailure.FAILED)
            }
        }
    }

    private fun fetch(app: Context, folder: File, token: String): JSObject {
        val server = ServerStore(app).url() ?: throw UpdateFailure(UpdateFailure.UNAVAILABLE)
        val installed = installed(app)
        val download = UpdateDownload()
        val offer = download.ask(server, installed.versionName.orEmpty(), token) ?: return JSObject()
        if (!folder.mkdirs()) throw UpdateFailure(UpdateFailure.FAILED)
        val file = File(folder, "anthology.apk")
        var told = 0L
        val sha256 = download.fetch(offer, file) { received, total ->
            val now = System.currentTimeMillis()
            if (now - told >= PROGRESS_MS || received == total) {
                told = now
                val progress = JSObject().put("received", received)
                total?.let { progress.put("total", it) }
                notifyListeners("progress", progress)
            }
        }
        if (!UpdateCheck.accepts(installed, read(app, file), offer.version)) {
            throw UpdateFailure(UpdateFailure.REFUSED)
        }
        Updates.ready = CheckedFile(file, sha256)
        return JSObject().put("version", offer.version)
    }

    /** Hand the checked file to the system, which asks the user. Answers only if nothing is installed. */
    @PluginMethod
    fun install(call: PluginCall) {
        val app = context.applicationContext
        if (!mayInstall()) return fail(call, UpdateFailure.NOT_INSTALLABLE)
        Updates.work.execute {
            val ready = Updates.ready ?: return@execute fail(call, UpdateFailure.FAILED)
            try {
                commit(app, ready) { failure -> fail(call, failure) }
            } catch (failure: UpdateFailure) {
                Updates.ready = null
                Updates.folder(app).deleteRecursively()
                fail(call, failure.code)
            } catch (_: IOException) {
                fail(call, UpdateFailure.FAILED)
            } catch (_: RuntimeException) {
                fail(call, UpdateFailure.FAILED)
            }
        }
    }

    private fun commit(app: Context, ready: CheckedFile, ended: (String) -> Unit) {
        val installer = app.packageManager.packageInstaller
        // A question that was dismissed without an answer leaves its session behind.
        installer.mySessions.forEach { runCatching { installer.abandonSession(it.sessionId) } }
        val params = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL)
        params.setAppPackageName(app.packageName)
        params.setSize(ready.file.length())
        // The user agrees to every update (spec: client-apps).
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            params.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_REQUIRED)
        }
        val id = installer.createSession(params)
        var committed = false
        try {
            installer.openSession(id).use { session ->
                val written = session.openWrite("anthology.apk", 0, ready.file.length()).use { out ->
                    val digest = ready.file.inputStream().use { UpdateDownload.copy(it, out) }
                    session.fsync(out)
                    digest
                }
                // The bytes the system gets are the ones that were checked.
                if (written != ready.sha256) throw UpdateFailure(UpdateFailure.REFUSED)
                Updates.session = id
                Updates.ended = ended
                session.commit(answer(app, id).intentSender)
                committed = true
            }
        } finally {
            if (!committed) runCatching { installer.abandonSession(id) }
        }
    }

    /** Only the system's installer gets it, and it reaches nothing but our own receiver. */
    private fun answer(app: Context, id: Int): PendingIntent {
        val intent = Intent(app, UpdateReceiver::class.java).setData("anthology-update:$id".toUri())
        val mutable = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) PendingIntent.FLAG_MUTABLE else 0
        return PendingIntent.getBroadcast(app, id, intent, PendingIntent.FLAG_UPDATE_CURRENT or mutable)
    }

    private fun mayInstall() = context.packageManager.canRequestPackageInstalls()

    private fun installed(app: Context): Apk = apkOf(app.packageManager.getPackageInfo(app.packageName, signing()))!!

    private fun read(app: Context, file: File): Apk? =
        app.packageManager.getPackageArchiveInfo(file.path, signing())?.let(::apkOf)

    @Suppress("DEPRECATION")
    private fun signing(): Int = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
        PackageManager.GET_SIGNING_CERTIFICATES
    } else {
        PackageManager.GET_SIGNATURES
    }

    @Suppress("DEPRECATION")
    private fun apkOf(info: PackageInfo): Apk? {
        val certificates: Array<Signature>? = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            info.signingInfo?.apkContentsSigners
        } else {
            info.signatures
        }
        val code = if (Build.VERSION.SDK_INT >=
            Build.VERSION_CODES.P
        ) {
            info.longVersionCode
        } else {
            info.versionCode.toLong()
        }
        return Apk(
            info.packageName ?: return null,
            info.versionName,
            code,
            certificates.orEmpty().map { UpdateCheck.fingerprint(it.toByteArray()) }.toSet(),
        )
    }

    private fun fail(call: PluginCall, code: String) {
        main.post { call.reject(code, code) }
    }

    private companion object {
        const val PROGRESS_MS = 200L
    }
}

/** Hears from the system's installer. Not exported: nothing else can reach it. */
class UpdateReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val id = intent.getIntExtra(PackageInstaller.EXTRA_SESSION_ID, -1)
        val status = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)
        if (status != PackageInstaller.STATUS_PENDING_USER_ACTION) return Updates.answered(context, id, status)
        if (id != Updates.session) return
        IntentCompat.getParcelableExtra(intent, Intent.EXTRA_INTENT, Intent::class.java)?.let(Updates::ask)
    }
}
