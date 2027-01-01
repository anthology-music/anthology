package io.github.anthology_music.anthology.offline

/** The names of the server, the same rules as `offline/file_service.rs` of the desktop app. */
object Names {
    private val UUID = Regex("[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
    private val VARIANT = Regex("|-original|-alac|-aac-[0-9]{1,4}")

    /** The lowercase form the server writes. */
    fun isUuid(text: String): Boolean = UUID.matches(text)

    /** A file key or an image ID. */
    fun isFileName(name: String): Boolean =
        name.length >= 36 && isUuid(name.substring(0, 36)) && VARIANT.matches(name.substring(36))
}
