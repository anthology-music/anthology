package io.github.anthology_music.anthology

/**
 * Which addresses the web view may hand on: web addresses, which the system's browser opens.
 * Anything else is dropped, as in the desktop app (`navigation.rs`, ADR 0025): an address from
 * the server's data must not start another app.
 */
fun mayLeave(scheme: String?): Boolean = scheme.equals("http", true) || scheme.equals("https", true)
