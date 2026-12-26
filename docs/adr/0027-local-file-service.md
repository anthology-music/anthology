# ADR 0027: The app serves its offline files on the loopback address

- Status: Accepted
- Date: 2026-12-26
- Amends: [ADR 0025](0025-desktop-app.md)

## Context

Offline content (change `offline-sync`) lies in files on the computer, and the web engine of the
app has to play and seek in them. On Linux WebKitGTK plays no audio from an address scheme of the
app ([WebKit bug 146351](https://bugs.webkit.org/show_bug.cgi?id=146351),
[Tauri issue 3725](https://github.com/tauri-apps/tauri/issues/3725)), and handing whole files over
as blobs would hold hundreds of megabytes in memory.

## Decision

- **The app serves its files over HTTP on `127.0.0.1`,** on a port the system chooses, started on
  first need, with the server part of `hyper`.
- **Every path starts with a secret** of 256 random bits, new at each start and never logged.
  Only `GET` and `HEAD` of names that are file keys or image IDs are answered, with range
  requests; another `Host`, another method, another name and a wrong secret all get the same empty
  404. No CORS headers, no listing, no cache.
- **The files carry no extension;** the service tells their type from their first bytes.
- **The web client gets no access to the disk:** commands of the app name keys, the native part
  owns the files.
- **The secret is not sent to a proxy (Linux).** WebKitGTK sends requests for the loopback address
  to the proxy if the system's settings name no exception for it. Before the address is handed
  out, the app asks the system's resolver, never with the secret. Only if the address does not go
  direct does the web engine get settings of its own: the proxy of the configured server, and
  `127.0.0.1` as exception. If the resolver fails, it gets them too, with the last known proxy or
  none, so that a computer without a network still plays. The address is withheld only if the
  settings cannot be applied.
- **The downloads of the native part use the same proxy on Linux;** by itself its HTTP client
  knows only the one of the environment.

## What is proven

The installed app, built with the test-only feature `proof`, plays and seeks in a FLAC, an MP3, an
ordinary M4A and a fragmented M4A file and shows a cover from the service
(`tools/desktop-check/play.py`).

| System | Result |
|---|---|
| Debian 13 | passed without a proxy and with one in the environment, in GNOME's settings and from automatic configuration |
| Ubuntu 24.04 | the same |
| Windows (CI runner) | passed without a proxy and with one in the system settings |
| macOS (CI runner, Apple processor) | the same |
| `.rpm` distributions | not tried |

With a proxy, a server that only the proxy can reach answers `/health` and a WebSocket of the
page, and the proxy receives no request for this computer. Without the app's own settings the same
proxies received the requests for the files, with the secret, and nothing played.

Not tried: KDE's settings, a SOCKS proxy, a proxy that asks for a password, and a change of the
proxy settings while the app runs.

## Alternatives considered

- **An address scheme of the app:** does not play on Linux.
- **Files as blobs:** memory.
- **`no_proxy` for the own process:** covers only settings in the environment.
- **Settings of the web engine's own in every case:** automatic configuration would be lost for
  users who have no problem.
- **Only withholding the address behind such a proxy:** as safe and simpler, but nobody with those
  settings could play offline.

## Consequences

- A program on the computer needs the secret to read through the service; one of the same user can
  read the files anyway.
- A system that gets a proxy without the exception while a track plays may send that track's
  requests to it. The secret is worth nothing to another computer: the service listens on the
  loopback address only.
- With settings of its own the web engine uses one proxy for everything but the loopback address,
  and a script of automatic configuration is no longer asked for each address.
- AAC needs a decoder of GStreamer on Linux, for offline files as for the server's transcodes.
  The packages recommend it and do not depend on it: the `.deb` `gstreamer1.0-libav` (Debian
  installs it with WebKitGTK anyway, Ubuntu does not), the `.rpm` `gstreamer-plugins-libav`, the
  name at openSUSE. Fedora has no package of that name and gets a decoder through what WebKitGTK
  recommends.
