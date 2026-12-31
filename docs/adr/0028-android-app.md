# ADR 0028: The Android app plays with the system's media library

- Status: Accepted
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
- **The player follows the queue itself.** The queue, its order and the counting of plays stay on the
  server. The native player reports where it is, learns the current and the next entry and prepares
  one ahead; the interface is its remote control. Reports and skips name the entry they are about,
  so that a repeated or late one changes nothing.
- **The player has an access of its own:** a signed ticket for one endpoint and the queue of its
  device, renewed by every use, valid for 24 hours and ended with the sign-in. It never holds the
  tokens of the session.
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
- **The interface decides what plays,** as in browser and desktop app, with one entry prepared:
  the first version, refuted by its proof. On API 37.2 with web view 149 the web view runs no
  JavaScript about a minute after the screen is off, neither timers nor events of the player, and
  three of six tracks were counted. On API 35 with web view 124 it passed.
- **Keeping the web view awake:** the measurement showed that the page is frozen (`freeze`) 60
  seconds after it is hidden. Reporting its window as visible while music plays prevented that for
  six and a half minutes in the emulator, at about 3.5 times the processor time of the app and 6
  times that of the renderer. But it only happens to work: how the web view decides that a page is
  hidden is not documented, and it is updated apart from Android.
- **Several entries handed over ahead:** their signed addresses live for an hour.
- **The player with the session's tokens:** every use of a refresh token replaces it, so two parts would
  share it across the bridge, and the player would hold all rights of the user.

## What is proven

- ExoPlayer seeks in a transcode as FFmpeg writes it, but not in its tagged copy as the tagger
  wrote it before: the index at the end of the file pointed beside its fragments. The tagger
  corrects the index since; its tests check the positions in the file.

- `client/e2e/android/` passed on API 37.2 (web view 149; 23 cases) and API 35 (web view 124; the
  same without the one for a web view that stops by itself), against the real server, in an
  emulator, on 2026-12-30:
  - seeking and resuming in FLAC, MP3, M4A, a finished transcode with its tags and one still being
    written;
  - twelve tracks with the interface stopped, longer than addresses and access tokens live, and
    six tracks in forced idle mode, every play counted once;
  - a network lost for a minute, at a change of track, while an index is read and for too long,
    and lost answers;
  - next, previous, pause and play from the media session, also without a network;
  - entries that cannot be delivered or were removed, the renderer killed, the device signed out
    elsewhere.
- Android did not freeze the renderer of an app that plays. A renderer stopped while a frame is
  being drawn blocks the app's main thread and the player with it; one stopped 10 s or more after
  the app was left never did (15 times).
- Not tried: a real phone, the energy it takes, calls, headphones and the rules that manufacturers
  add. The ten minutes without a network were shortened to two in the proof build; the full time is
  covered by a unit test.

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
