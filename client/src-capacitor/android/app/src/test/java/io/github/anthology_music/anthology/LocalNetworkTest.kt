package io.github.anthology_music.anthology

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.net.InetAddress

class LocalNetworkTest {
    private fun at(address: String) = InetAddress.getByName(address)

    private fun local(address: String, direct: List<Prefix> = emptyList()) =
        LocalNetwork.isLocal("music.example.org", listOf(at(address)), direct)

    @Test
    fun `knows the ranges of home networks`() {
        val home = listOf(
            "10.1.2.3", "172.16.0.1", "172.31.255.255", "192.168.1.10", "169.254.1.1",
            "100.64.0.1", "100.127.255.255", "fe80::1", "fc00::1", "fd12:3456::1",
        )
        for (address in home) assertTrue(address, local(address))
    }

    // What the check says for these, the app never asks the permission for.
    // @scenario client-apps > Access to the local network > Server on the internet
    @Test
    fun `takes a server on the internet for no local one`() {
        val outside = listOf(
            "8.8.8.8", "172.15.0.1", "172.32.0.1", "100.63.0.1", "100.128.0.1", "192.169.0.1",
            "2001:db8::1", "127.0.0.1", "::1",
        )
        for (address in outside) assertFalse(address, local(address))
    }

    @Test
    fun `takes what the network reaches without a gateway for local`() {
        val atHome = listOf(Prefix(at("2001:db8:1::"), 64), Prefix(at("203.0.113.0"), 25))
        assertTrue(local("2001:db8:1::42", atHome))
        assertFalse(local("2001:db8:2::42", atHome))
        assertTrue(local("203.0.113.100", atHome))
        assertFalse(local("203.0.113.200", atHome))
        assertFalse(local("8.8.8.8", listOf(Prefix(at("0.0.0.0"), 0))))
    }

    @Test
    fun `takes a name of the local network for local without its address`() {
        assertTrue(LocalNetwork.isLocal("nas.local", emptyList(), emptyList()))
        assertTrue(LocalNetwork.isLocal("NAS.LOCAL.", emptyList(), emptyList()))
        assertFalse(LocalNetwork.isLocal("local.example.org", emptyList(), emptyList()))
    }
}
