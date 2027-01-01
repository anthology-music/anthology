package io.github.anthology_music.anthology.offline

/** The names of the files that the player has loaded; it says them, the store asks from any thread. */
object LoadedByPlayer : LoadedFiles {
    @Volatile
    private var names = emptySet<String>()

    /** The addresses of the current and the prepared item. */
    fun set(urls: List<String>) {
        names = urls.filter { it.startsWith("file:") }.map { it.substringAfterLast('/') }.toSet()
    }

    override fun names(): Set<String> = names
}
