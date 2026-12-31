package io.github.anthology_music.anthology

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class AddressesTest {
    @Test
    fun `web addresses leave for the browser`() {
        assertTrue(mayLeave("https"))
        assertTrue(mayLeave("HTTP"))
    }

    @Test
    fun `nothing else does`() {
        for (scheme in listOf("intent", "file", "content", "javascript", "data", "blob", "mailto", "anthology", null)) {
            assertFalse(scheme, mayLeave(scheme))
        }
    }
}
