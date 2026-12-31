package io.github.anthology_music.anthology

import android.content.pm.PackageInstaller
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** Which downloaded .apk may replace the app (spec: client-apps). */
class UpdateCheckTest {
    private val installed = Apk("app", "0.1.1", 1_001_99, setOf("ours"))
    private val update = Apk("app", "0.2.0", 2_000_99, setOf("ours"))

    private fun accepts(downloaded: Apk?, announced: String = "0.2.0") =
        UpdateCheck.accepts(installed, downloaded, announced)

    @Test
    fun `accepts a newer version of the same app with the same certificate`() {
        assertTrue(accepts(update))
    }

    // @scenario client-apps > Updating the app from the server > Foreign or older package on Android
    @Test
    fun `refuses another key, another name, another version and an older one`() {
        assertFalse("another key", accepts(update.copy(signers = setOf("theirs"))))
        assertFalse("a key more", accepts(update.copy(signers = setOf("ours", "theirs"))))
        assertFalse("another name", accepts(update.copy(packageName = "other")))
        assertFalse("another version than announced", accepts(update, announced = "0.3.0"))
        assertFalse("no version", accepts(update.copy(versionName = null)))
        assertFalse("older", accepts(update.copy(versionName = "0.1.0", versionCode = 1_000_99), announced = "0.1.0"))
        assertFalse("the same code", accepts(update.copy(versionCode = installed.versionCode)))
        assertFalse("not an .apk", accepts(null))
    }

    @Test
    fun `refuses a rotated key and a file whose certificate cannot be read`() {
        // The current signer of a rotated package is the new key.
        assertFalse(accepts(update.copy(signers = setOf("rotated"))))
        assertFalse(accepts(update.copy(signers = emptySet())))
        assertFalse(
            UpdateCheck.accepts(installed.copy(signers = emptySet()), update.copy(signers = emptySet()), "0.2.0"),
        )
    }

    @Test
    fun `names a certificate by its SHA-256`() {
        assertEquals(
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
            UpdateCheck.fingerprint("abc".toByteArray()),
        )
    }

    @Test
    fun `ends as cancelled only when the user declines`() {
        assertEquals("cancelled", failureOf(PackageInstaller.STATUS_FAILURE_ABORTED))
        for (status in listOf(
            PackageInstaller.STATUS_FAILURE,
            PackageInstaller.STATUS_FAILURE_CONFLICT,
            PackageInstaller.STATUS_FAILURE_STORAGE,
        )) {
            assertEquals("update_failed", failureOf(status))
        }
    }
}
