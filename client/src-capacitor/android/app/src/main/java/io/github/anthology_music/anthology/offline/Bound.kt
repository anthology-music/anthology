package io.github.anthology_music.anthology.offline

import okhttp3.ConnectionPool
import okhttp3.Dns
import okhttp3.OkHttpClient
import java.net.InetAddress
import javax.net.SocketFactory

/**
 * `base` with every connection and every name lookup on one network (design of change
 * android-offline, decision 3). Without this the system sends a download that waits for Wi-Fi over
 * mobile data, when the Wi-Fi has no internet. TLS stays as the app has it, with the authorities
 * the user has installed (res/xml/network_security_config.xml). No connection of another network
 * is used again: the pool is new.
 */
fun bound(base: OkHttpClient, sockets: SocketFactory, resolve: (String) -> List<InetAddress>): OkHttpClient =
    base.newBuilder()
        .socketFactory(sockets)
        .dns(
            object : Dns {
                override fun lookup(hostname: String) = resolve(hostname)
            },
        )
        .connectionPool(ConnectionPool())
        .build()
