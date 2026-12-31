package io.github.anthology_music.anthology

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.concurrent.Executor

/** Seals by writing in front; its key can be lost, and it can refuse. */
private class FakeKey : Sealer {
    var key = 1
    var refuses = false

    override fun seal(text: String): String {
        check(!refuses) { "refused" }
        return "$key:$text"
    }

    override fun open(sealed: String): String {
        check(sealed.startsWith("$key:")) { "the key is gone" }
        return sealed.substringAfter(':')
    }
}

private class FakeStore : SealedStore {
    var sealed: String? = null

    override fun read() = sealed

    override fun write(sealed: String?) {
        this.sealed = sealed
    }
}

/** Runs what is handed to it when the test says so. */
private class Later : Executor {
    private val waiting = mutableListOf<Runnable>()

    override fun execute(command: Runnable) {
        waiting.add(command)
    }

    fun run() = waiting.toList().also { waiting.clear() }.forEach(Runnable::run)
}

class SignInCoreTest {
    private val key = FakeKey()
    private val store = FakeStore()
    private val background = Later()
    private val asked = mutableListOf<String>()
    private var answer: Renewal? = Renewal(200, """{"refresh_token": "new"}""")

    /** As after a start of the app's process. */
    private fun core() = SignInCore(key, store, background) { token ->
        asked.add(token)
        answer
    }

    @Test
    fun `keeps the token sealed beyond the end of the app`() {
        assertTrue(core().set("first"))
        assertEquals("1:first", store.sealed)
        assertEquals(StoredSignIn("first", true), core().get().get())
    }

    // The sign-in page of the same server follows in the interface (test/androidApp.test.ts).
    @Test
    fun `holds nothing once the key is gone`() {
        core().set("first")
        key.key = 2

        val after = core()

        assertEquals(StoredSignIn(null, true), after.get().get())
        assertNull(store.sealed)
    }

    @Test
    fun `keeps a token in memory that cannot be stored, and drops the one before`() {
        val core = core()
        core.set("first")
        key.refuses = true

        assertFalse(core.set("second"))

        assertNull(store.sealed)
        assertEquals(StoredSignIn("second", false), core.get().get())
    }

    @Test
    fun `stores the new token before the renewal is answered`() {
        val core = core()
        core.set("first")
        var storedWhenAnswered: String? = null
        core.renew().thenAccept { storedWhenAnswered = store.sealed }

        background.run()

        assertEquals("1:new", storedWhenAnswered)
        assertEquals(listOf("first"), asked)
    }

    @Test
    fun `makes a reader wait for the renewal and lets callers share it`() {
        val core = core()
        core.set("first")
        val renewal = core.renew()
        val stored = core.get()
        assertTrue(core.renew() === renewal)
        assertFalse(stored.isDone)

        background.run()

        assertEquals("new", stored.get().value)
        assertEquals(listOf("first"), asked)
        assertEquals(answer, renewal.get())
    }

    @Test
    fun `does not bring back what was removed while the renewal ran`() {
        val core = core()
        core.set("first")
        val renewal = core.renew()
        core.delete()

        background.run()

        assertNull(store.sealed)
        assertNull(core.get().get().value)
        assertEquals(answer, renewal.get())
    }

    @Test
    fun `keeps the token when the server refuses or does not answer`() {
        for (failed in listOf(Renewal(401, ""), Renewal(503, ""), null)) {
            val core = core()
            core.set("first")
            answer = failed
            val renewal = core.renew()
            background.run()

            assertEquals(failed, renewal.get())
            assertEquals("1:first", store.sealed)
        }
    }

    @Test
    fun `answers without asking when it holds nothing`() {
        assertEquals(401, core().renew().get()?.status)
        assertEquals(emptyList<String>(), asked)
    }
}
