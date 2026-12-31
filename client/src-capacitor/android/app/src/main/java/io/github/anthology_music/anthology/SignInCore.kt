package io.github.anthology_music.anthology

import org.json.JSONException
import org.json.JSONObject
import java.util.concurrent.CompletableFuture
import java.util.concurrent.Executor

/** Encrypts with a key that never leaves where it is; both fail by throwing. */
interface Sealer {
    fun seal(text: String): String

    fun open(sealed: String): String
}

/** Where the sealed token lies. */
interface SealedStore {
    fun read(): String?

    fun write(sealed: String?)
}

/** The server's answer to a renewal. */
data class Renewal(val status: Int, val body: String)

data class StoredSignIn(val value: String?, val available: Boolean)

/**
 * The refresh token of the app (spec: client-apps, Safe storage of the sign-in) and its renewal
 * (design of change android-app, decision 6). A renewal stores the new token before anyone
 * hears of it, so that an interface that is ended meanwhile does not leave the replaced one
 * behind: once anything of the new sign-in was used, the server would take that one for stolen
 * and sign the device out. One renewal runs at a time, and reading waits for it.
 *
 * `send` asks the server with a token; null or a failure: no answer.
 */
class SignInCore(
    private val sealer: Sealer,
    private val store: SealedStore,
    private val background: Executor,
    /** Why a renewal got no answer, for the log. */
    private val failed: (Throwable) -> Unit = {},
    private val send: (String) -> Renewal?,
) {
    private var token: String? = null
    private var read = false

    /** Counts what the interface did: a renewal from before does not undo it. */
    private var generation = 0
    private var running: CompletableFuture<Renewal?>? = null

    fun get(): CompletableFuture<StoredSignIn> {
        val pending = synchronized(this) { running } ?: CompletableFuture.completedFuture(null)
        return pending.handle { _, _ -> synchronized(this) { StoredSignIn(current(), works()) } }
    }

    /** Whether the token is kept beyond the end of the app. */
    @Synchronized
    fun set(value: String): Boolean {
        generation++
        return keep(value)
    }

    @Synchronized
    fun delete() {
        generation++
        token = null
        read = true
        store.write(null)
    }

    /** Null: no answer. */
    @Synchronized
    fun renew(): CompletableFuture<Renewal?> {
        running?.let { return it }
        val used = current() ?: return CompletableFuture.completedFuture(Renewal(SIGNED_OUT, ""))
        val asked = generation
        val renewal = CompletableFuture<Renewal?>()
        running = renewal
        background.execute {
            val answer = runCatching { send(used) }.onFailure(failed).getOrNull()
            synchronized(this) {
                if (answer?.status == 200 && asked == generation) newToken(answer.body)?.let(::keep)
                running = null
            }
            renewal.complete(answer)
        }
        return renewal
    }

    private fun newToken(body: String): String? = try {
        JSONObject(body).opt("refresh_token") as? String
    } catch (_: JSONException) {
        null
    }

    private fun current(): String? {
        if (!read) {
            read = true
            token = store.read()?.let { sealed ->
                // A key that is gone leaves nothing that could still be read.
                runCatching { sealer.open(sealed) }.onFailure { store.write(null) }.getOrNull()
            }
        }
        return token
    }

    private fun keep(value: String): Boolean {
        token = value
        read = true
        return runCatching { store.write(sealer.seal(value)) }
            // The one before must not be used again.
            .onFailure { store.write(null) }
            .isSuccess
    }

    private fun works(): Boolean = runCatching { sealer.open(sealer.seal(PROBE)) == PROBE }.getOrDefault(false)

    private companion object {
        const val SIGNED_OUT = 401
        const val PROBE = "probe"
    }
}
