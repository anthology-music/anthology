package io.github.anthology_music.anthology

import java.security.MessageDigest

/** What an .apk, or the installed app, says of itself. */
data class Apk(
    val packageName: String,
    val versionName: String?,
    val versionCode: Long,
    /** SHA-256 of each certificate it is signed with now; empty if it cannot be read. */
    val signers: Set<String>,
)

/**
 * Whether a downloaded .apk may replace the installed app (spec: client-apps, Foreign or older
 * package on Android). Checked before anything is shown to the system, which checks the
 * signature and the version again.
 */
object UpdateCheck {
    /**
     * The same app, signed with the same certificates, of the announced version and newer than
     * the installed one. A rotated key is refused like any other: such an update is installed by
     * hand.
     */
    fun accepts(installed: Apk, downloaded: Apk?, announced: String): Boolean = downloaded != null &&
        downloaded.packageName == installed.packageName &&
        downloaded.signers.isNotEmpty() &&
        downloaded.signers == installed.signers &&
        downloaded.versionName == announced &&
        downloaded.versionCode > installed.versionCode

    fun fingerprint(certificate: ByteArray): String = hex(MessageDigest.getInstance("SHA-256").digest(certificate))

    fun hex(bytes: ByteArray): String = bytes.joinToString("") { "%02x".format(it) }
}
