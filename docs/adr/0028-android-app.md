# ADR 0028: The Android app plays with the system's media library

- Status: Proposed, until the proof of the playback in the background has passed
- Date: 2026-12-30
- Amends: [ADR 0007](0007-vue-quasar-client.md), [ADR 0025](0025-desktop-app.md),
  [ADR 0026](0026-signed-delivery-of-the-apps.md)

## Context

On a phone Anthology only ran in the browser (change `android-app`). There the music stops or
stalls once the screen is off, and the lock screen and headphones control it unreliably. ADR 0007
names Capacitor for the app. `<audio>` in a web view has no media session of the app, waits for
JavaScript at every change of track, and Android 17 silences background audio that has neither a
visible activity nor a foreground service.

## Decision

- **Capacitor, with native parts of our own.** The project lies in `client/src-capacitor/`; the
  native parts are Kotlin plugins in the app, one per ability. No plugins of third parties and no
  Google Play services: the app also runs on systems without them.
- **The interface is part of the app,** as on the desktop (ADR 0025): a build of its own
  (`ANTHOLOGY_TARGET=android`), loaded from `http://anthology.localhost`, which the server accepts
  as a third origin. Plain HTTP servers in the home network stay reachable from there.
- **Media3 plays, not the web engine:** ExoPlayer in a `MediaSessionService`. This amends ADR 0007
  in that playback differs from the web client behind the player's audio.
- **The queue stays where it is.** The store keeps deciding what plays; the native player holds one
  prepared entry and goes on to it by itself. Skips name the entry they leave, so that a repeated
  skip changes nothing.
- **An update on Android trusts the Android signature** (amends ADR 0026): the app does not check
  the minisign signature again, and may update over plain HTTP. The Android signature covers the
  whole package with a key that only the project has, and Android offers Ed25519 only since
  version 13. The package is still signed into the project's list like every other.
- **The Android SDK is used, not passed on.** It is downloaded when the image of
  `tools/android-check` is built, on a contributor's machine and in the job of CI; neither the
  image nor a file of the SDK is published, uploaded or cached, because its license forbids
  redistribution (3.4). The license allows use for developing Android applications (3.1) and does
  not mention automated builds; the maintainer agreed to accepting it in the project's CI.
- **What the build downloads is checked:** Gradle's distribution by its checksum, the dependencies
  by verification metadata, and what the release contains by a lock file, from which the license
  list is made.

## Alternatives considered

- **Tauri on Android:** would reuse the Rust code for server check and downloads. But what matters
  here (media service, credential store, permissions, package installer) is Kotlin in either case,
  and Tauri's file service, tray, updater and credential store do not apply to Android.
- **The web engine's `<audio>`:** see the context.
- **A native queue:** the revision if the proof fails; more native code and a second place that
  decides what plays.

## What is proven

- ExoPlayer seeks in a transcode as FFmpeg writes it, but not in its tagged copy as the tagger
  wrote it before: the index at the end of the file pointed beside its fragments. The tagger
  corrects the index since; its tests check the positions in the file.

> **OPEN – result of the proof (change `android-app`, task 1.5):** seeking and resuming with
> FLAC, MP3, M4A, a finished transcode (also its tagged copy) and one still being written; playing
> a queue with the screen off, in forced idle mode, with the renderer killed and with the network
> cut, with every play counted once. Fill in per system image what passed, and what was not tried,
> then set the status to "Accepted".

## Consequences

- Playback exists twice: the HTML element and the native player, behind the same interface.
- A second native code base (Kotlin) with its own tests, lint and license list; the Capacitor
  project needs Node 24 and has a lock file of its own.
- Dependabot's pull requests for Gradle need the lock file and the checksums written anew by hand.
- A phone cannot be tested in CI; what an emulator cannot show is checked by hand.
- Google's developer verification: from 2027 on, certified devices install only apps of a
  registered developer (ADB and a one-time advanced flow excepted). The registration belongs to
  releasing the app.
- Not part of this: offline content on Android (a change of its own), Google Play (later),
  Android Auto, an app for iPhone and iPad.
