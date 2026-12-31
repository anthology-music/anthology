package io.github.anthology_music.anthology

import java.net.InetAddress

/** A route of the current network that needs no gateway. */
data class Prefix(val address: InetAddress, val bits: Int)

/**
 * What lies in the local network (design of change android-app, decision 4): what the system
 * reaches without a gateway, the ranges that are only used at home or between devices of one
 * network, and `.local` names.
 */
object LocalNetwork {
    fun isLocal(host: String, addresses: List<InetAddress>, direct: List<Prefix>): Boolean {
        if (host.trimEnd('.').endsWith(".local", ignoreCase = true)) return true
        return addresses.any { address ->
            // The device itself is no network.
            !address.isLoopbackAddress &&
                (homeRange(address) || direct.any { covers(it, address) })
        }
    }

    private fun homeRange(address: InetAddress): Boolean {
        val bytes = address.address
        val first = bytes[0].toInt() and 0xff
        // 10/8, 172.16/12, 192.168/16; 169.254/16 and fe80::/10.
        if (address.isSiteLocalAddress || address.isLinkLocalAddress) return true
        // fc00::/7, unique local; 100.64/10, shared.
        return if (bytes.size == 16) {
            first and 0xfe == 0xfc
        } else {
            first == 100 && (bytes[1].toInt() and 0xc0) == 64
        }
    }

    private fun covers(prefix: Prefix, address: InetAddress): Boolean {
        val network = prefix.address.address
        val bytes = address.address
        // A route of everything says nothing about what is near.
        if (network.size != bytes.size || prefix.bits <= 0) return false
        return (0 until prefix.bits).all { bit ->
            val mask = 0x80 shr (bit % 8)
            network[bit / 8].toInt() and mask == bytes[bit / 8].toInt() and mask
        }
    }
}
