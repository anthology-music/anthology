# ADR 0029: Android downloads and plays offline content without the interface

- Status: Accepted
- Date: 2027-01-01
- Amends: [ADR 0028](0028-android-app.md)

## Context

The Android system stops the web view of an app that is not seen, and may end it. Downloads have
to go on then, and so has the queue, also when the connection is lost with the screen off (change
`android-offline`). In the desktop app the interface does both; on the phone it cannot.

## Decision

- **The interface decides what is wanted, the native part does it.** The sync of the interface
  reads the marks, writes the index and hands the native part an order with everything that is
  missing. A user-initiated data transfer job (below Android 14 a foreground service) downloads
  it, with an access of its own, and keeps the account's list of files.
- **The native player owns the queue.** It stands between the server and the stored files: with a
  connection it keeps a copy of the server's queue, without one it answers from that copy and
  the files, counts plays, and hands both back when the server is there again. The interface
  changes the queue at the server, or, while the player is alone, through the player's functions.
- **Android's default network decides** what may be downloaded, and every connection of a
  download is bound to the network of its job. A Wi-Fi without internet beside working mobile
  data therefore waits.

The details, the bridge between both sides and what the proof observed are in the design of the
change.

## Alternatives considered

- **A second player logic for stored tracks:** the rules of repeated and late answers would exist
  twice.
- **The interface hands the queue over when the connection is lost:** it may have been ended by
  then.
- **Longer-lived access tokens for the downloads:** a lost phone.
- **Reaching a Wi-Fi without internet beside mobile data:** the system starts no job for it, and a
  foreground service would follow a rule of its own, unlike the interface and the player.

## Consequences

- Rules of the queue exist in TypeScript and Kotlin, rules of the files in Rust and Kotlin; shared
  tables of cases hold them together.
- What the interface shows of a download or of the queue is what the native part reports.
- A server has to offer the endpoints for both; it says so with the feature `offline-player` in
  `/health`.
